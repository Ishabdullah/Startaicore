#!/usr/bin/env python3
"""
Startaicore Memory Manager
============================
Handles all persistent memory:

  - SQLite database for task history (fast, queryable, crash-safe)
  - JSON file for current session state (human-readable)
  - Agent registry operations
  - Session lifecycle management

Design decision: SQLite (history) + JSON (live state)
  Pros:  SQLite handles large history efficiently; JSON is easy to cat/read
  Cons:  Two formats to manage (mitigated by this single module)
"""

import os
import sys
import json
import sqlite3
import datetime
from pathlib import Path

BASE_DIR = Path(__file__).parent.parent.resolve()
DB_PATH  = BASE_DIR / "memory" / "history.db"
SESSION_PATH   = BASE_DIR / "memory" / "session.json"
REGISTRY_PATH  = BASE_DIR / "agents"  / "registry.json"


# ── SQLite History ────────────────────────────────────────────────────────────

def get_db():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(DB_PATH))
    conn.row_factory = sqlite3.Row
    _init_db(conn)
    return conn

def _init_db(conn):
    conn.executescript("""
    CREATE TABLE IF NOT EXISTS sessions (
        session_id   TEXT PRIMARY KEY,
        goal         TEXT,
        state        TEXT DEFAULT 'IDLE',
        started_at   TEXT,
        ended_at     TEXT,
        tasks_total  INTEGER DEFAULT 0,
        tasks_pass   INTEGER DEFAULT 0,
        tasks_fail   INTEGER DEFAULT 0
    );

    CREATE TABLE IF NOT EXISTS agent_runs (
        id           INTEGER PRIMARY KEY AUTOINCREMENT,
        session_id   TEXT,
        timestamp    TEXT,
        agent        TEXT,
        task_id      TEXT,
        prompt_hash  TEXT,
        prompt_preview TEXT,
        output_preview TEXT,
        verdict      TEXT,
        duration_ms  INTEGER
    );

    CREATE TABLE IF NOT EXISTS human_tasks (
        id           INTEGER PRIMARY KEY AUTOINCREMENT,
        session_id   TEXT,
        task_id      TEXT,
        category     TEXT,
        description  TEXT,
        url          TEXT,
        cost         TEXT,
        priority     TEXT,
        status       TEXT DEFAULT 'PENDING',
        created_at   TEXT
    );
    """)
    conn.commit()

def log_agent_run(session_id, agent, task_id, prompt, output, verdict=None, duration_ms=None):
    import hashlib
    conn = get_db()
    conn.execute("""
        INSERT INTO agent_runs (session_id, timestamp, agent, task_id,
                                prompt_hash, prompt_preview, output_preview,
                                verdict, duration_ms)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (
        session_id,
        datetime.datetime.now().isoformat(),
        agent,
        task_id,
        hashlib.md5((prompt or "").encode()).hexdigest(),
        (prompt or "")[:400],
        (output or "")[:600],
        verdict,
        duration_ms
    ))
    conn.commit()
    conn.close()

def get_session_history(session_id):
    conn = get_db()
    rows = conn.execute(
        "SELECT * FROM agent_runs WHERE session_id = ? ORDER BY id",
        (session_id,)
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]

def get_recent_sessions(limit=10):
    conn = get_db()
    rows = conn.execute(
        "SELECT * FROM sessions ORDER BY started_at DESC LIMIT ?", (limit,)
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


# ── Session (JSON) ────────────────────────────────────────────────────────────

def new_session(goal):
    sid = datetime.datetime.now().strftime("s_%Y%m%d_%H%M%S")
    s = {
        "session_id":      sid,
        "goal":            goal,
        "state":           "STARTING",
        "director_output": None,
        "planner_output":  None,
        "project_name":    None,
        "tasks_total":     0,
        "tasks_complete":  [],
        "tasks_failed":    [],
        "human_count":     0,
        "started":         datetime.datetime.now().isoformat(),
        "updated":         datetime.datetime.now().isoformat()
    }
    _write_session(s)
    # Also create DB row
    try:
        conn = get_db()
        conn.execute(
            "INSERT OR IGNORE INTO sessions (session_id, goal, state, started_at) VALUES (?, ?, ?, ?)",
            (sid, goal, "STARTING", s["started"])
        )
        conn.commit()
        conn.close()
    except Exception:
        pass
    return s

def load_session():
    if SESSION_PATH.exists():
        try:
            return json.loads(SESSION_PATH.read_text())
        except Exception:
            pass
    return {}

def save_session(s):
    s["updated"] = datetime.datetime.now().isoformat()
    _write_session(s)
    # Update DB
    try:
        conn = get_db()
        conn.execute("""
            UPDATE sessions SET state=?, tasks_total=?, tasks_pass=?, tasks_fail=?
            WHERE session_id=?
        """, (
            s.get("state"),
            s.get("tasks_total", 0),
            len(s.get("tasks_complete", [])),
            len(s.get("tasks_failed", [])),
            s.get("session_id")
        ))
        conn.commit()
        conn.close()
    except Exception:
        pass

def close_session(s):
    s["state"]  = "COMPLETE"
    s["ended"]  = datetime.datetime.now().isoformat()
    save_session(s)
    try:
        conn = get_db()
        conn.execute(
            "UPDATE sessions SET state='COMPLETE', ended_at=? WHERE session_id=?",
            (s["ended"], s["session_id"])
        )
        conn.commit()
        conn.close()
    except Exception:
        pass

def _write_session(s):
    SESSION_PATH.parent.mkdir(parents=True, exist_ok=True)
    SESSION_PATH.write_text(json.dumps(s, indent=2, ensure_ascii=False))


# ── Agent Registry ─────────────────────────────────────────────────────────────

def load_registry():
    if REGISTRY_PATH.exists():
        try:
            return json.loads(REGISTRY_PATH.read_text())
        except Exception:
            pass
    return {"agents": {}}

def save_registry(reg):
    reg["last_updated"] = datetime.datetime.now().strftime("%Y-%m-%d")
    REGISTRY_PATH.parent.mkdir(parents=True, exist_ok=True)
    REGISTRY_PATH.write_text(json.dumps(reg, indent=2, ensure_ascii=False))

def register_agent(agent_id, agent_def):
    reg = load_registry()
    reg["agents"][agent_id] = agent_def
    save_registry(reg)

def get_agent(agent_id):
    return load_registry().get("agents", {}).get(agent_id)

def list_agents():
    return list(load_registry().get("agents", {}).values())


# ── Dynamic Agent Creation ─────────────────────────────────────────────────────

AGENT_TEMPLATE = """\
You are the {name} of Startaicore.

Role: {description}

RESPONSIBILITIES:
{responsibilities}

Always structure your response with:
  ===AGENT_OUTPUT===
  [your response]
  ===END_AGENT_OUTPUT===

Rules:
- Stay within your defined role
- Produce structured output
- Escalate to Controller if task is outside your capabilities
"""

def create_agent(agent_id, name, description, responsibilities=None,
                 model_type="reasoning", config=None):
    """
    Dynamically create a new agent: role file + agent definition + registry entry.
    """
    roles_dir  = BASE_DIR / "roles"
    agents_dir = BASE_DIR / "agents"
    roles_dir.mkdir(exist_ok=True)
    agents_dir.mkdir(exist_ok=True)

    role_path = roles_dir / f"{agent_id}.txt"
    if not role_path.exists():
        resp_text = "\n".join(
            f"{i+1}. {r}"
            for i, r in enumerate(responsibilities or ["Perform your defined role"])
        )
        role_path.write_text(
            AGENT_TEMPLATE.format(
                name=name,
                description=description,
                responsibilities=resp_text
            )
        )

    # Determine model
    if config:
        if model_type == "coding":
            model = config.get("models", {}).get("coding", {}).get("daemon_cli", "codey2")
        else:
            model = config.get("models", {}).get("reasoning", {}).get("file", "Qwen3-4B-Q4_K_M.gguf")
    else:
        model = "Qwen3-4B-Q4_K_M.gguf"

    agent_def = {
        "id":          agent_id,
        "name":        name,
        "description": description,
        "model":       model,
        "role_file":   f"roles/{agent_id}.txt",
        "status":      "active",
        "created":     datetime.datetime.now().strftime("%Y-%m-%d"),
        "created_by":  "director",
        "version":     "1.0"
    }

    agent_path = agents_dir / f"{agent_id}.json"
    agent_path.write_text(json.dumps(agent_def, indent=2))

    register_agent(agent_id, agent_def)
    return agent_def

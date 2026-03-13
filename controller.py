#!/usr/bin/env python3
"""
Startaicore Controller v3
==========================
Sequential multi-agent orchestrator.

Usage:
  python3 controller.py "Build a Markdown note-taking CLI app"
  python3 controller.py "Create a dropshipping business plan"
  python3 controller.py --dry-run "any goal"
  python3 controller.py --resume
  python3 controller.py --list-sessions
  python3 controller.py --status

Flow per goal:
  Director → [research enrichment] → Planner → per-task: Builder→Auditor loop → Summary
"""

import os
import sys
import glob
import json
import time
import argparse
import datetime
import subprocess
import re
from pathlib import Path

BASE_DIR    = Path(__file__).parent.resolve()
CONFIG_FILE = BASE_DIR / 'config.json'
HUMAN_TASKS_DIR = BASE_DIR / 'human_tasks'
sys.path.insert(0, str(BASE_DIR))

from tools.llm_runner    import call_llm, stop_server, start_server, server_healthy
from tools.research_tool import research, format_for_llm
from tools.memory_manager import (
    new_session, load_session, save_session, close_session,
    get_recent_sessions, log_agent_run, create_agent
)
from tools.codey_bridge  import CodeyBridge
from tools.human_tasks   import HumanTasksCollector

# ── ANSI colors ──────────────────────────────────────────────────────────────
RESET  = "\033[0m"
BOLD   = "\033[1m"
DIM    = "\033[2m"
RED    = "\033[91m"
GREEN  = "\033[92m"
YELLOW = "\033[93m"
BLUE   = "\033[94m"
CYAN   = "\033[96m"

def cooldown(label, seconds=60):
    print()
    print(f"  ⏸  Cooldown — {label}")
    remaining = seconds
    while remaining > 0:
        print(f"     Resuming in {remaining}s...", end="\r", flush=True)
        sleep_time = min(10, remaining)
        time.sleep(sleep_time)
        remaining -= sleep_time
    print(f"     Resuming now...          ")
    print()


def _c(col, txt): return f"{col}{txt}{RESET}"

def banner(text, width=68):
    print(f"\n{_c(BOLD+BLUE, '═'*width)}")
    print(_c(BOLD+CYAN, f"  {text}"))
    print(_c(BOLD+BLUE, '═'*width))

def section(text):
    print(f"\n  {_c(BOLD+YELLOW, '▶  '+text)}")
    print(f"  {_c(DIM, '─'*58)}")

def ok(msg):   print(f"  {_c(GREEN,  '[✓] '+msg)}")
def warn(msg): print(f"  {_c(YELLOW, '[⚠] '+msg)}")
def err(msg):  print(f"  {_c(RED,    '[✗] '+msg)}")
def info(msg): print(f"  {_c(DIM,    '·   '+msg)}")

def log(msg, level="info"):
    ts = datetime.datetime.now().strftime("%H:%M:%S")
    fns = {"ok": ok, "warn": warn, "error": err, "info": info}
    fns.get(level, info)(f"[{ts}] {msg}")
    try:
        log_file = BASE_DIR / "logs" / "controller.log"
        log_file.parent.mkdir(exist_ok=True)
        with open(log_file, "a") as f:
            f.write(f"[{datetime.datetime.now().isoformat()}] [{level.upper()}] {msg}\n")
    except Exception:
        pass

# ── Config ────────────────────────────────────────────────────────────────────
def load_config():
    if not CONFIG_FILE.exists():
        err(f"config.json not found at {CONFIG_FILE}")
        sys.exit(1)
    return json.loads(CONFIG_FILE.read_text())

# ── LLM runner (reasoning agents: Director, Planner, Auditor) ─────────────────
def load_role(agent_id):
    p = BASE_DIR / "roles" / f"{agent_id}.txt"
    if p.exists():
        return p.read_text(encoding="utf-8")
    warn(f"Role file missing: {agent_id}.txt")
    return f"You are the {agent_id} agent. Perform your role precisely."


# ── Structured output helpers ──────────────────────────────────────────────────
def extract(text, start_tag, end_tag):
    if not text:
        return text
    try:
        s = text.index(start_tag) + len(start_tag)
        e = text.index(end_tag)
        return text[s:e].strip()
    except ValueError:
        return text   # return raw if tags missing

def parse_tasks(text):
    """Parse TASK_NNN blocks into list of dicts."""
    tasks = []
    cur   = {}
    last_key = None

    for line in (text or "").splitlines():
        s = line.strip()
        # New task block
        if re.match(r"^TASK_\d+\s*:", s):
            if cur:
                            tasks.append(cur)
            cur = {}
            last_key = None
            continue
        # Key: value pairs
        m = re.match(r"^([A-Z_]+)\s*:\s*(.*)", s)
        if m:
            k = m.group(1)
            v = m.group(2).strip()
            last_key = k
            if   k == "ID":           cur["id"]           = v
            elif k == "TYPE":         cur["type"]         = v.upper()
            elif k == "ASSIGNED_TO":  cur["assigned_to"]  = v.lower()
            elif k == "CODEY_PROMPT": cur["codey_prompt"] = v
            elif k == "DESCRIPTION":  cur["description"]  = v
            elif k == "COMPLEXITY":   cur["complexity"]   = v.upper()
            elif k == "DEPENDS_ON":   cur["depends_on"]   = v
            elif k == "WORKSPACE":    cur["workspace"]    = v
            continue
        # Continuation of CODEY_PROMPT (multi-line)
        if last_key == "CODEY_PROMPT" and s and not s.startswith("-"):
            cur["codey_prompt"] = cur.get("codey_prompt", "") + " " + s
        # EXPECTED_FILES bullet
        if s.startswith("- ") and last_key in ("EXPECTED_FILES",):
            cur.setdefault("expected_files", []).append(s[2:].strip())

    if cur:
            tasks.append(cur)

    return [t for t in tasks if t.get("id")]

def parse_expected_files(planner_text, task_id):
    """Extract EXPECTED_FILES for a given task_id."""
    files  = []
    in_t   = False
    in_f   = False
    for line in (planner_text or "").splitlines():
        s = line.strip()
        if f"ID: {task_id}" in s:
            in_t = True; in_f = False; continue
        if in_t and s.startswith("ID:") and task_id not in s:
            in_t = False; in_f = False; continue
        if in_t and s.startswith("EXPECTED_FILES:"):
            in_f = True; continue
        if in_f and s.startswith("- "):
            files.append(s[2:].strip())
        elif in_f and s and not s.startswith("-"):
            in_f = False
    return files

def get_verdict(text):
    if not text: return "REVISE"
    u = text.upper()
    if "VERDICT: PASS"     in u: return "PASS"
    if "VERDICT: ESCALATE" in u: return "ESCALATE"
    return "REVISE"

def get_revised_prompt(auditor_text):
    """Extract REVISED_CODEY_PROMPT from auditor output."""
    in_r  = False
    parts = []
    for line in (auditor_text or "").splitlines():
        s = line.strip()
        if s.startswith("REVISED_CODEY_PROMPT:"):
            in_r = True
            tail = s[len("REVISED_CODEY_PROMPT:"):].strip()
            if tail and tail != "NONE": parts.append(tail)
            continue
        if in_r:
            if s.startswith("APPROVED_FILES:") or s.startswith("===END"): break
            if s and s != "NONE": parts.append(s)
    result = " ".join(parts).strip()
    return result if result and result.upper() != "NONE" else None

def parse_project_name(planner_text):
    for line in (planner_text or "").splitlines():
        s = line.strip()
        if s.startswith("PROJECT_NAME:"):
            return s.split(":", 1)[1].strip().replace(" ", "_").lower()
    return "project"

# ── Research injection ────────────────────────────────────────────────────────
RESEARCH_RE = re.compile(r"\[RESEARCH:\s*(\w+)\s+(.+?)\]", re.IGNORECASE)

def inject_research(text, config):
    """
    Find [RESEARCH: type query] tags in Director's prompt and replace with results.
    """
    if not config.get("research", {}).get("enabled", True):
        return text, []

    findings = []
    def replacer(m):
        qtype = m.group(1).strip()
        query = m.group(2).strip()
        log(f"Research: {qtype} → {query}", "info")
        try:
            result  = research(qtype, query)
            snippet = format_for_llm(result, max_chars=800)
            findings.append(snippet)
            return f"\n[RESEARCH RESULT — {qtype.upper()} — {query}]\n{snippet}\n"
        except Exception as ex:
            warn(f"Research failed ({qtype} {query}): {ex}")
            return f"[RESEARCH UNAVAILABLE: {qtype} {query}]"

    enriched = RESEARCH_RE.sub(replacer, text)
    return enriched, findings

# ── Phase 1: Director ─────────────────────────────────────────────────────────
def phase_director(goal, config, dry_run, session, human, pass_num=1):
    section(f"PHASE 1 — DIRECTOR (pass {pass_num})")
    session["state"] = "DIRECTING"
    save_session(session)

    t0 = time.time()
    # Run Director — it may output [RESEARCH: ...] tags
    raw_output = call_llm("director", goal, config, dry_run)
    if not raw_output:
        err("Director returned no output. Aborting.")
        return None

    # Inject any research the Director requested
    enriched, findings = inject_research(raw_output, config)
    if findings:
        log(f"Research enriched Director output with {len(findings)} result(s)", "ok")
        # Re-run Director with research injected
        enriched_prompt = (
            f"USER GOAL:\n{goal}\n\n"
            f"RESEARCH DATA (gathered for you):\n" + "\n".join(findings) +
            "\n\nNow produce your full Director output using this data."
        )
        raw_output = call_llm("director", enriched_prompt, config, dry_run) or raw_output

    block = extract(raw_output, "===DIRECTOR_OUTPUT===", "===END_DIRECTOR_OUTPUT===")
    session["director_output"] = block or raw_output
    save_session(session)

    log_agent_run(
        session["session_id"], "director", "goal", goal,
        raw_output, duration_ms=int((time.time()-t0)*1000)
    )

    human_count = human.parse_director(block or raw_output)
    session["human_count"] = human_count
    save_session(session)

    print(f"\n{_c(DIM, block or raw_output)}\n")
    log(f"Director complete. {human_count} human task(s) identified.", "ok")
    return block or raw_output

# ── Phase 2: Planner ──────────────────────────────────────────────────────────
def phase_planner(director_out, config, dry_run, session, human, pass_num=1):
    section(f"PHASE 2 — PLANNER (pass {pass_num})")
    session["state"] = "PLANNING"
    save_session(session)

    t0 = time.time()
    prompt = (
        f"DIRECTOR OUTPUT:\n{director_out}\n\n"
        "Create the complete task execution plan now."
    )
    raw = call_llm("planner", prompt, config, dry_run)
    if not raw:
        err("Planner returned no output. Aborting.")
        return None, []

    block = extract(raw, "===PLANNER_OUTPUT===", "===END_PLANNER_OUTPUT===")
    tasks = parse_tasks(block or raw)

    human.parse_planner(block or raw)
    human.save()

    session["planner_output"] = block or raw
    session["project_name"]   = parse_project_name(block or raw)
    session["tasks_total"]    = len(tasks)
    save_session(session)

    log_agent_run(session["session_id"], "planner", "plan", director_out,
                  raw, duration_ms=int((time.time()-t0)*1000))

    print(f"\n{_c(DIM, block or raw)}\n")
    log(f"Planner complete. {len(tasks)} task(s) created.", "ok")
    return block or raw, tasks


def _kill_codey_server():
    """Kill any lingering Codey llama-server on port 8080 to free RAM."""
    try:
        subprocess.run(
            ["pkill", "-f", "llama-server.*8080"],
            capture_output=True, timeout=5
        )
        time.sleep(2)  # Allow OS to reclaim pages
    except Exception:
        pass

# ── Phase 3: Execute tasks ────────────────────────────────────────────────────
def phase_execute(tasks, planner_out, config, dry_run, session, codey, max_rev=3):
    section("PHASE 3 — EXECUTING TASKS")
    session["state"] = "EXECUTING"
    save_session(session)

    results = {}
    task_list = list(tasks)  # mutable copy so we can re-queue
    i = 0
    while i < len(task_list):
        task  = task_list[i]
        tid   = task.get("id", f"t{i:03d}")
        ttype = task.get("type", "BUILD").upper()
        agent = task.get("assigned_to", "builder").lower()
        title = (task.get("description") or task.get("codey_prompt",""))[:70]

        print(f"\n  {_c(CYAN, f'Task {i+1}/{len(task_list)}')}  "
              f"{_c(BOLD, tid)}  {_c(DIM, f'[{ttype} → {agent}]')}")
        print(f"  {_c(DIM, title)}")

        t0 = time.time()

        if ttype == "BUILD" and agent == "builder":
            if not dry_run:
                stop_server()
                print("  [LLM] Server stopped — freeing RAM for Codey")
            cooldown(f"before BUILD {tid} — RAM/thermal settle", 45)
            r = _run_build(task, planner_out, config, dry_run, session, codey, max_rev)
            if not dry_run:
                _kill_codey_server()
        elif ttype == "AUDIT" and agent == "auditor":
            cooldown(f"before AUDIT {tid}", 20)
            r = _run_audit(task, results, planner_out, config, dry_run, session, codey)
            # If auditor says REVISE, re-run the build task that this audit depends on
            if r.get("verdict") == "REVISE":
                depends_on = task.get("depends_on", "")
                rp = get_revised_prompt(r.get("output", ""))
                # Find the original build task and re-insert it
                for orig in task_list:
                    if orig.get("id") == depends_on:
                        retry_task = dict(orig)
                        if rp.strip() and rp.strip() != "NONE":
                            retry_task["codey_prompt"] = rp.strip()
                            warn(f"Auditor REVISE — rebuilding {depends_on} with updated prompt")
                        else:
                            warn(f"Auditor REVISE — rebuilding {depends_on} with original prompt")
                        retry_task["id"] = depends_on + "_retry"
                        # Insert build + this audit again right after current position
                        audit_retry = dict(task)
                        audit_retry["depends_on"] = retry_task["id"]
                        task_list.insert(i + 1, audit_retry)
                        task_list.insert(i + 1, retry_task)
                        break
        else:
            r = _run_generic(task, config, dry_run, session)

        results[tid] = r
        log(f"{tid} → {r.get('status','?')}", "ok" if r.get("status") in ("PASS","DONE") else "warn")
        i += 1

    return results

def _run_build(task, planner_out, config, dry_run, session, codey, max_rev):
    tid    = task.get("id", "?")
    prompt = task.get("codey_prompt", "")
    files  = parse_expected_files(planner_out, tid)
    if not prompt:
        warn(f"No codey_prompt for {tid}")
        return {"status": "SKIPPED", "files": []}

    current_prompt = prompt
    use_plan = task.get("complexity", "LOW").upper() == "HIGH"

    for attempt in range(1, max_rev + 1):
        log(f"[{tid}] Builder attempt {attempt}/{max_rev}", "info")

        if dry_run:
            result = {"success": True, "stdout": f"[DRY-RUN] codey2 would create: {files}",
                      "command": f'codey2 --yolo "{current_prompt[:60]}..."'}
        else:
            result = codey.run(current_prompt, use_plan=use_plan, yolo=True)

        log_agent_run(session["session_id"], "builder", tid,
                      current_prompt, result.get("stdout", ""))

        if result["success"]:
            # Verify files actually exist — don't trust exit code alone
            if files:
                missing = [f for f in files
                           if not os.path.isfile(
                               os.path.expandvars(os.path.expanduser(f)))]
                if missing:
                    warn(f"[{tid}] Codey exited 0 but files missing: {missing}")
                    err_txt = f"Files not created: {missing}"
                    if attempt < max_rev:
                        current_prompt = (
                            prompt
                            + "\n\nIMPORTANT: Previous attempt did not create the required files: "
                            + str(missing)
                            + "\nYou MUST write these files to disk using your write_file tool. Create them now."
                        )
                        continue
            session.setdefault("tasks_complete", []).append(tid)
            save_session(session)
            return {"status": "DONE", "command": result.get("command",""),
                    "output": result.get("stdout",""), "files": files}

        # Failed — enrich prompt for retry
        err_txt = result.get("error", result.get("stderr", ""))[:200]
        warn(f"[{tid}] Codey error (attempt {attempt}): {err_txt}")
        if attempt < max_rev:
            current_prompt = (
                f"{prompt}\n\n"
                f"NOTE: Previous attempt failed: {err_txt}\n"
                f"Fix this issue and create all required files."
            )

    err(f"[{tid}] Builder failed after {max_rev} attempts")
    session.setdefault("tasks_failed", []).append(tid)
    save_session(session)
    return {"status": "FAILED", "files": files}

def _run_audit(task, results, planner_out, config, dry_run, session, codey):
    # Explicitly start server BEFORE timeout clock begins
    # Separates model load time from inference timeout
    if not dry_run:
        from tools.llm_runner import start_server, server_healthy
        if not server_healthy():
            log("Starting LLM server for audit...", "info")
            if not start_server(config):
                err("Could not start LLM server for audit")
                return {"status": "REVISE", "output": "Server start failed", "verdict": "REVISE"}

    tid        = task.get("id", "?")
    desc       = task.get("description", "")
    depends_on = task.get("depends_on", "")
    build_res  = results.get(depends_on, {})
    files      = build_res.get("files") or parse_expected_files(planner_out, depends_on)

    # Perform actual file checks
    file_info = {}
    syntax    = {}
    if not dry_run and files:
        file_info = codey.check_files(files)
        for f in files:
            if f.endswith(".py"):
                syntax[f] = codey.syntax_check(f)

    file_lines = "\n".join(
        f"  - {fp}: {'EXISTS' if i['exists'] else 'MISSING'} ({i['size_bytes']} bytes)"
        for fp, i in file_info.items()
    ) or "  (dry-run)"
    syn_lines = "\n".join(
        f"  - {fp}: {'PASS' if r['ok'] else 'FAIL'} {r.get('stderr','')}"
        for fp, r in syntax.items()
    ) or "  (dry-run or no Python files)"

    t0 = time.time()
    audit_input = (
        f"TASK ID: {tid}\n"
        f"DESCRIPTION: {desc}\n"
        f"BUILDER OUTPUT:\n{build_res.get('output','')[:500]}\n\n"
        f"FILE EXISTENCE CHECKS:\n{file_lines}\n\n"
        f"SYNTAX CHECKS:\n{syn_lines}\n\n"
        "Issue your audit verdict now."
    )

    raw = call_llm("auditor", audit_input, config, dry_run)
    block   = extract(raw or "", "===AUDITOR_OUTPUT===", "===END_AUDITOR_OUTPUT===")
    verdict = get_verdict(raw)

    log_agent_run(session["session_id"], "auditor", tid,
                  audit_input, raw or "", verdict,
                  duration_ms=int((time.time()-t0)*1000))

    v_col = GREEN if verdict == "PASS" else YELLOW if verdict == "REVISE" else RED
    log(f"[{tid}] Auditor → {_c(v_col+BOLD, verdict)}", "ok" if verdict == "PASS" else "warn")
    print(f"\n{_c(DIM, block or raw or '')}\n")

    return {"status": verdict, "output": block or raw or "", "verdict": verdict}

def _run_generic(task, config, dry_run, session):
    """Run a non-BUILD, non-AUDIT task through a reasoning agent."""
    tid   = task.get("id", "?")
    agent = task.get("assigned_to", "planner")
    desc  = task.get("description") or task.get("codey_prompt", "")
    raw   = call_llm(agent, f"TASK: {desc}", config, dry_run)
    log_agent_run(session["session_id"], agent, tid, desc, raw or "")
    return {"status": "DONE", "output": raw or ""}

# ── New agent creation ────────────────────────────────────────────────────────
def handle_new_agents(director_out, config):
    """Parse director output for new agent creation requests."""
    if not director_out or "NEW_AGENTS_NEEDED: YES" not in director_out.upper():
        return
    log("Director requested new agent(s) — creating...", "info")
    in_def = False
    for line in director_out.splitlines():
        s = line.strip()
        if s.upper().startswith("NEW_AGENT_DEFINITIONS:"):
            in_def = True; continue
        if in_def and s.startswith("- "):
            # - agent_id: role description
            if ":" in s[2:]:
                agent_id, _, desc = s[2:].partition(":")
                agent_id = agent_id.strip().lower().replace(" ", "_")
                desc     = desc.strip()
                defn = create_agent(
                    agent_id,
                    name=agent_id.replace("_", " ").title() + " Agent",
                    description=desc,
                    config=config
                )
                ok(f"New agent created: {agent_id} → {desc[:50]}")
        elif in_def and s.startswith("PRIORITY:"):
            break

# ── Summary ───────────────────────────────────────────────────────────────────
def print_summary(session, results, human, workspace):
    complete = len(session.get("tasks_complete", []))
    failed   = len(session.get("tasks_failed",  []))
    total    = session.get("tasks_total", 0)

    banner("STARTAICORE — MISSION COMPLETE")
    print(f"\n  {_c(BOLD,'Session  ')} : {session['session_id']}")
    print(f"  {_c(BOLD,'Goal     ')} : {session['goal']}")
    print(f"  {_c(BOLD,'Tasks    ')} : {_c(GREEN,str(complete))} passed  "
          f"{_c(RED,str(failed))} failed  / {total} total")
    print(f"  {_c(BOLD,'Workspace')} : {workspace}\n")

    # Collect all files — from results AND scan output dirs
    all_files = []
    for r in results.values():
        all_files.extend(r.get("files", []))
    for pattern in [
        os.path.expanduser("~/startaicore/shared/*.py"),
        os.path.expanduser("~/startaicore/tools/credential_vault.py"),
        os.path.expanduser("~/startaicore/agent_scripts/*.py"),
        os.path.expanduser("~/startaicore_workspace/**/*.py"),
    ]:
        for f in glob.glob(pattern, recursive=True):
            # Skip test files left over from debugging
            if os.path.basename(f).startswith("test") and "agent" not in f:
                continue
            if f not in all_files:
                all_files.append(f)
    # Deduplicate: resolve all paths to absolute, remove ~ duplicates
    seen = set()
    deduped = []
    for f in all_files:
        resolved = os.path.realpath(os.path.expandvars(os.path.expanduser(f)))
        if resolved not in seen:
            seen.add(resolved)
            deduped.append(resolved)
    all_files = sorted(deduped)

    if all_files:
        print(f"  {_c(BOLD+GREEN,'✓ Files Created:')}")
        for fp in all_files:
            expanded = os.path.expandvars(os.path.expanduser(fp))
            exists   = os.path.isfile(expanded)
            icon = _c(GREEN,"✓") if exists else _c(RED,"✗")
            print(f"    {icon}  {fp}")
        print()

    print(human.render())
    print(f"  {_c(DIM,'Logs    : '+str(BASE_DIR/'logs'/'controller.log'))}")
    print(f"  {_c(DIM,'History : '+str(BASE_DIR/'memory'/'history.db'))}\n")

# ── Dry-run mocks ─────────────────────────────────────────────────────────────
def _mock(agent_id):
    mocks = {
        "director": """===DIRECTOR_OUTPUT===
MISSION: Build a complete Markdown note-taking CLI application for personal knowledge management.

GOAL_DETAIL:
Create a Python command-line tool that enables users to create, list, view, search, and delete Markdown-formatted notes. Notes are stored as individual .md files in a dedicated directory. The app must run in Termux on Android and on standard Linux. Designed for personal productivity.

RESEARCH_USED:
  - NONE (no market research needed for personal tool)

SUCCESS_CRITERIA:
  - python3 notes.py add "Title" "Body" creates a .md file
  - python3 notes.py list shows all notes with IDs
  - python3 notes.py view <id> displays formatted content
  - python3 notes.py search <term> finds matching notes
  - python3 notes.py delete <id> removes a note
  - README.md documents all usage

AGENT_TASKS:
  - build: Python 3 CLI notes.py with add/list/view/delete/search commands
  - build: config.py with NOTES_DIR, APP_NAME, VERSION constants
  - build: README.md with usage examples and install instructions
  - build: test_notes.py smoke test script

HUMAN_TASKS:
  - ACCOUNT: Create GitHub account to backup notes app | URL: https://github.com | COST: free
  - CONFIG: Set preferred notes directory by editing config.py NOTES_DIR after build

REQUIRED_AGENTS: director, planner, builder, auditor
NEW_AGENTS_NEEDED: NO
NEW_AGENT_DEFINITIONS:

PRIORITY: MEDIUM

CONSTRAINTS:
  - Platform: Termux on Android + standard Linux
  - Python 3 standard library only
  - No internet required at runtime

NOTES:
Good foundation for a future sync-enabled or web-accessible notes system.
===END_DIRECTOR_OUTPUT===""",

        "planner": """===PLANNER_OUTPUT===
PLAN_SUMMARY: Build notes CLI in 4 paired build+audit tasks covering core app, config, README, and tests.
TASK_COUNT: 8
PROJECT_NAME: notes_app
WORKSPACE: ~/startaicore_workspace/notes_app/

TASKS:

  TASK_001:
    ID: task_001
    TYPE: BUILD
    ASSIGNED_TO: builder
    CODEY_PROMPT: Create ~/startaicore_workspace/notes_app/notes.py — Python 3 CLI notes manager using argparse. Subcommands: add <title> <body> (creates UUID-named .md file with YAML frontmatter: id, title, created_at, tags=[]), list (prints table: ID | Title | Date), view <id> (prints full file content), delete <id> (removes file with confirmation), search <query> (case-insensitive grep on title+body). Notes stored in ~/notes/ directory (create if missing). ANSI colours: green success, red error, yellow warning. Handle FileNotFoundError, JSONDecodeError, KeyboardInterrupt. Add __main__ guard. Top-of-file docstring describing the app.
    EXPECTED_FILES:
      - ~/startaicore_workspace/notes_app/notes.py
    COMPLEXITY: HIGH
    DEPENDS_ON: NONE

  TASK_002:
    ID: task_002
    TYPE: AUDIT
    ASSIGNED_TO: auditor
    DESCRIPTION: Verify notes.py exists, passes syntax check, and implements all 5 subcommands
    CHECKS:
      - exists: ~/startaicore_workspace/notes_app/notes.py
      - syntax: python3 -m py_compile
      - functional: python3 notes.py --help shows subcommands
    DEPENDS_ON: task_001

  TASK_003:
    ID: task_003
    TYPE: BUILD
    ASSIGNED_TO: builder
    CODEY_PROMPT: Create ~/startaicore_workspace/notes_app/config.py — Python module with constants: NOTES_DIR = os.path.expanduser("~/notes"), APP_NAME = "notes", VERSION = "1.0.0", DATE_FORMAT = "%Y-%m-%d %H:%M:%S". Import os. Add os.makedirs(NOTES_DIR, exist_ok=True) at module level so directory is created on import. Add module docstring.
    EXPECTED_FILES:
      - ~/startaicore_workspace/notes_app/config.py
    COMPLEXITY: LOW
    DEPENDS_ON: task_001

  TASK_004:
    ID: task_004
    TYPE: AUDIT
    ASSIGNED_TO: auditor
    DESCRIPTION: Verify config.py exists and has all required constants
    CHECKS:
      - exists: ~/startaicore_workspace/notes_app/config.py
      - syntax: python3 -m py_compile
    DEPENDS_ON: task_003

  TASK_005:
    ID: task_005
    TYPE: BUILD
    ASSIGNED_TO: builder
    CODEY_PROMPT: Create ~/startaicore_workspace/notes_app/README.md — Markdown documentation for the notes CLI. Sections: Overview, Requirements (Python 3), Installation (clone/copy file), Usage (with example commands for all 5 subcommands, showing expected output), Notes Storage (explains ~/notes/ directory and .md file format), Configuration (how to change NOTES_DIR in config.py). Include a Quick Start section showing 3 commands to get started.
    EXPECTED_FILES:
      - ~/startaicore_workspace/notes_app/README.md
    COMPLEXITY: LOW
    DEPENDS_ON: task_001

  TASK_006:
    ID: task_006
    TYPE: AUDIT
    ASSIGNED_TO: auditor
    DESCRIPTION: Verify README.md exists and contains all required sections
    CHECKS:
      - exists: ~/startaicore_workspace/notes_app/README.md
    DEPENDS_ON: task_005

  TASK_007:
    ID: task_007
    TYPE: BUILD
    ASSIGNED_TO: builder
    CODEY_PROMPT: Create ~/startaicore_workspace/notes_app/test_notes.py — smoke test script. Tests: (1) add a test note titled "Test Note" with body "Hello Startaicore", (2) list notes and verify the test note appears, (3) search for "Hello" and verify it's found, (4) view the note by ID, (5) delete the note, (6) verify it's gone from list. Print PASS or FAIL for each step. Exit code 0 if all pass, 1 if any fail. Uses subprocess to call notes.py for each test.
    EXPECTED_FILES:
      - ~/startaicore_workspace/notes_app/test_notes.py
    COMPLEXITY: MEDIUM
    DEPENDS_ON: task_001

  TASK_008:
    ID: task_008
    TYPE: AUDIT
    ASSIGNED_TO: auditor
    DESCRIPTION: Verify test_notes.py exists and passes syntax check
    CHECKS:
      - exists: ~/startaicore_workspace/notes_app/test_notes.py
      - syntax: python3 -m py_compile
    DEPENDS_ON: task_007

HUMAN_CHECKPOINTS:
  - AFTER_TASK: task_008 | ACTION: Run tests to verify build: cd ~/startaicore_workspace/notes_app && python3 test_notes.py | BLOCKS: none

===END_PLANNER_OUTPUT===""",

        "auditor": """===AUDITOR_OUTPUT===
TASK_ID: task_001
VERDICT: PASS
SCORE: 92

FILES_CHECK:
  - ~/startaicore_workspace/notes_app/notes.py: EXISTS | 4821 bytes | OK

CHECKS:
  - files_exist:       PASS | notes.py present
  - syntax_valid:      PASS | no syntax errors
  - logic_complete:    PASS | add, list, view, delete, search all present
  - error_handling:    PASS | FileNotFoundError and JSONDecodeError handled
  - termux_compatible: PASS | stdlib only, no platform-specific deps
  - matches_spec:      PASS | argparse subcommands match CODEY_PROMPT spec

ISSUES:
  - NONE

REVISED_CODEY_PROMPT:
  NONE

APPROVED_FILES:
  - ~/startaicore_workspace/notes_app/notes.py

NOTES:
  Run python3 notes.py --help to verify CLI works end-to-end.
===END_AUDITOR_OUTPUT==="""
    }
    return mocks.get(agent_id, f"[DRY-RUN] Mock output for {agent_id}")

# ── Main ──────────────────────────────────────────────────────────────────────

# ── Iterative pass system ─────────────────────────────────────────────────────

def get_built_files():
    """Scan all output dirs and return list of files Codey has written."""
    patterns = [
        os.path.expanduser("~/startaicore/shared/*.py"),
        os.path.expanduser("~/startaicore/tools/credential_vault.py"),
        os.path.expanduser("~/startaicore/agent_scripts/*.py"),
        os.path.expanduser("~/startaicore_workspace/**/*"),  # all file types
    ]
    found = []
    for p in patterns:
        for f in glob.glob(p, recursive=True):
            if not os.path.isfile(f):
                continue
            name = os.path.basename(f)
            if name.startswith(".") or name.startswith("test"):
                continue
            found.append(f)
    return sorted(found)


def build_director_feedback(pass_num, results, built_files):
    """Tell the Director what happened last pass so it can plan the next."""
    if pass_num == 1:
        return ""
    lines = [f"\nPASS_NUMBER: {pass_num}"]
    lines.append("\nALREADY_BUILT:")
    if built_files:
        for f in built_files:
            try:
                rel = os.path.relpath(f, os.path.expanduser("~"))
                lines.append(f"  - ~/{rel}: {os.path.getsize(f)} bytes")
            except Exception:
                lines.append(f"  - {f}: {os.path.getsize(f)} bytes")
    else:
        lines.append("  - NONE")
    lines.append("\nBUILD_RESULTS:")
    if results:
        for tid, r in results.items():
            status = r.get("status", "?")
            files  = r.get("files", [])
            lines.append(f"  - {tid}: {status}"
                         + (f" ({', '.join(os.path.basename(f) for f in files)})" if files else ""))
    else:
        lines.append("  - NONE (first pass)")
    return "\n".join(lines)


def is_complete(director_out):
    """Check if Director declared the business complete."""
    if not director_out:
        return False
    u = director_out.upper()
    return "COMPLETE: YES" in u or "COMPLETE:YES" in u


def run_passes(goal, config, dry_run, session, human, codey, max_rev=3):
    """
    Iterative pass loop:
      Pass 1 → Director designs foundation → Planner → Builder → Auditor
      Pass 2 → Director reviews what exists → adds 1-2 agents → repeat
      ...until Director outputs COMPLETE: YES or max_passes reached
    """
    max_passes = config.get("workflow", {}).get("max_passes", 6)
    all_results = session.get("all_results", {})
    start_pass  = session.get("current_pass", 1)

    for pass_num in range(start_pass, max_passes + 1):
        section(f"PASS {pass_num}/{max_passes}")

        built_files = get_built_files()
        feedback    = build_director_feedback(pass_num, all_results, built_files)

        # ── Director ──────────────────────────────────────────────────────────
        director_prompt = f"USER GOAL:\n{goal}\n{feedback}"
        dir_out = phase_director(director_prompt, config, dry_run, session, human,
                                 pass_num=pass_num)
        if not dir_out:
            err("Director failed — stopping passes.")
            break

        if is_complete(dir_out):
            ok(f"Director declared business COMPLETE after pass {pass_num}.")
            cooldown("final pass cooldown", 30)
            break

        cooldown(f"after Director pass {pass_num}", 45)

        # ── Planner ───────────────────────────────────────────────────────────
        plan_out, tasks = phase_planner(dir_out, config, dry_run, session, human,
                                        pass_num=pass_num)
        if not tasks:
            err("Planner produced no tasks — stopping.")
            break

        cooldown(f"after Planner pass {pass_num}", 30)

        # ── Execute ───────────────────────────────────────────────────────────
        pass_results = phase_execute(
            tasks, plan_out, config, dry_run, session, codey, max_rev)
        all_results.update(pass_results)

        cooldown(f"end of pass {pass_num} — phone rest", 60)

        session["current_pass"] = pass_num + 1
        session["all_results"]  = all_results
        save_session(session)

        log(f"Pass {pass_num} complete — "
            f"{sum(1 for r in pass_results.values() if r.get('status') in ('PASS','DONE'))} "
            f"tasks succeeded.", "ok")

    return all_results

def main():
    parser = argparse.ArgumentParser(
        prog="startaicore",
        description="Startaicore — AI corporate board. Type your goal, the board does the rest.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python3 controller.py "Build a Markdown note-taking CLI app"
  python3 controller.py "Create a dropshipping business plan + website"
  python3 controller.py "Build an expense tracker for my freelance business"
  python3 controller.py --dry-run "Build a REST API with Flask"
  python3 controller.py --resume
  python3 controller.py --list-sessions
        """
    )
    parser.add_argument("goal", nargs="?", help="Your goal (what to build or plan)")
    parser.add_argument("--dry-run",       action="store_true", help="Test pipeline without LLMs/Codey")
    parser.add_argument("--resume",        action="store_true", help="Resume last session")
    parser.add_argument("--list-sessions", action="store_true", help="Show recent sessions")
    parser.add_argument("--status",        action="store_true", help="Show Codey daemon status")
    parser.add_argument("--max-revisions", type=int, default=3, help="Builder retry limit (default 3)")
    args = parser.parse_args()

    # Setup dirs
    for d in ["logs","memory","agents","human_tasks","research/cache"]:
        (BASE_DIR / d).mkdir(parents=True, exist_ok=True)

    config = load_config()

    if args.list_sessions:
        sessions = get_recent_sessions(10)
        banner("Recent Sessions")
        for s in sessions:
            print(f"  {s['session_id']}  [{s['state']}]  {s.get('goal','')[:60]}")
        return

    if args.status:
        codey = CodeyBridge(config)
        st = codey.status()
        banner("Codey-v2 Status")
        for k, v in st.items():
            print(f"  {k}: {v}")
        return

    # Kill any orphan llama-server from a previous crashed session
    try:
        import subprocess as _sp
        _sp.run(["pkill", "-f", "llama-server.*8190"],
                capture_output=True, timeout=5)
        time.sleep(1)
    except Exception:
        pass

    banner("STARTAICORE v3.0 — AI Corporate Board")

    # ── Load/create session ────────────────────────────────────────────────
    if args.resume:
        session = load_session()
        if not session.get("session_id"):
            err("No session to resume.")
            sys.exit(1)
        goal = session["goal"]
        ok(f"Resuming {session['session_id']}")
    else:
        if not args.goal:
            print(f"\n  {_c(BOLD+CYAN, '▶  What do you want to build?')} ", end="", flush=True)
            goal = input().strip()
        else:
            goal = args.goal
        if not goal:
            err("Please provide a goal.")
            sys.exit(1)
        session = new_session(goal)

    log(f"Goal     : {goal}", "info")
    log(f"Session  : {session['session_id']}", "info")
    log(f"Dry-run  : {args.dry_run}", "info")

    codey  = CodeyBridge(config)
    human  = HumanTasksCollector(str(HUMAN_TASKS_DIR))
    human.set_session(session["session_id"])

    # ── Verify Codey is available ──────────────────────────────────────────
    if not args.dry_run:
        section("Checking Codey-v2")
        st = codey.status()
        if not st["cli_found"]:
            err(f"codey2 not found at {st['codey_path']}")
            err("Fix: git clone https://github.com/Ishabdullah/Codey-v2 ~/codey-v2")
            err("     chmod +x ~/codey-v2/codey2 ~/codey-v2/codeyd2")
            sys.exit(1)
        ok("Codey-v2 ready (direct mode)")

    # ── Phases ────────────────────────────────────────────────────────────
    # ── Iterative pass loop ──────────────────────────────────────────────
    results = run_passes(goal, config, args.dry_run, session, human,
                         codey, args.max_revisions)

    close_session(session)
    workspace = os.path.expandvars(
        config.get("paths",{}).get("workspace","$HOME/startaicore_workspace"))
    print_summary(session, results, human, workspace)

if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\n  Interrupted.")
    finally:
        try:
            stop_server()
        except Exception:
            pass

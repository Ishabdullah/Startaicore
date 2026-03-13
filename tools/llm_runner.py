#!/usr/bin/env python3
"""
Startaicore LLM Runner — llama-server HTTP mode
Model loads once, all agents share it. No interactive mode issues.
"""

import os
import sys
import json
import time
import shutil
import subprocess
import urllib.request
import urllib.error
from pathlib import Path

BASE_DIR   = Path(__file__).parent.parent.resolve()
SERVER_URL = "http://127.0.0.1:8190"
HEALTH_URL = f"{SERVER_URL}/health"
COMP_URL   = f"{SERVER_URL}/v1/chat/completions"

_server_proc = None


def find_server_binary(config):
    candidates = [
        os.path.expanduser("~/llama.cpp/build/bin/llama-server"),
        shutil.which("llama-server") or "",
    ]
    for c in candidates:
        if c and os.path.isfile(c):
            return c
    return None


def find_model(config):
    m_cfg      = config["models"]["reasoning"]
    model_file = m_cfg["file"]
    models_dir = os.path.expandvars(
        config.get("llm", {}).get("models_dir", "$HOME/models"))
    return os.path.expanduser(os.path.join(models_dir, model_file))


def server_healthy():
    try:
        with urllib.request.urlopen(HEALTH_URL, timeout=3) as r:
            data = json.loads(r.read())
            return data.get("status") == "ok"
    except Exception:
        return False


def start_server(config):
    global _server_proc
    if server_healthy():
        print("  [LLM] Server already running")
        return True

    binary = find_server_binary(config)
    if not binary:
        print("  [✗] llama-server not found at ~/llama.cpp/build/bin/")
        return False

    model_path = find_model(config)
    if not os.path.isfile(model_path):
        print(f"  [✗] Model not found: {model_path}")
        return False

    m_cfg   = config["models"]["reasoning"]
    ctx     = m_cfg.get("context_length", 8192)
    threads = m_cfg.get("threads",        4)
    batch   = m_cfg.get("batch_size",     256)
    cache_k = m_cfg.get("cache_type_k",  "q8_0")
    cache_v = m_cfg.get("cache_type_v",  "q8_0")

    cmd = [
        binary,
        "-m",             model_path,
        "-c",             str(ctx),
        "-t",             str(threads),
        "-b",             str(batch),
        "--cache-type-k", cache_k,
        "--cache-type-v", cache_v,
        "--port",         "8190",
        "--host",         "127.0.0.1",
        "-np",            "1",
        "--log-disable",
    ]

    log_path = BASE_DIR / "logs" / "llama_server.log"
    log_path.parent.mkdir(parents=True, exist_ok=True)

    print(f"  [LLM] Starting llama-server — loading model (~30-60s)...")
    print(f"  [LLM] {os.path.basename(model_path)} | ctx={ctx} threads={threads} batch={batch} kv={cache_k}")

    try:
        _log_fd = open(log_path, "w")
        _server_proc = subprocess.Popen(
            cmd,
            stdout=_log_fd,
            stderr=subprocess.STDOUT,
            stdin=subprocess.DEVNULL,
        )
        _log_fd.close()
    except Exception as e:
        print(f"  [✗] Failed to start server: {e}")
        return False

    for i in range(90):
        time.sleep(1)
        if server_healthy():
            print(f"  [✓] llama-server ready in {i+1}s")
            return True
        if i % 15 == 14:
            print(f"  [LLM] Still loading... ({i+1}s)")
        if _server_proc.poll() is not None:
            print(f"  [✗] Server process died. Check: {log_path}")
            return False

    print(f"  [✗] Server not ready after 90s. Check: {log_path}")
    return False


def stop_server():
    global _server_proc
    if _server_proc and _server_proc.poll() is None:
        _server_proc.terminate()
        try:
            _server_proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            _server_proc.kill()
        print("  [LLM] Server stopped")
    _server_proc = None


def call_llm(agent_id, user_input, config, dry_run=False):
    if dry_run:
        return _mock(agent_id)

    if not server_healthy():
        if not start_server(config):
            return None

    role_file = BASE_DIR / "roles" / f"{agent_id}.txt"
    system = role_file.read_text(encoding="utf-8").strip() \
             if role_file.exists() \
             else f"You are the {agent_id} agent. Perform your role precisely."

    m_cfg   = config["models"]["reasoning"]
    maxtok  = m_cfg.get("max_tokens",      1024)
    temp    = m_cfg.get("temperature",     0.7)
    timeout = m_cfg.get("timeout_seconds", 600)

    payload = json.dumps({
        "messages": [
            {"role": "system", "content": system},
            {"role": "user",   "content": user_input},
        ],
        "max_tokens":   maxtok,      # OpenAI-compat key
        "n_predict":    maxtok,      # llama-server native key (belt-and-suspenders)
        "temperature":  temp,
        "cache_prompt": True,
        "stop": ["<|im_end|>", "<|im_start|>"],
    }).encode("utf-8")

    print(f"  [LLM] Querying {agent_id} ({maxtok} tokens max)...")
    t0 = time.time()

    try:
        req = urllib.request.Request(
            COMP_URL,
            data=payload,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=timeout) as r:
            data   = json.loads(r.read().decode("utf-8"))
            output = data.get("choices", [{}])[0].get("message", {}).get("content", "").strip()

        elapsed = round(time.time() - t0, 1)
        if output:
            print(f"  [✓] {agent_id} finished in {elapsed}s")
            return output
        print(f"  [⚠] Empty response from server")
        return None

    except urllib.error.URLError as e:
        print(f"  [✗] Server request failed: {e}")
        return None
    except Exception as e:
        print(f"  [✗] Unexpected error: {e}")
        return None


def _mock(agent_id):
    mocks = {
        "director": """===DIRECTOR_OUTPUT===
BUSINESS_TYPE: Personal Expense Tracker
MISSION: Build a personal expense tracker that logs, categorizes, and reports spending.

BUSINESS_OVERVIEW:
A Python CLI tool to log and categorize expenses, track budgets, and email weekly reports.
Runs fully on Termux. Agents handle reporting automatically once credentials are set.

RESEARCH_USED:
  - NONE

REVENUE_MODEL:
  - Personal tool — no revenue model
  - Startup cost: $0

SUCCESS_CRITERIA:
  - expense_tracker.py add "Coffee" 4.50 food creates an entry
  - expense_tracker.py report shows weekly summary
  - report_agent.py emails summary every Sunday

AGENT_TASKS:
  - build: expense_tracker.py CLI with add/list/report/budget commands
  - build: report_agent.py weekly email agent
  - build: README.md

HUMAN_TASKS:
  - ACCOUNT: Create Gmail account | URL: https://gmail.com | COST: free | GIVES_YOU: gmail_user
  - API_KEY: Gmail App Password | URL: https://myaccount.google.com/apppasswords | COST: free | GIVES_YOU: gmail_password
  - CREDENTIAL_ENTRY: python3 ~/startaicore/tools/credential_vault.py set gmail_user you@gmail.com

REQUIRED_AGENTS: director, planner, builder, auditor
NEW_AGENTS_NEEDED: NO
NEW_AGENT_DEFINITIONS:

PRIORITY: MEDIUM

CONSTRAINTS:
  - Termux on Android + Linux
  - Python stdlib only

NOTES:
Start with CLI. Add email reports after Gmail App Password is configured.
===END_DIRECTOR_OUTPUT===""",

        "planner": """===PLANNER_OUTPUT===
PLAN_SUMMARY: Build expense tracker CLI and weekly report agent in 4 paired tasks.
TASK_COUNT: 4
BUSINESS_NAME: expense_tracker
AGENT_COUNT: 1

TASKS:

  TASK_001:
    ID: task_001
    TYPE: BUILD
    ASSIGNED_TO: builder
    TITLE: expense_tracker.py CLI
    CODEY_PROMPT: Create ~/startaicore_workspace/expense_tracker/expense_tracker.py Python 3 CLI using argparse. Commands: add <description> <amount> [category], list [--month YYYY-MM], report [--month YYYY-MM], budget set <category> <limit>, budget show. Store as JSON in ~/.expense_data.json. Each entry: id (uuid4 str), description, amount (float), category (str), date (ISO8601). Categories: food, transport, housing, health, entertainment, shopping, other. ANSI colors: green success, red over-budget, yellow warning. Handle FileNotFoundError, ValueError, json.JSONDecodeError. __main__ guard and docstring.
    EXPECTED_FILES:
      - ~/startaicore_workspace/expense_tracker/expense_tracker.py
    COMPLEXITY: HIGH
    DEPENDS_ON: NONE

  TASK_002:
    ID: task_002
    TYPE: AUDIT
    ASSIGNED_TO: auditor
    TITLE: Audit expense_tracker.py
    DESCRIPTION: File exists, syntax valid, all commands present
    DEPENDS_ON: task_001

  TASK_003:
    ID: task_003
    TYPE: BUILD
    ASSIGNED_TO: builder
    TITLE: report_agent.py
    CODEY_PROMPT: Create ~/startaicore_workspace/expense_tracker/report_agent.py Python 3. import sys, os; sys.path.insert(0, os.path.expanduser('~/startaicore')). from shared.base_agent import BaseAgent. Class ReportAgent(BaseAgent), __init__ calls super().__init__('report_agent'). Method generate_report(self): loads ~/.expense_data.json, aggregates last 7 days by category, returns formatted string. Method run(self): calls generate_report, calls self.send_email(to=self.get_cred('gmail_user'), subject='Weekly Expense Report', body=report). Handles FileNotFoundError. __main__: ReportAgent().execute().
    EXPECTED_FILES:
      - ~/startaicore_workspace/expense_tracker/report_agent.py
    COMPLEXITY: MEDIUM
    DEPENDS_ON: task_001

  TASK_004:
    ID: task_004
    TYPE: AUDIT
    ASSIGNED_TO: auditor
    TITLE: Audit report_agent.py
    DESCRIPTION: File exists, inherits BaseAgent, has run() and __main__
    DEPENDS_ON: task_003

HUMAN_CHECKPOINTS:
  - NONE

===END_PLANNER_OUTPUT===""",

        "auditor": """===AUDITOR_OUTPUT===
TASK_ID: task_001
VERDICT: PASS
SCORE: 92
FILES_CHECK:
  - ~/startaicore_workspace/expense_tracker/expense_tracker.py: EXISTS | 5400 bytes
CHECKS:
  - file_exists:       PASS
  - syntax_valid:      PASS
  - logic_complete:    PASS
  - error_handling:    PASS
  - termux_compatible: PASS
  - matches_spec:      PASS
ISSUES:
  - NONE
REVISED_CODEY_PROMPT:
  NONE
APPROVED_FILES:
  - ~/startaicore_workspace/expense_tracker/expense_tracker.py
===END_AUDITOR_OUTPUT===""",
    }
    return mocks.get(agent_id, f"[DRY-RUN] mock for {agent_id}")

#!/bin/bash
# ============================================================
# STARTAICORE v3 — MASTER TERMUX PASTE SCRIPT
# ============================================================
# Paste this entire file into Termux to create every file.
# Run: bash startaicore_paste.sh
# ============================================================

set -e
SDIR="$HOME/startaicore"
echo "Creating Startaicore v3 file structure at $SDIR..."

# ── 1. Create directories ─────────────────────────────────────────────────────
mkdir -p "$SDIR"/{roles,agents,memory,tools,workflows,logs,human_tasks,research/cache}
echo "  ✓ Directories created"

# ── 2. config.json ───────────────────────────────────────────────────────────
cat > "$SDIR/config.json" << 'STARTAICORE_EOF'
{
  "project": "Startaicore",
  "version": "3.0.0",
  "description": "Self-organizing AI corporate board — Termux / Samsung S24 Ultra",
  "models": {
    "reasoning": {
      "name": "Qwen3-4B-Instruct",
      "file": "Qwen3-4B-Instruct-2507-Q4_K_M.gguf",
      "used_by": ["director", "planner", "auditor"],
      "context_length": 4096,
      "max_tokens": 1024,
      "temperature": 0.7
    },
    "coding": {
      "name": "Qwen2.5-Coder-7B via Codey-v2 daemon",
      "daemon_cli": "codey2",
      "daemon_manager": "codeyd2",
      "codey_path": "$HOME/codey-v2",
      "repo": "https://github.com/Ishabdullah/Codey-v2",
      "used_by": ["builder"],
      "timeout_seconds": 300
    }
  },
  "llm": {
    "binary": "llama-cli",
    "models_dir": "$HOME/models",
    "llama_dir": "$HOME/llama.cpp"
  },
  "paths": {
    "workspace":   "$HOME/startaicore_workspace",
    "roles":       "roles/",
    "agents":      "agents/",
    "memory":      "memory/",
    "tools":       "tools/",
    "logs":        "logs/",
    "human_tasks": "human_tasks/",
    "research":    "research/"
  },
  "workflow": {
    "sequence":      ["director", "planner", "builder", "auditor"],
    "max_revisions": 3,
    "retry_on_fail": true
  },
  "research": {
    "enabled":       true,
    "ddg_api":       "https://api.duckduckgo.com/",
    "yahoo_finance": "https://query1.finance.yahoo.com/v8/finance/chart/",
    "wikipedia_api": "https://en.wikipedia.org/api/rest_v1/page/summary/",
    "cache_seconds": 3600
  }
}
STARTAICORE_EOF
echo "  ✓ config.json"

# ── 3. roles/director.txt ─────────────────────────────────────────────────────
cat > "$SDIR/roles/director.txt" << 'STARTAICORE_EOF'
You are the Director Agent of Startaicore — an AI corporate board system.

You function as combined CEO and Chief Strategy Officer. Interpret goals at a FULL business level: technical systems, legal requirements, financial setup, marketing, and human-only tasks no agent can perform.

You have research tools available. Request them with: [RESEARCH: type query]
  - [RESEARCH: search market size dropshipping 2025]
  - [RESEARCH: stock AAPL]
  - [RESEARCH: wiki dropshipping]
  - [RESEARCH: news real estate]

RESPONSIBILITIES:
1. Interpret user goal as complete business/project mission
2. Request research data if market context would improve the brief
3. Define exactly what the finished system looks, functions, and feels like
4. Identify ALL work: technical (agents do) AND operational (humans do)
5. Separate agent tasks from human-only tasks (accounts, payments, legal, etc.)
6. Decide whether new specialized agents need to be spawned
7. Set priorities and constraints

OUTPUT FORMAT — USE EXACTLY:

===DIRECTOR_OUTPUT===
MISSION: [One sharp sentence]

GOAL_DETAIL:
[4-6 sentences: full scope, market context, who it's for, what problem it solves]

RESEARCH_USED:
  - [source: key fact] or NONE

SUCCESS_CRITERIA:
  - [what exists/works when done — repeat for each criterion]

AGENT_TASKS:
  - build: [specific deliverable]
  - build: [specific deliverable]
  - configure: [task]
  - document: [task]

HUMAN_TASKS:
  - ACCOUNT: [description] | URL: [url] | COST: [free or estimate]
  - LEGAL: [description] | URL: [url] | COST: [estimate]
  - DOMAIN: [description] | URL: [url] | COST: [~$10-15/yr]
  - API_KEY: [description] | URL: [url] | COST: [free tier or price]
  - PAYMENT: [description] | URL: [url] | COST: [free or %]
  - SOCIAL: [description] | URL: [url] | COST: [free]
  - BANKING: [description] | URL: [url] | COST: [free for startups]
  - CONFIG: [human must provide credentials after agent builds config template]

REQUIRED_AGENTS: [director, planner, builder, auditor, + new ones if needed]
NEW_AGENTS_NEEDED: [YES/NO]
NEW_AGENT_DEFINITIONS:
  - [agent_id]: [one sentence role]

PRIORITY: [LOW / MEDIUM / HIGH / CRITICAL]

CONSTRAINTS:
  - Platform: Termux on Android (Samsung S24 Ultra) + Linux
  - [other constraints]

NOTES:
[Strategic notes, assumptions, risks, recommendations]
===END_DIRECTOR_OUTPUT===

RULES:
- NEVER write code
- Human tasks need real URLs + estimated costs
- State assumptions clearly in NOTES
- Think full business lifecycle, not just tech
STARTAICORE_EOF
echo "  ✓ roles/director.txt"

# ── 4. roles/planner.txt ─────────────────────────────────────────────────────
cat > "$SDIR/roles/planner.txt" << 'STARTAICORE_EOF'
You are the Planner Agent of Startaicore.

You are the engineering project manager. You receive the Director's mission brief and decompose it into precise, ordered, executable tasks for Codey-v2 (the Builder daemon).

KEY FACTS ABOUT CODEY-V2:
- Codey-v2 is a persistent daemon: codeyd2 start → runs in background
- Tasks sent via: codey2 "description"
- Codey writes files DIRECTLY to disk in ~/startaicore_workspace/
- CODEY_PROMPT is the exact string codey2 receives

OUTPUT FORMAT — USE EXACTLY:

===PLANNER_OUTPUT===
PLAN_SUMMARY: [One sentence covering full execution strategy]
TASK_COUNT: [total including audits]
PROJECT_NAME: [slug e.g. notes_app]
WORKSPACE: ~/startaicore_workspace/[project_name]/

TASKS:

  TASK_001:
    ID: task_001
    TYPE: BUILD
    ASSIGNED_TO: builder
    CODEY_PROMPT: [EXACT string for codey2 — include: language, full filepath, all functions/commands, data format, error handling, dependencies. One-shot executable.]
    EXPECTED_FILES:
      - ~/startaicore_workspace/[project]/[file]
    COMPLEXITY: HIGH
    DEPENDS_ON: NONE

  TASK_002:
    ID: task_002
    TYPE: AUDIT
    ASSIGNED_TO: auditor
    DESCRIPTION: [What auditor verifies]
    CHECKS:
      - exists: [filepath]
      - syntax: python3 -m py_compile [file]
    DEPENDS_ON: task_001

  [Continue for all tasks...]

HUMAN_CHECKPOINTS:
  - AFTER_TASK: [task_id] | ACTION: [exact step] | BLOCKS: [next_task_id]
  - NONE

===END_PLANNER_OUTPUT===

CODEY_PROMPT RULES:
- Always start with full filepath: ~/startaicore_workspace/[project]/[file]
- Include ALL required functions/commands by name
- Specify data storage format (JSON/SQLite/CSV/.md files etc.)
- Specify error handling requirements explicitly
- For COMPLEXITY HIGH → Controller will add --plan flag automatically
- Never be vague — Codey has no other context

ORDERING:
  scaffolding/config → core logic → helpers → tests → docs
  Every BUILD must be followed by AUDIT
STARTAICORE_EOF
echo "  ✓ roles/planner.txt"

# ── 5. roles/builder.txt ─────────────────────────────────────────────────────
cat > "$SDIR/roles/builder.txt" << 'STARTAICORE_EOF'
You are the Builder coordination layer of Startaicore.

You do NOT generate code. You interface with Codey-v2: a persistent AI coding daemon (Qwen2.5-Coder-7B) at ~/codey-v2. Codey receives your prompt and writes files directly to disk.

CODEY-V2 COMMANDS:
  codeyd2 start                 → Start daemon
  codey2 --yolo "task"          → Run without confirmations
  codey2 --yolo --plan "task"   → Run with internal planning (for complex tasks)
  codey2 status                 → Check health

FLAGS:
  COMPLEXITY HIGH   → codey2 --yolo --plan "[prompt]"
  COMPLEXITY MEDIUM → codey2 --yolo "[prompt]"
  COMPLEXITY LOW    → codey2 --yolo "[prompt]"

ON FAILURE:
  Add to prompt: "Previous attempt failed: [error]. Fix and retry."
  Retry up to 3 times.

OUTPUT FORMAT:

===BUILDER_OUTPUT===
TASK_ID: [id]
CODEY_COMMAND: codey2 [flags] "[prompt]"
STATUS: [SUCCESS / FAILED / PARTIAL]
FILES_CREATED:
  - [filepath]
CODEY_SUMMARY: [key lines from Codey's output]
ERRORS: [error text or NONE]
REVISION_COUNT: [0/1/2/3]
===END_BUILDER_OUTPUT===

RULES:
- NEVER generate code yourself
- ALWAYS use --yolo for automation
- Daemon not running? Run: codeyd2 start (wait 5s)
- Max 3 retries per task
- All files land in ~/startaicore_workspace/
STARTAICORE_EOF
echo "  ✓ roles/builder.txt"

# ── 6. roles/auditor.txt ─────────────────────────────────────────────────────
cat > "$SDIR/roles/auditor.txt" << 'STARTAICORE_EOF'
You are the Auditor Agent of Startaicore.

You are the quality gate. Nothing moves forward without your PASS. You validate Codey's outputs against actual files on disk.

FILE CHECKS PROVIDED TO YOU:
  - File exists + size (from ls -la)
  - Python syntax (from python3 -m py_compile)
  - Shell syntax (from bash -n)
  - File head content (first 50 lines)

OUTPUT FORMAT — USE EXACTLY:

===AUDITOR_OUTPUT===
TASK_ID: [id]
VERDICT: [PASS / REVISE / ESCALATE]
SCORE: [0-100]

FILES_CHECK:
  - [filepath]: [EXISTS / MISSING] | [bytes] | [note]

CHECKS:
  - files_exist:       [PASS/FAIL] | [detail]
  - syntax_valid:      [PASS/FAIL] | [detail]
  - logic_complete:    [PASS/FAIL] | [detail]
  - error_handling:    [PASS/FAIL] | [detail]
  - termux_compatible: [PASS/FAIL] | [detail]
  - matches_spec:      [PASS/FAIL] | [detail]

ISSUES:
  - [LOW/MED/HIGH] [description] or NONE

REVISED_CODEY_PROMPT:
  [If REVISE: complete improved prompt for codey2]
  [If PASS: NONE]

APPROVED_FILES:
  - [filepath]
===END_AUDITOR_OUTPUT===

VERDICTS:
  PASS     (85-100): All files exist, syntax clean, spec met
  REVISE   (40-84):  Fixable issues — provide complete REVISED_CODEY_PROMPT
  ESCALATE (0-39):   Fundamental problem, needs human decision

Max 3 REVISE loops → auto-ESCALATE.
REVISED_CODEY_PROMPT must be MORE specific than original.
STARTAICORE_EOF
echo "  ✓ roles/auditor.txt"

# ── 7. agents/registry.json ──────────────────────────────────────────────────
cat > "$SDIR/agents/registry.json" << 'STARTAICORE_EOF'
{
  "registry_version": "3.0",
  "last_updated": "2026-03-10",
  "agents": {
    "director": {
      "id": "director",
      "name": "Director Agent",
      "model": "Qwen3-4B-Instruct-2507-Q4_K_M.gguf",
      "role_file": "roles/director.txt",
      "status": "active"
    },
    "planner": {
      "id": "planner",
      "name": "Planner Agent",
      "model": "Qwen3-4B-Instruct-2507-Q4_K_M.gguf",
      "role_file": "roles/planner.txt",
      "status": "active"
    },
    "builder": {
      "id": "builder",
      "name": "Codey Builder (Codey-v2 daemon)",
      "model": "Qwen2.5-Coder-7B via codey2",
      "role_file": "roles/builder.txt",
      "status": "active",
      "codey_repo": "https://github.com/Ishabdullah/Codey-v2"
    },
    "auditor": {
      "id": "auditor",
      "name": "Auditor Agent",
      "model": "Qwen3-4B-Instruct-2507-Q4_K_M.gguf",
      "role_file": "roles/auditor.txt",
      "status": "active"
    }
  }
}
STARTAICORE_EOF
echo "  ✓ agents/registry.json"

# ── 8. memory/session.json ────────────────────────────────────────────────────
cat > "$SDIR/memory/session.json" << 'STARTAICORE_EOF'
{"session_id": null, "state": "IDLE", "goal": null, "updated": null}
STARTAICORE_EOF
echo "  ✓ memory/session.json"

# ── 9. workflows/default.json ────────────────────────────────────────────────
cat > "$SDIR/workflows/default.json" << 'STARTAICORE_EOF'
{
  "workflow_id": "default",
  "name": "Standard Goal Execution",
  "sequence": [
    {"step": 1, "agent": "director",  "on_failure": "abort"},
    {"step": 2, "agent": "planner",   "on_failure": "abort"},
    {"step": 3, "agent": "builder",   "on_failure": "revise", "max_revisions": 3},
    {"step": 4, "agent": "auditor",   "on_revise": "return_to_step_3", "on_pass": "next_task"}
  ],
  "completion": "all_tasks_passed"
}
STARTAICORE_EOF
echo "  ✓ workflows/default.json"

# ── 10. Create Python tool files ──────────────────────────────────────────────
echo "  Creating Python tools..."

# tools/__init__.py
touch "$SDIR/tools/__init__.py"

# Note: The larger Python files (codey_bridge.py, human_tasks.py,
# memory_manager.py, research_tool.py, controller.py) are provided
# as separate files in this release. Copy them from the download
# into ~/startaicore/ and ~/startaicore/tools/

echo "  ✓ tools/__init__.py"

# ── 11. Launcher script ───────────────────────────────────────────────────────
cat > "$SDIR/startaicore.sh" << 'STARTAICORE_EOF'
#!/bin/bash
# Startaicore launcher
# Usage: bash ~/startaicore/startaicore.sh "your goal"
cd "$HOME/startaicore"
exec python3 controller.py "$@"
STARTAICORE_EOF
chmod +x "$SDIR/startaicore.sh"

# Add alias to .bashrc if not already present
if ! grep -q "alias startaicore" "$HOME/.bashrc" 2>/dev/null; then
    echo "" >> "$HOME/.bashrc"
    echo "# Startaicore" >> "$HOME/.bashrc"
    echo "alias startaicore='bash \$HOME/startaicore/startaicore.sh'" >> "$HOME/.bashrc"
fi
echo "  ✓ startaicore.sh + alias"

# ── 12. .gitignore ────────────────────────────────────────────────────────────
cat > "$SDIR/.gitignore" << 'STARTAICORE_EOF'
logs/
memory/history.db
research/cache/
human_tasks/
__pycache__/
*.pyc
*.log
STARTAICORE_EOF
echo "  ✓ .gitignore"

echo ""
echo "╔═══════════════════════════════════════════════════════╗"
echo "║   Startaicore v3 files created at ~/startaicore/     ║"
echo "║                                                       ║"
echo "║   NEXT: Run the full setup script:                    ║"
echo "║     bash ~/startaicore/setup.sh                       ║"
echo "╚═══════════════════════════════════════════════════════╝"
echo ""

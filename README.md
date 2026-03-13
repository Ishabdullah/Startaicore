# Startaicore v4.0
### Self-Building AI Business System — Samsung S24 Ultra / Termux

You tell it what business you want. It designs the AI workforce, builds every agent as a real running Python script, schedules them, and tells you exactly what accounts to create. Once you plug in your credentials, the agents run the business on their own.

---

## How It Works

```
You type:   startaicore "I want a dropshipping business"

Director  → Designs the AI workforce for that business
             (EmailAgent, SupplierAgent, OrderAgent, MarketingAgent, FinanceAgent)

Planner   → Writes precise build instructions for Codey

Codey     → Builds each agent as a real Python script on your device
             ~/startaicore/agent_scripts/email_agent.py
             ~/startaicore/agent_scripts/supplier_agent.py
             ~/startaicore/agent_scripts/order_agent.py
             ...

Auditor   → Validates every file Codey wrote

Scheduler → Sets up cron so agents run automatically

You get   → A complete AI business team running on your phone
           + A checklist of the accounts you need to create once
```

Once setup is done, you do almost nothing. Agents run on their own schedule.

---

## File Structure

```
~/startaicore/
│
├── controller.py              ← The brain. Run this to use Startaicore.
├── config.json                ← Model paths, settings, vault location
├── setup.sh                   ← One-time install script
├── startaicore.cron           ← Auto-generated agent schedule (created at runtime)
├── README.md                  ← This file
│
├── roles/                     ← System prompts for each core agent
│   ├── director.txt           ← CEO: designs the business and AI workforce
│   ├── planner.txt            ← PM: turns design into Codey build tasks
│   ├── builder.txt            ← Calls Codey-v2 daemon to write code
│   └── auditor.txt            ← Validates every file Codey produces
│
├── shared/                    ← Shared infrastructure all agents inherit
│   ├── __init__.py
│   └── base_agent.py          ← Parent class for every business agent
│
├── agent_scripts/             ← WHERE CODEY BUILDS YOUR BUSINESS AGENTS
│   ├── email_agent.py         ← (example — built by Codey at runtime)
│   ├── supplier_agent.py      ← (example — built by Codey at runtime)
│   └── ...                    ← All agents live here after build
│
├── tools/
│   ├── codey_bridge.py        ← Interface to the Codey-v2 daemon
│   ├── credential_vault.py    ← Stores your API keys securely
│   ├── research_tool.py       ← DuckDuckGo, Yahoo Finance, Wikipedia
│   ├── human_tasks.py         ← Generates your action checklist
│   └── memory_manager.py      ← Session history and agent registry
│
├── agents/
│   └── registry.json          ← Agent definitions (updated at runtime)
│
├── memory/
│   ├── session.json           ← Current session state
│   ├── history.db             ← SQLite task history
│   └── agent_states/          ← Per-agent state persistence
│
├── business/                  ← Business-specific files (created at runtime)
│   └── [business_name]/
│       ├── dashboard.py       ← Business metrics dashboard
│       └── README.md          ← Operations guide for your business
│
├── logs/
│   ├── controller.log         ← Controller run log
│   └── agents/                ← Per-agent logs (one file per agent)
│       ├── email_agent.log
│       └── ...
│
├── research/
│   └── cache/                 ← Cached research results (1hr TTL)
│
└── human_tasks/
    └── human_tasks.json       ← Your action checklist saved here
```

---

## Models Required

Both models go in `~/models/`

| Model | Used By | Size | Purpose |
|-------|---------|------|---------|
| Qwen3-4B-Instruct-2507-Q4_K_M.gguf | Director, Planner, Auditor | ~2.5GB | Reasoning, planning, strategy |
| qwen2.5-coder-7b-instruct-q4_k_m.gguf | Builder (via Codey-v2) | ~4.7GB | Writes all agent code |

**Download:**
```bash
# Reasoning model
wget -P ~/models/ https://huggingface.co/Qwen/Qwen3-4B-GGUF/resolve/main/Qwen3-4B-Instruct-2507-Q4_K_M.gguf

# Coding model (for Codey)
wget -P ~/models/ https://huggingface.co/Qwen/Qwen2.5-Coder-7B-Instruct-GGUF/resolve/main/qwen2.5-coder-7b-instruct-q4_k_m.gguf
```

---

## First Time Setup

```bash
# 1. Run the setup script (installs llama.cpp, Codey-v2, packages, PATH)
bash ~/startaicore/setup.sh

# 2. Reload your shell
source ~/.bashrc

# 3. Start the Codey coding daemon
codeyd2 start
codey2 status

# 4. Test without any models (dry run)
startaicore "test goal" --dry-run

# 5. Once models are downloaded, run for real
startaicore "I want a dropshipping business"
```

---

## Usage

```bash
# Build a business (Director designs it, Codey builds the agents)
startaicore "I want a dropshipping business"
startaicore "I want a content creation agency"
startaicore "I want a SaaS app that tracks freelance invoices"
startaicore "I want an affiliate marketing business"

# Test pipeline without models
startaicore "any goal" --dry-run

# Resume the last session
startaicore --resume

# See recent sessions
startaicore --list-sessions

# Check Codey daemon status
startaicore --status

# Limit how many times Builder retries a task
startaicore "my goal" --max-revisions 2
```

---

## After Startaicore Builds Your Business

Startaicore will print a **Human Action Checklist** — the only things you need to do yourself. These are things no AI can do (create accounts, verify identity, register legal entities).

**Example checklist for a dropshipping business:**
```
  🔴 [1]  Create Gmail account for business email
           → https://gmail.com
           💰 free

  🔴 [2]  Open Stripe account to accept payments
           → https://stripe.com
           💰 free + 2.9% per transaction

  🔴 [3]  Register domain name
           → https://namecheap.com
           💰 ~$10-15/yr

  🔴 [4]  Create Twitter/X developer account for marketing agent
           → https://developer.twitter.com
           💰 free tier

  🔴 [5]  Enter credentials so agents can run:
           python3 ~/startaicore/tools/credential_vault.py set gmail_user you@gmail.com
           python3 ~/startaicore/tools/credential_vault.py set gmail_password yourpassword
           python3 ~/startaicore/tools/credential_vault.py set stripe_api_key sk_live_xxx
```

Once you complete the checklist and enter your credentials, the agents run the business on their own.

---

## Managing Credentials

All API keys and passwords are stored securely in `~/.startaicore_vault.json`

```bash
# Add credentials after creating accounts
python3 ~/startaicore/tools/credential_vault.py set gmail_user        you@gmail.com
python3 ~/startaicore/tools/credential_vault.py set gmail_password    yourapppassword
python3 ~/startaicore/tools/credential_vault.py set stripe_api_key    sk_live_xxx
python3 ~/startaicore/tools/credential_vault.py set twitter_api_key   xxx
python3 ~/startaicore/tools/credential_vault.py set business_name     "My Business"
python3 ~/startaicore/tools/credential_vault.py set business_domain   mybusiness.com

# See what you have stored (values are masked)
python3 ~/startaicore/tools/credential_vault.py list

# Check if a specific agent has everything it needs
python3 ~/startaicore/tools/credential_vault.py check email_agent
python3 ~/startaicore/tools/credential_vault.py check marketing_agent
```

**Note:** The vault file is stored at `~/.startaicore_vault.json` with owner-only
permissions. Never add it to git.

---

## Running Agent Scripts Manually

After Codey builds your business agents, you can run any of them directly:

```bash
# Run a single agent once
python3 ~/startaicore/agent_scripts/email_agent.py
python3 ~/startaicore/agent_scripts/supplier_agent.py

# Check an agent's log
tail -f ~/startaicore/logs/agents/email_agent.log

# See an agent's last run state
cat ~/startaicore/memory/agent_states/email_agent_state.json
```

---

## Automatic Scheduling

Startaicore generates a cron file at `~/startaicore/startaicore.cron`
after building your business. To activate it:

```bash
# Install the schedule
crontab ~/startaicore/startaicore.cron

# Verify it's loaded
crontab -l

# Start Termux cron daemon (if not already running)
crond
```

After this, agents run automatically on their schedules — no action needed.

---

## What Agents Can Do On Their Own

Once credentials are set, agents can autonomously:

| Task | Agent |
|------|-------|
| Read and reply to customer emails | email_agent |
| Find and research suppliers | supplier_agent |
| Post to social media on schedule | marketing_agent |
| Track income and expenses | finance_agent |
| Monitor inventory levels | inventory_agent |
| Write product descriptions and content | content_agent |
| Find sales leads and send outreach | sales_agent |
| Monitor business metrics and alert you | monitor_agent |
| Process and confirm orders | order_agent |

## What Only You Can Do

| Task | Why |
|------|-----|
| Create email/bank/social accounts | Requires human identity verification |
| Register an LLC or business name | Government filing with ID |
| Buy a domain name | Requires a payment card |
| Generate API keys | Requires the account to exist first |
| Sign contracts | Legal identity required |

---

## Architecture

```
Sequential execution — only one agent active at a time:

  Director  → interprets goal, designs AI workforce, identifies human tasks
      ↓
  Planner   → breaks design into precise Codey build tasks
      ↓
  Builder   → sends each task to Codey-v2 daemon → files written to disk
      ↓
  Auditor   → validates each file → PASS / REVISE / ESCALATE
      ↓ (loops back to Builder on REVISE, max 3 retries)
  Summary   → lists all files created + prints human action checklist

Codey-v2 daemon:
  codeyd2 start          → starts Qwen2.5-Coder-7B daemon in background
  codey2 --yolo "task"   → writes file directly to disk, no confirmation
  codey2 --plan "task"   → uses internal planning for complex multi-file tasks
```

---

## Troubleshooting

**Codey daemon not starting:**
```bash
codeyd2 start
sleep 5
codey2 status
# If still failing, check: ls ~/codey-v2/
```

**llama-cli not found:**
```bash
ls ~/llama.cpp/build/bin/
# If missing, rebuild:
cd ~/llama.cpp && cmake -B build && cmake --build build -j4
```

**Model not found:**
```bash
ls ~/models/
# Check exact filename matches config.json
cat ~/startaicore/config.json | grep file
```

**Agent missing credentials:**
```bash
python3 ~/startaicore/tools/credential_vault.py check email_agent
```

**See full session log:**
```bash
cat ~/startaicore/logs/controller.log
```

**Start fresh:**
```bash
startaicore "my goal"   # creates a new session automatically
```

---

## Research Capability

The Director agent can pull live data before designing your business:
- **DuckDuckGo** — market research, competitor analysis
- **Yahoo Finance** — stock data, company financials
- **Wikipedia** — industry overviews
- **RSS news** — latest headlines for your sector

Research results are cached for 1 hour in `~/startaicore/research/cache/`

---

## Version History

| Version | What Changed |
|---------|-------------|
| v4.0 | Business-first architecture. Director now designs full AI workforces. Codey builds agent scripts. BaseAgent + credential vault added. |
| v3.0 | Sequential agents, Codey-v2 daemon integration, SQLite memory, research tool, human tasks checklist |
| v2.0 | Codey-v2 integration fixed, dry-run mode added |
| v1.0 | Initial prototype |

---

*Built to run on a Samsung S24 Ultra in Termux.*
*One goal. One command. An entire business.*

## Debugging Tips

### Codey daemon silent failure
If `codeyd2 start` fails silently, check:
  cat ~/.codey-v2/codey-v2.log

The daemon script uses `set -e` — any failed command exits immediately.
Common causes: llama-server binary not found, port 8080 already in use.

### LLM server silent failure  
  cat ~/startaicore/logs/llama-server.log

### Check what's on each port
  ss -tlnp | grep -E "8080|8190"

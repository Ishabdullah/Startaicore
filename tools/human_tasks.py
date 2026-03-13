#!/usr/bin/env python3
"""
Startaicore Human Tasks Collector
===================================
Tracks every action that requires a human:
  accounts, banking, legal, domains, API keys, payments, social media, config

Collected during Director + Planner phases.
Rendered as a clear numbered checklist at mission end.
Saved to human_tasks/human_tasks.json for reference.
"""

import json
import os
from pathlib import Path
from datetime import datetime

CATEGORIES = {
    "ACCOUNT":       "🔑  Account Creation",
    "BANKING":       "🏦  Banking & Finance",
    "LEGAL":         "⚖️   Legal / Registration",
    "DOMAIN":        "🌐  Domain & Hosting",
    "API_KEY":       "🔐  API Keys & Credentials",
    "PAYMENT":       "💳  Payment Processing",
    "SOCIAL":        "📱  Social Media",
    "COMMUNICATION": "📧  Communication Setup",
    "CONFIG":        "⚙️   Configuration (credentials needed)",
    "PHYSICAL":      "📦  Physical / Hardware",
    "OTHER":         "📋  Other",
}


class HumanTasksCollector:

    def __init__(self, output_dir):
        self.dir  = Path(output_dir)
        self.dir.mkdir(parents=True, exist_ok=True)
        self.tasks      = []
        self.session_id = None

    def set_session(self, sid):
        self.session_id = sid

    # ── Adding tasks ─────────────────────────────────────────────────────
    def add(self, category, description, url=None, cost=None,
            priority="MEDIUM", after_task=None):
        cat = category.strip().upper()
        # Normalise partial category names
        for key in CATEGORIES:
            if key in cat:
                cat = key
                break
        task = {
            "id":          f"ht_{len(self.tasks)+1:03d}",
            "category":    cat,
            "description": description,
            "url":         url,
            "cost":        cost,
            "priority":    priority,
            "status":      "PENDING",
            "after_task":  after_task,
            "added_at":    datetime.now().isoformat(),
        }
        self.tasks.append(task)
        return task["id"]

    # ── Parsing from agent outputs ────────────────────────────────────────
    def parse_director(self, director_output):
        """Parse HUMAN_TASKS block from Director output."""
        if not director_output:
            return 0
        count   = 0
        active  = False
        for line in director_output.splitlines():
            stripped = line.strip()
            if stripped == "HUMAN_TASKS:":
                active = True
                continue
            if active and (stripped.startswith("REQUIRED_AGENTS:") or
                           stripped.startswith("NEW_AGENTS_NEEDED:") or
                           stripped.startswith("PRIORITY:")):
                active = False
                continue
            if not active or not stripped.startswith("- "):
                continue
            content = stripped[2:]  # remove "- "
            if ":" not in content:
                continue
            raw_cat, _, rest = content.partition(":")
            cat  = raw_cat.strip().upper()
            rest = rest.strip()

            # Parse URL
            url = None
            if "URL:" in rest.upper():
                parts = rest.upper().split("URL:")
                url_raw = rest[len(parts[0]) + 4:].split("|")[0].strip()
                url = url_raw if url_raw.startswith("http") else None

            # Parse cost
            cost = None
            if "COST:" in rest.upper():
                ci = rest.upper().index("COST:")
                cost = rest[ci+5:].split("|")[0].strip()

            # Clean description
            desc = rest
            for token in [f"URL: {url}" if url else "", f"COST: {cost}" if cost else ""]:
                if token:
                    desc = desc.replace(token, "").strip(" |")

            priority = "HIGH" if cat in ("ACCOUNT", "LEGAL", "API_KEY", "BANKING") else "MEDIUM"
            self.add(cat, desc, url=url, cost=cost, priority=priority)
            count += 1
        return count

    def parse_planner(self, planner_output):
        """Parse HUMAN_CHECKPOINTS block from Planner output."""
        if not planner_output:
            return 0
        count  = 0
        active = False
        for line in planner_output.splitlines():
            stripped = line.strip()
            if stripped == "HUMAN_CHECKPOINTS:":
                active = True
                continue
            if active and stripped.startswith("===END"):
                active = False
                continue
            if not active or not stripped.startswith("- "):
                continue
            # - AFTER_TASK: task_003 | ACTION: description | BLOCKS: task_004
            content = stripped[2:]
            after  = None
            action = content
            if "AFTER_TASK:" in content.upper():
                parts  = content.split("|")
                at_raw = parts[0].upper().replace("AFTER_TASK:", "").strip()
                after  = at_raw.lower()
                for p in parts[1:]:
                    if "ACTION:" in p.upper():
                        action = p.split(":", 1)[1].strip()
                        break
            if action and action.upper() not in ("NONE", ""):
                self.add("CONFIG", action, after_task=after, priority="HIGH")
                count += 1
        return count

    # ── Save / load ───────────────────────────────────────────────────────
    def save(self):
        data = {
            "session_id":  self.session_id,
            "generated":   datetime.now().isoformat(),
            "total":       len(self.tasks),
            "pending":     sum(1 for t in self.tasks if t["status"] == "PENDING"),
            "tasks":       self.tasks
        }
        path = self.dir / "human_tasks.json"
        path.write_text(json.dumps(data, indent=2, ensure_ascii=False))
        return str(path)

    def mark_done(self, task_id):
        for t in self.tasks:
            if t["id"] == task_id:
                t["status"] = "COMPLETE"
                self.save()
                return True
        return False

    # ── Rendering ─────────────────────────────────────────────────────────
    def render(self):
        """Render human-readable terminal checklist."""
        if not self.tasks:
            return "\n  ✅  No manual tasks required — everything was automated.\n"

        W = 65
        lines = ["", "═" * W,
                 "  📋  HUMAN ACTION REQUIRED",
                 "  Complete these steps to make your system fully live.",
                 "  AI agents cannot do these for you.",
                 "═" * W, ""]

        # Group by category
        by_cat = {}
        for t in self.tasks:
            by_cat.setdefault(t["category"], []).append(t)

        n = 1
        for cat, tasks in by_cat.items():
            label = CATEGORIES.get(cat, f"📋  {cat}")
            lines += [f"  {label}", "  " + "─" * (W - 4)]
            for t in tasks:
                icon = "🔴" if t["priority"] == "HIGH" else "🟡" if t["priority"] == "MEDIUM" else "🟢"
                lines.append(f"  {icon} [{n}]  {t['description']}")
                if t.get("url"):
                    lines.append(f"          → {t['url']}")
                if t.get("cost"):
                    lines.append(f"          💰 {t['cost']}")
                if t.get("after_task"):
                    lines.append(f"          ⏱️  Do after agent task: {t['after_task']}")
                lines.append("")
                n += 1

        lines += ["═" * W,
                  f"  Total: {len(self.tasks)} manual tasks  |  "
                  f"Saved to: human_tasks/human_tasks.json",
                  "═" * W, ""]
        return "\n".join(lines)

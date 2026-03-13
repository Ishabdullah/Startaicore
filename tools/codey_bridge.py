#!/usr/bin/env python3
"""
Startaicore Codey Bridge
Sends tasks to Codey-v2 and returns results.

Key fix: pipe empty stdin so codey2 exits after completing one task.
Codey uses port 8080 for its llama-server.
Startaicore uses port 8190 for its llama-server.
They never conflict.
"""

import os
import sys
import shutil
import subprocess
import time
from pathlib import Path


class CodeyBridge:

    def __init__(self, config):
        codey_cfg        = config.get("models", {}).get("coding", {})
        self.cli_name    = codey_cfg.get("daemon_cli",     "codey2")
        self.daemon_name = codey_cfg.get("daemon_manager", "codeyd2")
        self.codey_path  = os.path.expandvars(
            codey_cfg.get("codey_path", "$HOME/codey-v2"))
        self.timeout     = codey_cfg.get("timeout_seconds", 300)
        self.workspace   = os.path.expandvars(
            config.get("paths", {}).get("workspace",
                "$HOME/startaicore_workspace"))
        Path(self.workspace).mkdir(parents=True, exist_ok=True)

    # ── Find binaries ─────────────────────────────────────────────────────
    def _find(self, name):
        if shutil.which(name):
            return name
        local = os.path.join(self.codey_path, name)
        if os.path.isfile(local) and os.access(local, os.X_OK):
            return local
        return None

    def find_cli(self):
        return self._find(self.cli_name)

    def find_daemon(self):
        return self._find(self.daemon_name)

    # ── Daemon lifecycle ──────────────────────────────────────────────────
    def is_running(self):
        daemon = self.find_daemon()
        if not daemon:
            return False
        try:
            r = subprocess.run(
                [daemon, "status"],
                capture_output=True, text=True, timeout=8
            )
            out = (r.stdout + r.stderr).lower()
            return "running" in out and "not running" not in out
        except Exception:
            return False

    def start_daemon(self):
        daemon = self.find_daemon()
        if not daemon:
            return {"success": False,
                    "error": f"codeyd2 not found at {self.codey_path}"}
        print("    [Codey] Starting daemon...")
        try:
            subprocess.Popen(
                [daemon, "start"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL
            )
            time.sleep(5)
            if self.is_running():
                return {"success": True}
            return {"success": False,
                    "error": "Daemon started but not responding after 5s"}
        except Exception as e:
            return {"success": False, "error": str(e)}

    def ensure_running(self):
        if self.is_running():
            return {"success": True}
        return self.start_daemon()

    # ── Run a task ────────────────────────────────────────────────────────
    def run(self, prompt, use_plan=False, yolo=True):
        """
        Send a task to Codey-v2 in direct mode (no daemon needed).
        Empty stdin (input=b"") signals EOF so codey2 exits after one task.
        """
        cli = self.find_cli()
        if not cli:
            return {
                "success":    False,
                "error":      f"codey2 not found at {self.codey_path}",
                "stdout":     "",
                "stderr":     "",
                "returncode": -1,
                "command":    ""
            }

        cmd = [cli]
        if yolo:     cmd.append("--yolo")
        cmd.append("--no-resume")  # always start fresh — no stale session context
        if use_plan: cmd.append("--plan")
        cmd.append(prompt)

        cmd_str = " ".join(f'"{c}"' if " " in c else c for c in cmd)
        print(f"    [Codey] {cmd_str[:120]}...")

        try:
            result = subprocess.run(
                cmd,
                input=b"",   # stdin closed; codey2 exits via one_shot logic not EOF
                capture_output=True,
                timeout=self.timeout,
                cwd=self.workspace
            )
            stdout = result.stdout.decode("utf-8", errors="replace").strip()
            stderr = result.stderr.decode("utf-8", errors="replace").strip()
            return {
                "success":    result.returncode == 0,
                "stdout":     stdout,
                "stderr":     stderr,
                "returncode": result.returncode,
                "command":    cmd_str
            }
        except subprocess.TimeoutExpired:
            return {
                "success":    False,
                "error":      f"Timeout after {self.timeout}s",
                "stdout":     "",
                "stderr":     "",
                "returncode": -1,
                "command":    cmd_str
            }
        except Exception as e:
            return {
                "success":    False,
                "error":      str(e),
                "stdout":     "",
                "stderr":     "",
                "returncode": -1,
                "command":    cmd_str
            }

    # ── File checks (used by Auditor) ─────────────────────────────────────
    def check_files(self, paths):
        results = {}
        for p in paths:
            expanded = os.path.expandvars(os.path.expanduser(p.strip()))
            exists   = os.path.isfile(expanded)
            size     = os.path.getsize(expanded) if exists else 0
            results[p] = {"exists": exists, "path": expanded, "size_bytes": size}
        return results

    def syntax_check(self, filepath):
        expanded = os.path.expandvars(os.path.expanduser(filepath))
        if not os.path.isfile(expanded):
            return {"ok": False, "error": "File not found"}
        if not expanded.endswith(".py"):
            return {"ok": True, "note": "Non-Python, skipped"}
        r = subprocess.run(
            ["python3", "-m", "py_compile", expanded],
            capture_output=True, text=True, timeout=10
        )
        return {"ok": r.returncode == 0, "stderr": r.stderr.strip()}

    def read_head(self, filepath, lines=50):
        expanded = os.path.expandvars(os.path.expanduser(filepath))
        try:
            with open(expanded, "r", encoding="utf-8") as f:
                content = "".join(f.readlines()[:lines])
            return {"ok": True, "content": content}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def status(self):
        cli     = self.find_cli()
        daemon  = self.find_daemon()
        running = self.is_running()
        return {
            "cli_found":    bool(cli),
            "daemon_found": bool(daemon),
            "running":      running,
            "codey_path":   self.codey_path,
            "workspace":    self.workspace
        }

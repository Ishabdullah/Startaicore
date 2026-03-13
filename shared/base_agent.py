#!/usr/bin/env python3
"""
Startaicore BaseAgent
Every business agent Codey builds inherits from this.

Usage in any agent Codey writes:
    import sys, os
    sys.path.insert(0, os.path.expanduser('~/startaicore'))
    from shared.base_agent import BaseAgent

    class EmailAgent(BaseAgent):
        def run(self):
            user = self.get_cred('gmail_user')
            ...

    if __name__ == '__main__':
        EmailAgent().execute()
"""

import os, sys, json, time, datetime, traceback
from pathlib import Path

SA_ROOT = Path(__file__).parent.parent.resolve()

class BaseAgent:
    def __init__(self, agent_id, config_override=None):
        self.agent_id   = agent_id
        self.started_at = datetime.datetime.now()
        self.run_count  = 0
        self.errors     = []
        self.results    = []
        self.root       = SA_ROOT
        self.log_dir    = SA_ROOT / "logs" / "agents"
        self.state_dir  = SA_ROOT / "memory" / "agent_states"
        self.log_dir.mkdir(parents=True, exist_ok=True)
        self.state_dir.mkdir(parents=True, exist_ok=True)
        self.log_file   = self.log_dir / f"{agent_id}.log"
        self.state_file = self.state_dir / f"{agent_id}_state.json"
        self.config     = self._load_config(config_override)
        self._creds     = None
        self.log(f"Agent {agent_id} initialized")

    # ── Config ────────────────────────────────────────────
    def _load_config(self, override=None):
        cfg = {}
        p = self.root / "config.json"
        if p.exists():
            try: cfg = json.loads(p.read_text())
            except Exception as e: print(f"[BaseAgent] Config load error: {e}")
        if override: cfg.update(override)
        return cfg

    # ── Credentials ───────────────────────────────────────
    def get_cred(self, key, default=None):
        """Load a credential from vault. Never hardcode credentials."""
        if self._creds is None:
            self._creds = self._load_vault()
        val = self._creds.get(key, default)
        if val is None:
            self.log(f"Credential '{key}' not set. Run: python3 tools/credential_vault.py set {key} VALUE", "WARN")
        return val

    def _load_vault(self):
        vpath = Path(os.path.expanduser("~/.startaicore_vault.json"))
        if not vpath.exists():
            self.log("Vault not found. Run: python3 ~/startaicore/tools/credential_vault.py set KEY VALUE", "WARN")
            return {}
        try:
            return json.loads(vpath.read_text()).get("credentials", {})
        except Exception as e:
            self.log(f"Vault load error: {e}", "ERROR")
            return {}

    def has_creds(self, *keys):
        missing = [k for k in keys if not self.get_cred(k)]
        if missing:
            self.log(f"Missing credentials: {', '.join(missing)}", "WARN")
            return False
        return True

    # ── Logging ───────────────────────────────────────────
    def log(self, msg, level="INFO"):
        ts   = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        line = f"[{ts}] [{self.agent_id.upper()}] [{level}] {msg}"
        print(line)
        try:
            with open(self.log_file, "a", encoding="utf-8") as f:
                f.write(line + "\n")
        except Exception as e: pass  # silenced

    # ── State ─────────────────────────────────────────────
    def load_state(self):
        if self.state_file.exists():
            try: return json.loads(self.state_file.read_text())
            except Exception as e: pass  # silenced
        return {"last_run": None, "run_count": 0}

    def save_state(self, state):
        state["updated"] = datetime.datetime.now().isoformat()
        try: self.state_file.write_text(json.dumps(state, indent=2))
        except Exception as e: self.log(f"State save error: {e}", "ERROR")

    # ── Results ───────────────────────────────────────────
    def record_result(self, action, status, detail=""):
        r = {"timestamp": datetime.datetime.now().isoformat(),
             "agent": self.agent_id, "action": action,
             "status": status, "detail": str(detail)[:500]}
        self.results.append(r)
        self.log(f"{action} → {status}: {str(detail)[:100]}")
        return r

    def record_error(self, error, context=""):
        self.errors.append({"timestamp": datetime.datetime.now().isoformat(),
                            "context": context, "error": str(error),
                            "traceback": traceback.format_exc()})
        self.log(f"ERROR in {context}: {error}", "ERROR")

    # ── Run interface ──────────────────────────────────────
    def run(self):
        """Override this in every subclass."""
        raise NotImplementedError(f"{self.agent_id}.run() not implemented")

    def execute(self):
        """Safe wrapper — handles errors, updates state, logs duration."""
        state = self.load_state()
        self.run_count = state.get("run_count", 0) + 1
        t0 = time.time()
        self.log(f"Starting run #{self.run_count}")
        try:
            self.run()
            status = "SUCCESS"
        except KeyboardInterrupt:
            self.log("Interrupted", "WARN"); status = "INTERRUPTED"
        except Exception as e:
            self.record_error(e, "execute()"); status = "ERROR"
        elapsed = round(time.time() - t0, 2)
        self.log(f"Run #{self.run_count} complete in {elapsed}s — {status}")
        state.update({"last_run": datetime.datetime.now().isoformat(),
                      "run_count": self.run_count, "last_status": status,
                      "error_count": len(self.errors)})
        self.save_state(state)
        return status

    # ── Utilities agents use ───────────────────────────────
    def fetch_url(self, url, headers=None, timeout=15):
        from urllib.request import urlopen, Request
        from urllib.error import URLError, HTTPError
        try:
            req = Request(url, headers=headers or {"User-Agent": "Startaicore/4.0"})
            with urlopen(req, timeout=timeout) as r:
                return r.status, r.read().decode("utf-8", errors="replace")
        except HTTPError as e: return e.code, str(e)
        except URLError  as e: return 0, str(e)

    def send_email(self, to, subject, body):
        """Send email via Gmail SMTP. Needs: gmail_user, gmail_password in vault."""
        import smtplib
        from email.mime.text import MIMEText
        user = self.get_cred("gmail_user")
        pwd  = self.get_cred("gmail_password")
        if not user or not pwd:
            self.log("Cannot send — gmail_user or gmail_password not set", "WARN")
            return False
        msg = MIMEText(body)
        msg["Subject"] = subject
        msg["From"]    = user
        msg["To"]      = to
        try:
            with smtplib.SMTP("smtp.gmail.com", 587) as s:
                s.starttls(); s.login(user, pwd); s.send_message(msg)
            self.log(f"Email sent to {to}: {subject}")
            return True
        except Exception as e:
            self.record_error(e, f"send_email to {to}")
            return False

    def load_json(self, path, default=None):
        try: return json.loads(Path(os.path.expanduser(str(path))).read_text())
        except: return default if default is not None else {}

    def save_json(self, path, data):
        p = Path(os.path.expanduser(str(path)))
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(data, indent=2))

    def search_web(self, query):
        """Quick DuckDuckGo search, returns list of summaries."""
        from urllib.parse import urlencode
        url = "https://api.duckduckgo.com/?" + urlencode({
            "q": query, "format": "json", "no_html": "1", "skip_disambig": "1"})
        s, text = self.fetch_url(url)
        if s != 200: return []
        try:
            d = json.loads(text)
            out = []
            if d.get("Abstract"): out.append(d["Abstract"])
            for t in d.get("RelatedTopics", [])[:5]:
                if isinstance(t, dict) and t.get("Text"): out.append(t["Text"])
            return out
        except: return []

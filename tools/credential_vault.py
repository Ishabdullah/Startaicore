#!/usr/bin/env python3
"""
Startaicore Credential Vault
Stores API keys and passwords for business agents.
Location: ~/.startaicore_vault.json (never commit this)

Usage:
  python3 credential_vault.py set gmail_user you@gmail.com
  python3 credential_vault.py set stripe_api_key sk_live_xxx
  python3 credential_vault.py get gmail_user
  python3 credential_vault.py list
  python3 credential_vault.py check email_agent
"""

import os, sys, json, stat, argparse
from pathlib import Path
from datetime import datetime

VAULT_PATH = Path(os.path.expanduser("~/.startaicore_vault.json"))

AGENT_REQUIREMENTS = {
    "email_agent":     ["gmail_user", "gmail_password"],
    "sales_agent":     ["gmail_user", "gmail_password", "business_email"],
    "marketing_agent": ["twitter_api_key", "twitter_api_secret", "twitter_bearer_token"],
    "finance_agent":   ["stripe_api_key", "business_name"],
    "shopify_agent":   ["shopify_store", "shopify_api_key", "shopify_api_password"],
    "content_agent":   ["business_name", "business_domain"],
    "monitor_agent":   ["gmail_user", "gmail_password", "business_email"],
}

def _load():
    if not VAULT_PATH.exists():
        return {"credentials": {}, "created": datetime.now().isoformat(), "meta": {}}
    try:
        return json.loads(VAULT_PATH.read_text())
    except Exception as e:
        print(f"Error reading vault: {e}")
        return {"credentials": {}, "meta": {}}

def _save(vault):
    vault["updated"] = datetime.now().isoformat()
    VAULT_PATH.write_text(json.dumps(vault, indent=2))
    try:
        os.chmod(VAULT_PATH, stat.S_IRUSR | stat.S_IWUSR)
    except Exception:
        pass

def set_cred(key, value):
    v = _load()
    v.setdefault("credentials", {})[key.strip()] = value.strip()
    v.setdefault("meta", {})[key.strip()] = {"set_at": datetime.now().isoformat()}
    _save(v)
    print(f"✓ Set: {key}")

def get_cred(key):
    v = _load()
    val = v.get("credentials", {}).get(key)
    print(f"{key} = {val}" if val else f"✗ Not set: {key}")
    return val

def delete_cred(key):
    v = _load()
    if key in v.get("credentials", {}):
        del v["credentials"][key]
        v.get("meta", {}).pop(key, None)
        _save(v)
        print(f"✓ Deleted: {key}")
    else:
        print(f"✗ Not found: {key}")

def list_creds():
    v = _load()
    creds = v.get("credentials", {})
    meta  = v.get("meta", {})
    if not creds:
        print(f"Vault empty. Location: {VAULT_PATH}")
        return
    print(f"\nVault: {VAULT_PATH}  ({len(creds)} credentials)\n")
    for key in sorted(creds):
        val    = creds[key]
        masked = val[:3] + "*" * max(3, len(val)-3)
        set_at = meta.get(key, {}).get("set_at", "")[:10]
        print(f"  {key:35s} {masked:25s} {set_at}")
    print()

def check_agent(agent_id):
    reqs = AGENT_REQUIREMENTS.get(agent_id)
    if not reqs:
        print(f"Unknown agent: {agent_id}. Known: {', '.join(AGENT_REQUIREMENTS)}")
        return
    v     = _load()
    creds = v.get("credentials", {})
    print(f"\nCredential check — {agent_id}:\n")
    ok = True
    for key in reqs:
        if key in creds:
            print(f"  ✓ {key}")
        else:
            print(f"  ✗ {key}  ← MISSING")
            print(f"       python3 ~/startaicore/tools/credential_vault.py set {key} VALUE")
            ok = False
    print(f"\n  {'✓ Ready to run' if ok else '✗ Set missing credentials first'}\n")

def load_all():
    """Used by BaseAgent to load credentials at runtime."""
    return _load().get("credentials", {})

if __name__ == "__main__":
    p = argparse.ArgumentParser(description="Startaicore Credential Vault")
    s = p.add_subparsers(dest="cmd")
    a = s.add_parser("set");    a.add_argument("key"); a.add_argument("value")
    b = s.add_parser("get");    b.add_argument("key")
    c = s.add_parser("delete"); c.add_argument("key")
    s.add_parser("list")
    d = s.add_parser("check");  d.add_argument("agent_id", nargs="?")
    args = p.parse_args()

    if   args.cmd == "set":    set_cred(args.key, args.value)
    elif args.cmd == "get":    get_cred(args.key)
    elif args.cmd == "delete": delete_cred(args.key)
    elif args.cmd == "list":   list_creds()
    elif args.cmd == "check":
        if args.agent_id:
            check_agent(args.agent_id)
        else:
            [check_agent(a) for a in AGENT_REQUIREMENTS]
    else:
        p.print_help()
        print("\nExamples after creating your accounts:")
        print("  python3 credential_vault.py set gmail_user       you@gmail.com")
        print("  python3 credential_vault.py set gmail_password   yourapppassword")
        print("  python3 credential_vault.py set stripe_api_key   sk_live_xxx")
        print("  python3 credential_vault.py list")
        print("  python3 credential_vault.py check email_agent")

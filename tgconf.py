"""Shared config for server.py and login.py: .env loading and the chat allowlist. Stdlib only."""
import os

HERE = os.path.dirname(os.path.abspath(__file__))
SESSION = os.path.join(HERE, "tg")  # Telethon adds ".session"
SESSION_FILE = SESSION + ".session"


def load_env(path=os.path.join(HERE, ".env")):
    """Read KEY=VALUE lines into os.environ (existing variables win, e.g. from systemd)."""
    if not os.path.exists(path):
        return
    with open(path) as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            k, v = k.strip(), v.strip()
            if len(v) >= 2 and v[0] == v[-1] and v[0] in "\"'":
                v = v[1:-1]
            os.environ.setdefault(k, v)


def api_credentials():
    """(api_id, api_hash) or None when not filled in yet."""
    api_id, api_hash = os.environ.get("TG_API_ID", "").strip(), os.environ.get("TG_API_HASH", "").strip()
    if not api_id.isdigit() or not api_hash:
        return None
    return int(api_id), api_hash


def parse_allowed(raw):
    """TG_ALLOWED -> set of entries: '*', numeric chat ids as strings, '@username' lowercased."""
    out = set()
    for item in (raw or "").replace(";", ",").split(","):
        item = item.strip()
        if not item:
            continue
        if item == "*":
            out.add("*")
        elif item.lstrip("-").isdigit():
            out.add(str(int(item)))
        else:
            out.add("@" + item.lstrip("@").lower())
    return out


def is_allowed(allowed, peer_id, username=None):
    """Empty allowlist allows nothing (fail closed)."""
    if "*" in allowed:
        return True
    if str(peer_id) in allowed:
        return True
    return bool(username) and "@" + username.lower() in allowed

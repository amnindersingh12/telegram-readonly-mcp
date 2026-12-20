"""End-to-end smoke test without Telegram credentials: starts server.py in HTTP and stdio mode and checks
initialize, tools/list, the secret path, and that tools fail closed. Run: python smoke_test.py"""
import json
import os
import secrets
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
INIT = {"jsonrpc": "2.0", "id": 1, "method": "initialize",
        "params": {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "smoke", "version": "1"}}}
TOOLS = ["list_chats", "read_messages", "search_messages"]


def env(**extra):
    e = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "TG_DATA_DIR": tempfile.mkdtemp()}
    e.update(extra)
    return e


def post(url, msg):
    req = urllib.request.Request(url, json.dumps(msg).encode(), {
        "Content-Type": "application/json", "Accept": "application/json, text/event-stream",
        "MCP-Protocol-Version": "2025-06-18"})
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status, json.loads(r.read() or b"null")
    except urllib.error.HTTPError as e:
        return e.code, None


def check(cond, what):
    print(("ok   " if cond else "FAIL ") + what)
    if not cond:
        sys.exit(1)


def test_http():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    secret = secrets.token_urlsafe(32)
    p = subprocess.Popen([sys.executable, os.path.join(HERE, "server.py")], cwd=tempfile.mkdtemp(),
                         env=env(TG_MCP_SECRET=secret, TG_MCP_PORT=str(port)),
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        base = f"http://127.0.0.1:{port}"
        for _ in range(50):
            try:
                code, body = post(f"{base}/{secret}/mcp", INIT)
                break
            except OSError:
                time.sleep(0.2)
        else:
            check(False, "http server started")
        check(code == 200 and body["result"]["serverInfo"]["name"] == "telegram-readonly", "http initialize 200")
        check(post(f"{base}/mcp", INIT)[0] == 404, "http without secret -> 404")
        check(post(f"{base}/{'x' * 43}/mcp", INIT)[0] == 404, "http wrong secret -> 404")
        _, body = post(f"{base}/{secret}/mcp", {"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
        tools = body["result"]["tools"]
        check([t["name"] for t in tools] == TOOLS, "http tools/list")
        check(all(t["annotations"]["readOnlyHint"] for t in tools), "all tools marked read-only")
        _, body = post(f"{base}/{secret}/mcp", {"jsonrpc": "2.0", "id": 3, "method": "tools/call",
                                                "params": {"name": "list_chats", "arguments": {}}})
        check(body["result"].get("isError") is True, "tool fails closed without config")
    finally:
        p.terminate()
        p.wait(10)


def test_secret_required():
    r = subprocess.run([sys.executable, os.path.join(HERE, "server.py")], env=env(TG_MCP_SECRET="short"),
                       capture_output=True, text=True, timeout=30)
    check(r.returncode != 0 and "TG_MCP_SECRET" in r.stderr, "refuses to start with a short secret")
    r = subprocess.run([sys.executable, os.path.join(HERE, "server.py")],
                       env=env(TG_MCP_SECRET=secrets.token_urlsafe(32), TG_MCP_HOST="0.0.0.0"),
                       capture_output=True, text=True, timeout=30)
    check(r.returncode != 0 and "non-loopback" in r.stderr, "refuses to listen on 0.0.0.0")


def test_stdio():
    msgs = [INIT, {"jsonrpc": "2.0", "method": "notifications/initialized"},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/list"}]
    p = subprocess.Popen([sys.executable, os.path.join(HERE, "server.py")], env=env(TG_MCP_TRANSPORT="stdio"),
                         stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
    try:
        replies = {}
        for m in msgs:
            p.stdin.write(json.dumps(m) + "\n")
            p.stdin.flush()
            if "id" in m:
                d = json.loads(p.stdout.readline())
                replies[d["id"]] = d
        check(replies[1]["result"]["serverInfo"]["name"] == "telegram-readonly", "stdio initialize")
        check([t["name"] for t in replies[2]["result"]["tools"]] == TOOLS, "stdio tools/list")
    finally:
        p.kill()
        p.wait(10)


if __name__ == "__main__":
    test_http()
    test_secret_required()
    test_stdio()
    print("smoke test passed")

# Telegram read-only MCP connector for Claude

Let Claude **read** your own Telegram: list your chats, read messages, and search. It never sends, edits,
deletes, joins, or marks anything as read. Each person runs their own copy with their own Telegram account.

- Tools: `list_chats`, `read_messages(chat, limit, before_id)`, `search_messages(query, chat?, limit)`.
- Only chats you list in `TG_ALLOWED` are visible (empty = nothing).
- Listens on `127.0.0.1:8787` only; you reach it over HTTPS through a Cloudflare tunnel (no open firewall ports).
- Auth is a long random secret in the URL path: `https://HOST/<TG_MCP_SECRET>/mcp`. Treat that URL like a password.
- Account safety: at most 1 Telegram request per second, waits when Telegram asks it to (FloodWait),
  and caches your chat list for 5 minutes, so normal use stays far below Telegram's limits.

Stack: Python 3.10+, [MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk) 2.x (Streamable HTTP),
[Telethon](https://github.com/LonamiWebs/Telethon). Tested on Ubuntu 24.04.

## 1. Install
```bash
sudo git clone https://github.com/amnindersingh12/telegram-readonly-mcp /opt/tg-mcp
sudo chown -R "$USER": /opt/tg-mcp && cd /opt/tg-mcp
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
```

## 2. Configure
```bash
cp env.example .env && chmod 600 .env
python3 -c "import secrets;print(secrets.token_urlsafe(32))"   # paste into TG_MCP_SECRET
nano .env
```
- `TG_API_ID` / `TG_API_HASH`: create an app at https://my.telegram.org > API development tools.
- `TG_ALLOWED`: comma-separated chat ids (e.g. `-1001234567890`), `@usernames`, or `*` for every chat.

## 3. Log in to Telegram (once, in your own terminal)
```bash
.venv/bin/python login.py
```
It asks for your phone number, the code Telegram sends you, and your 2FA password (hidden). It writes
`tg.session` (mode 600). **That file is a full login to your account: never share or commit it.**
You can revoke it any time in Telegram > Settings > Devices.

## 4. Run it as a service (as your normal user, not root)
`/etc/systemd/system/tg-mcp.service` (replace `youruser`):
```ini
[Unit]
Description=Telegram read-only MCP connector
After=network-online.target
Wants=network-online.target

[Service]
User=youruser
Group=youruser
WorkingDirectory=/opt/tg-mcp
ExecStart=/opt/tg-mcp/.venv/bin/python /opt/tg-mcp/server.py
Restart=on-failure
RestartSec=5
UMask=0077
NoNewPrivileges=true
PrivateTmp=true
ProtectSystem=strict
ProtectHome=true
ReadWritePaths=/opt/tg-mcp

[Install]
WantedBy=multi-user.target
```
```bash
sudo systemctl daemon-reload && sudo systemctl enable --now tg-mcp
```

## 5. HTTPS with a Cloudflare tunnel
Install [cloudflared](https://developers.cloudflare.com/cloudflare-one/connections/connect-networks/downloads/), then
`/etc/systemd/system/tg-mcp-tunnel.service`:
```ini
[Unit]
Description=Cloudflare quick tunnel for tg-mcp
After=network-online.target tg-mcp.service
Wants=network-online.target

[Service]
User=youruser
ExecStart=/usr/local/bin/cloudflared tunnel --no-autoupdate --url http://127.0.0.1:8787
Restart=on-failure
RestartSec=5

[Install]
WantedBy=multi-user.target
```
```bash
sudo systemctl daemon-reload && sudo systemctl enable --now tg-mcp-tunnel
journalctl -u tg-mcp-tunnel | grep -o 'https://[a-z0-9-]*\.trycloudflare\.com' | tail -1   # your public host
```
A quick-tunnel hostname **changes every time the tunnel restarts** (reboots too); update the URL in Claude
when it does. For a permanent hostname, use a named tunnel on a domain in your Cloudflare account.
The server replies with plain JSON (no SSE) because quick tunnels don't support server-sent events.
A new hostname can take ~30 s to resolve in DNS.

## 6. Test, then add to Claude
```bash
SECRET=...   # from .env
curl -s -o /dev/null -w '%{http_code}\n' -H 'Content-Type: application/json' \
  -H 'Accept: application/json, text/event-stream' \
  -d '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-06-18","capabilities":{},"clientInfo":{"name":"t","version":"1"}}}' \
  http://127.0.0.1:8787/$SECRET/mcp        # expect 200; then the same against https://HOST/$SECRET/mcp
```
In Claude: **Settings > Connectors > Add custom connector** > `https://HOST/<SECRET>/mcp`.

## Operate
- Restart after editing `.env` or logging in again: `sudo systemctl restart tg-mcp`
- Logs: `journalctl -u tg-mcp -f` and `journalctl -u tg-mcp-tunnel -f` (request paths are not logged, so the secret stays out of logs)
- If your URL leaks: set a new `TG_MCP_SECRET`, restart, update the connector in Claude.
- Tests: `python3 -m unittest test_tgconf`

## Notes
- This logs in as **you** (a user session, like a new device), not as a bot: bots can't read your chats.
- Use it for your own account only, and follow Telegram's Terms of Service.

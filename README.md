# Telegram read-only MCP for Claude

[![CI](https://github.com/amnindersingh12/telegram-readonly-mcp/actions/workflows/ci.yml/badge.svg)](https://github.com/amnindersingh12/telegram-readonly-mcp/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue)](requirements.txt)
[![Docker image](https://img.shields.io/badge/ghcr.io-image-2496ED?logo=docker&logoColor=white)](https://github.com/amnindersingh12/telegram-readonly-mcp/pkgs/container/telegram-readonly-mcp)
[![MCP](https://img.shields.io/badge/MCP-server-8A2BE2)](https://modelcontextprotocol.io)

**Ask Claude about your Telegram.** List your chats, read what's new, search old messages. It can only read:
it never sends, edits, deletes, joins, or marks anything as read. You run your own copy with your own account.

<p align="center"><img src="docs/demo.svg" alt="Claude summarizing Telegram channels (illustration with sample data)" width="720"></p>

## What you can ask

- *"Summarize my unread exam-prep channels from this week."*
- *"Find job posts for freshers in Bangalore in my job channels from the last 3 days."*
- *"What did @someone say about the meeting time?"*
- *"Search all my chats for the Wi-Fi password my landlord sent."*
- *"Which of my channels post the most, and which ones could I mute?"*

## Features

- **Read-only by design.** Three tools, all marked `readOnlyHint`: `list_chats`, `read_messages`, `search_messages`.
- **Allowlist.** Only chats in `TG_ALLOWED` are visible (`*` for all). Empty means nothing.
- **Account-safe.** At most 1 Telegram request per second, honors Telegram's FloodWait, caches the chat list for 5 minutes.
- **Two ways to connect.** Streamable HTTP for Claude's custom connectors (claude.ai, mobile, desktop), or stdio for
  Claude Desktop and Claude Code on your own computer.
- **Small and auditable.** About 200 lines of Python on the official [MCP SDK](https://github.com/modelcontextprotocol/python-sdk)
  and [Telethon](https://github.com/LonamiWebs/Telethon). Runs as an unprivileged user; no open ports.

## Before you start

Get your own **API ID and API hash** at [my.telegram.org](https://my.telegram.org) > *API development tools*
(any app name works). The connector logs in as **you**, like a new device: bots can't read your chats.

## Option 1: one command on a Linux server (for claude.ai custom connectors)

On Ubuntu/Debian with systemd, as your normal user:

```bash
curl -fsSL https://raw.githubusercontent.com/amnindersingh12/telegram-readonly-mcp/main/install.sh | bash
```

It installs to `/opt/tg-mcp`, asks for your API ID, hash and allowed chats, runs the Telegram login (phone number,
code, 2FA password), creates the systemd service and a free Cloudflare quick tunnel, tests everything, and prints:

```
==> Connector URL (keep it private, it gives read access to your Telegram):
    https://<random-name>.trycloudflare.com/<secret>/mcp
```

Add it in Claude: **Settings > Connectors > Add custom connector**. Re-running the script is safe: it keeps your
`.env` and session.

## Option 2: Docker Compose (server + tunnel)

```bash
git clone https://github.com/amnindersingh12/telegram-readonly-mcp && cd telegram-readonly-mcp
cp env.example .env && chmod 600 .env
python3 -c "import secrets;print(secrets.token_urlsafe(32))"   # paste into TG_MCP_SECRET
nano .env                                                      # TG_API_ID, TG_API_HASH, TG_ALLOWED
docker compose run --rm -it tg-mcp python login.py              # one-time Telegram login
docker compose up -d
docker compose logs tunnel | grep -o 'https://[a-z0-9-]*\.trycloudflare\.com' | tail -1
```

Your connector URL is `https://<that host>/<TG_MCP_SECRET>/mcp`.

## Option 3: Claude Desktop or Claude Code on your computer (stdio, no tunnel)

Log in once (the session is stored in the `tg-mcp-data` Docker volume):

```bash
docker run -it --rm -v tg-mcp-data:/data -e TG_API_ID=12345 -e TG_API_HASH=your_hash \
  ghcr.io/amnindersingh12/telegram-readonly-mcp:latest python login.py
```

**Claude Code:**

```bash
claude mcp add telegram -e TG_API_ID=12345 -e TG_API_HASH=your_hash -e TG_ALLOWED='*' -- \
  docker run -i --rm -v tg-mcp-data:/data -e TG_MCP_TRANSPORT=stdio -e TG_API_ID -e TG_API_HASH -e TG_ALLOWED \
  ghcr.io/amnindersingh12/telegram-readonly-mcp:latest
```

**Claude Desktop** (`claude_desktop_config.json`):

```json
{
  "mcpServers": {
    "telegram": {
      "command": "docker",
      "args": ["run", "-i", "--rm", "-v", "tg-mcp-data:/data", "-e", "TG_MCP_TRANSPORT=stdio",
               "-e", "TG_API_ID", "-e", "TG_API_HASH", "-e", "TG_ALLOWED",
               "ghcr.io/amnindersingh12/telegram-readonly-mcp:latest"],
      "env": { "TG_API_ID": "12345", "TG_API_HASH": "your_hash", "TG_ALLOWED": "*" }
    }
  }
}
```

Without Docker: clone the repo, `pip install -r requirements.txt`, run `python login.py`, then use
`python server.py` as the command with `TG_MCP_TRANSPORT=stdio` in `env`.

## Configuration

| Variable | Meaning |
|---|---|
| `TG_API_ID`, `TG_API_HASH` | Your app credentials from my.telegram.org |
| `TG_ALLOWED` | Readable chats: comma-separated chat ids (`-1001234567890`), `@usernames`, or `*` |
| `TG_MCP_SECRET` | HTTP mode: random secret in the URL path (32+ chars) |
| `TG_MCP_TRANSPORT` | `http` (default) or `stdio` |
| `TG_MCP_HOST`, `TG_MCP_PORT` | HTTP listen address, loopback only (default `127.0.0.1:8787`) |
| `TG_DATA_DIR` | Where `tg.session` lives (default: next to the code; `/data` in Docker) |

## Tools

| Tool | Arguments | Returns |
|---|---|---|
| `list_chats` | `limit` (≤100) | id, name, type, @username, unread count |
| `read_messages` | `chat` (id, @username or exact name), `limit`, `before_id` | newest-first messages: date, sender, text, media type |
| `search_messages` | `query`, optional `chat`, `limit` | matching messages, across all allowed chats if `chat` is empty |

## Security

- `tg.session` is a full login to your Telegram account. It is created with mode 600 and is git-ignored.
  Never share it. Revoke it any time in Telegram > Settings > Devices.
- In HTTP mode the URL secret is the only credential: treat the connector URL like a password. Request paths are
  not logged. If the URL leaks, set a new `TG_MCP_SECRET` and restart.
- The server refuses to listen on anything but loopback; public access goes through the tunnel only.
- Use it for your own account and within Telegram's Terms of Service.

## Notes

- A quick-tunnel hostname changes whenever the tunnel restarts (including reboots). Get the new one with
  `journalctl -u tg-mcp-tunnel | grep -o 'https://[a-z0-9-]*\.trycloudflare\.com' | tail -1` and update Claude.
  For a permanent URL, use a [named tunnel](https://developers.cloudflare.com/cloudflare-one/connections/connect-networks/)
  on your own domain.
- HTTP mode answers with plain JSON (no SSE) because quick tunnels don't support server-sent events.
- Logs: `journalctl -u tg-mcp -f`. Restart after changing `.env`: `sudo systemctl restart tg-mcp`.

## Manual install (systemd)

<details>
<summary>Step by step, without the installer</summary>

```bash
sudo git clone https://github.com/amnindersingh12/telegram-readonly-mcp /opt/tg-mcp
sudo chown -R "$USER": /opt/tg-mcp && cd /opt/tg-mcp
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
cp env.example .env && chmod 600 .env && nano .env
.venv/bin/python login.py
```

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

`/etc/systemd/system/tg-mcp-tunnel.service` (needs [cloudflared](https://developers.cloudflare.com/cloudflare-one/connections/connect-networks/downloads/)):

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
sudo systemctl daemon-reload && sudo systemctl enable --now tg-mcp tg-mcp-tunnel
```
</details>

## Development

```bash
pip install -r requirements.txt
python -m unittest test_tgconf     # config + allowlist
python smoke_test.py               # starts the server in HTTP and stdio mode, no Telegram account needed
```

Releases: create a GitHub release `vX.Y.Z` (matching `version` in `server.json`). CI builds the multi-arch image
to GHCR and publishes the entry to the [MCP Registry](https://registry.modelcontextprotocol.io).

## License

[MIT](LICENSE)

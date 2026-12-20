#!/usr/bin/env bash
# One-command setup of telegram-readonly-mcp on a Debian/Ubuntu server with systemd.
#   curl -fsSL https://raw.githubusercontent.com/amnindersingh12/telegram-readonly-mcp/main/install.sh | bash
# Run it as your normal user (it uses sudo where needed). Safe to re-run: existing .env and session are kept.
# Optional env: INSTALL_DIR (/opt/tg-mcp), SERVICE_NAME (tg-mcp), TG_MCP_PORT (8787), REPO_URL,
#   TG_API_ID / TG_API_HASH / TG_ALLOWED (skip the prompts), SKIP_LOGIN=1, SKIP_TUNNEL=1.
set -euo pipefail

INSTALL_DIR=${INSTALL_DIR:-/opt/tg-mcp}
SERVICE_NAME=${SERVICE_NAME:-tg-mcp}
PORT=${TG_MCP_PORT:-8787}
REPO_URL=${REPO_URL:-https://github.com/amnindersingh12/telegram-readonly-mcp}
RUN_USER=$(id -un)

say() { printf '\033[1;34m==>\033[0m %s\n' "$*"; }
die() { printf '\033[1;31mError:\033[0m %s\n' "$*" >&2; exit 1; }
has_tty() { (exec </dev/tty) 2>/dev/null; }
ask() { # ask VAR "prompt" [secret]
  local __v
  has_tty || die "no terminal for prompts: preset TG_API_ID, TG_API_HASH, TG_ALLOWED (and SKIP_LOGIN=1)"
  if [ -n "${3:-}" ]; then read -r -s -p "$2" __v </dev/tty; echo >/dev/tty; else read -r -p "$2" __v </dev/tty; fi
  printf -v "$1" '%s' "$__v"
}

[ "$(id -u)" -ne 0 ] || die "run as your normal user, not root (the service must not run as root)"
command -v systemctl >/dev/null || die "systemd is required (or use Docker: see README)"
[[ "$PORT" =~ ^[0-9]+$ ]] || die "TG_MCP_PORT must be a number"
[[ "$SERVICE_NAME" =~ ^[a-zA-Z0-9_-]+$ ]] || die "SERVICE_NAME may only contain letters, digits, - and _"
for c in git python3 curl sudo; do command -v "$c" >/dev/null || die "missing $c (sudo apt install $c)"; done
python3 -c 'import sys; sys.exit(sys.version_info < (3, 10))' || die "Python 3.10+ required"
python3 -c 'import ensurepip' 2>/dev/null || die "python3-venv missing (sudo apt install python3-venv)"

say "Code -> $INSTALL_DIR"
if [ -d "$INSTALL_DIR/.git" ]; then
  git -C "$INSTALL_DIR" pull --ff-only -q
else
  [ ! -e "$INSTALL_DIR" ] || [ -z "$(ls -A "$INSTALL_DIR")" ] || die "$INSTALL_DIR exists and is not a git checkout; move it or set INSTALL_DIR"
  sudo mkdir -p "$INSTALL_DIR" && sudo chown "$RUN_USER": "$INSTALL_DIR"
  git clone -q "$REPO_URL" "$INSTALL_DIR"
fi
cd "$INSTALL_DIR"

say "Python environment"
[ -x .venv/bin/python ] || python3 -m venv .venv
.venv/bin/pip install -q --upgrade pip
.venv/bin/pip install -q -r requirements.txt

if [ ! -f .env ]; then
  say "Configuration (.env, mode 600)"
  api_id=${TG_API_ID:-}; api_hash=${TG_API_HASH:-}; allowed=${TG_ALLOWED-__ask__}
  echo "Get your API ID and hash at https://my.telegram.org > API development tools." >&2
  while ! [[ "$api_id" =~ ^[0-9]+$ ]]; do ask api_id "TG_API_ID (numbers): "; done
  while [ -z "$api_hash" ]; do ask api_hash "TG_API_HASH (hidden): " secret; done
  [ "$allowed" != "__ask__" ] || ask allowed "Chats Claude may read (* = all, or e.g. @channel,-1001234567890): "
  secret=$(python3 -c 'import secrets; print(secrets.token_urlsafe(32))')
  (umask 077; {
    echo "TG_API_ID=$api_id"; echo "TG_API_HASH=$api_hash"; echo "TG_ALLOWED=$allowed"
    echo "TG_MCP_SECRET=$secret"; echo "TG_MCP_HOST=127.0.0.1"; echo "TG_MCP_PORT=$PORT"
  } > .env)
else
  say "Keeping existing .env"
fi
chmod 600 .env

if [ -f tg.session ]; then
  say "Keeping existing Telegram session"
elif [ "${SKIP_LOGIN:-}" = 1 ]; then
  say "Skipping Telegram login (SKIP_LOGIN=1): run '.venv/bin/python login.py' later, then restart $SERVICE_NAME"
else
  say "Telegram login (phone number, code, 2FA password)"
  has_tty || die "no terminal for the Telegram login: run '.venv/bin/python login.py' yourself, then re-run this script"
  .venv/bin/python login.py </dev/tty
fi

say "systemd service $SERVICE_NAME (runs as $RUN_USER)"
sudo tee "/etc/systemd/system/$SERVICE_NAME.service" >/dev/null <<EOF
[Unit]
Description=Telegram read-only MCP connector
After=network-online.target
Wants=network-online.target

[Service]
User=$RUN_USER
Group=$(id -gn)
WorkingDirectory=$INSTALL_DIR
ExecStart=$INSTALL_DIR/.venv/bin/python $INSTALL_DIR/server.py
Restart=on-failure
RestartSec=5
UMask=0077
NoNewPrivileges=true
PrivateTmp=true
ProtectSystem=strict
ProtectHome=true
ReadWritePaths=$INSTALL_DIR

[Install]
WantedBy=multi-user.target
EOF
sudo systemctl daemon-reload
sudo systemctl enable --now "$SERVICE_NAME" >/dev/null 2>&1
sudo systemctl restart "$SERVICE_NAME"

secret=$(sed -n 's/^TG_MCP_SECRET=//p' .env)
init='{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-06-18","capabilities":{},"clientInfo":{"name":"install","version":"1"}}}'
probe() { curl -s -o /dev/null -w '%{http_code}' -H 'Content-Type: application/json' \
  -H 'Accept: application/json, text/event-stream' -d "$init" "$1/$secret/mcp" || true; }
code=000
for _ in $(seq 1 15); do code=$(probe "http://127.0.0.1:$PORT"); [ "$code" = 200 ] && break; sleep 1; done
[ "$code" = 200 ] || die "server not answering on 127.0.0.1:$PORT (journalctl -u $SERVICE_NAME)"
say "Server OK on 127.0.0.1:$PORT"

if [ "${SKIP_TUNNEL:-}" = 1 ]; then
  say "Done (no tunnel). Local URL: http://127.0.0.1:$PORT/<TG_MCP_SECRET>/mcp"
  exit 0
fi

if ! command -v cloudflared >/dev/null; then
  say "Installing cloudflared"
  case "$(uname -m)" in x86_64) arch=amd64 ;; aarch64|arm64) arch=arm64 ;; armv7l) arch=arm ;; *) die "unsupported CPU $(uname -m)" ;; esac
  tmp=$(mktemp)
  curl -fsSL -o "$tmp" "https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-linux-$arch"
  sudo install -m 755 "$tmp" /usr/local/bin/cloudflared && rm -f "$tmp"
fi
CLOUDFLARED=$(command -v cloudflared)

say "Cloudflare quick tunnel $SERVICE_NAME-tunnel"
sudo tee "/etc/systemd/system/$SERVICE_NAME-tunnel.service" >/dev/null <<EOF
[Unit]
Description=Cloudflare quick tunnel for $SERVICE_NAME
After=network-online.target $SERVICE_NAME.service
Wants=network-online.target

[Service]
User=$RUN_USER
ExecStart=$CLOUDFLARED tunnel --no-autoupdate --url http://127.0.0.1:$PORT
Restart=on-failure
RestartSec=5

[Install]
WantedBy=multi-user.target
EOF
sudo systemctl daemon-reload
since=$(date '+%Y-%m-%d %H:%M:%S')
sudo systemctl enable --now "$SERVICE_NAME-tunnel" >/dev/null 2>&1
sudo systemctl restart "$SERVICE_NAME-tunnel"

host=""
for _ in $(seq 1 30); do
  host=$(sudo journalctl -u "$SERVICE_NAME-tunnel" --since "$since" --no-pager -o cat | grep -o 'https://[a-z0-9-]*\.trycloudflare\.com' | tail -1 || true)
  [ -n "$host" ] && break; sleep 2
done
[ -n "$host" ] || die "tunnel did not report a URL (journalctl -u $SERVICE_NAME-tunnel)"

say "Waiting for the new hostname to go live"
code=000
for _ in $(seq 1 30); do code=$(probe "$host"); [ "$code" = 200 ] && break; sleep 4; done
[ "$code" = 200 ] || echo "Note: $host is not answering yet (DNS can take a minute); the URL below should work shortly." >&2

echo
say "Connector URL (keep it private, it gives read access to your Telegram):"
echo "    $host/$secret/mcp"
echo
echo "Add it in Claude: Settings > Connectors > Add custom connector."
echo "The hostname changes when the tunnel restarts; get the new one with:"
echo "    sudo journalctl -u $SERVICE_NAME-tunnel | grep -o 'https://[a-z0-9-]*\\.trycloudflare\\.com' | tail -1"

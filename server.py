"""Read-only Telegram MCP connector.

Default: Streamable HTTP on 127.0.0.1:8787 at /<TG_MCP_SECRET>/mcp (for Claude custom connectors via a tunnel).
TG_MCP_TRANSPORT=stdio: speak MCP over stdin/stdout instead (Claude Desktop / Claude Code / Docker -i).

Only reads: lists chats, reads and searches messages in chats allowed by TG_ALLOWED. Never sends,
edits, deletes, joins or marks anything as read.
"""
import asyncio
import logging
import os
import sys
import time

from mcp.server.mcpserver import MCPServer
from mcp.server.transport_security import TransportSecuritySettings
from mcp.types import ToolAnnotations
from telethon import TelegramClient, utils

import tgconf

tgconf.load_env()
os.umask(0o077)  # session journal files stay private


class _RedactSecret(logging.Filter):
    """Keep access logs (useful for debugging connections) but never write the secret path."""
    def filter(self, record):
        secret = os.environ.get("TG_MCP_SECRET", "")
        if secret and isinstance(record.args, tuple):
            record.args = tuple(a.replace(secret, "<secret>") if isinstance(a, str) else a for a in record.args)
        return True


logging.getLogger("uvicorn.access").addFilter(_RedactSecret())

SECRET = os.environ.get("TG_MCP_SECRET", "")
HOST = os.environ.get("TG_MCP_HOST", "127.0.0.1")
PORT = int(os.environ.get("TG_MCP_PORT", "8787"))
ALLOWED = tgconf.parse_allowed(os.environ.get("TG_ALLOWED", ""))
MAX_LIMIT = 100
MAX_TEXT = 4000
RO = ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=True)

mcp = MCPServer("telegram-readonly", instructions=(
    "Read-only access to the owner's Telegram: list_chats first, then read_messages or search_messages. "
    "Only chats on the owner's allowlist are visible."))

_client = None
_lock = asyncio.Lock()
_dialogs = (0.0, [])  # (fetched_at, dialogs) cache
_pace_lock = asyncio.Lock()
_last_call = 0.0
MIN_GAP = 1.0  # seconds between Telegram API calls: stay far below Telegram's flood limits


async def pace():
    """Space out Telegram requests (account-safety: no bursts, whatever the client asks for)."""
    global _last_call
    async with _pace_lock:
        wait = _last_call + MIN_GAP - time.monotonic()
        if wait > 0:
            await asyncio.sleep(wait)
        _last_call = time.monotonic()


async def client():
    """Connect lazily, so the server starts (and answers initialize) before login is done."""
    global _client
    async with _lock:
        if _client is not None and _client.is_connected():
            return _client
        creds = tgconf.api_credentials()
        if not creds:
            raise RuntimeError("Not configured: fill TG_API_ID and TG_API_HASH in .env, then restart")
        if not os.path.exists(tgconf.session_file()):  # don't let Telethon create an empty session
            raise RuntimeError("Not logged in: run login.py once, then restart")
        # flood_sleep_threshold: if Telegram says "wait N s" (N <= 120), wait instead of retrying or failing
        c = TelegramClient(tgconf.session_path(), creds[0], creds[1], receive_updates=False, flood_sleep_threshold=120)
        await c.connect()
        if not await c.is_user_authorized():
            await c.disconnect()
            raise RuntimeError("Session not authorized: run login.py again")
        _client = c
        return c


async def allowed_dialogs():
    global _dialogs
    if not ALLOWED:
        raise RuntimeError("TG_ALLOWED is empty: add chat ids or @usernames (or *) to .env, then restart")
    fetched, cached = _dialogs
    if time.monotonic() - fetched < 300:
        return cached
    c = await client()
    await pace()
    out = [d for d in await c.get_dialogs(limit=None)
           if tgconf.is_allowed(ALLOWED, d.id, getattr(d.entity, "username", None))]
    _dialogs = (time.monotonic(), out)
    return out


async def resolve(chat):
    """Find an allowed dialog by id, @username or exact (case-insensitive) name."""
    chat = (chat or "").strip()
    dialogs = await allowed_dialogs()
    for d in dialogs:
        uname = getattr(d.entity, "username", None)
        if (chat.lstrip("-").isdigit() and d.id == int(chat)) or \
           (uname and chat.lstrip("@").lower() == uname.lower()) or d.name.lower() == chat.lower():
            return d
    raise ValueError(f"Chat not found or not allowed: {chat!r}. Use list_chats to see allowed chats.")


def kind(d):
    return "channel" if d.is_channel and not d.is_group else "group" if d.is_group else "user"


async def fmt(m, chat_name=None):
    sender = await m.get_sender()
    name = utils.get_display_name(sender) if sender else ""
    out = {"id": m.id, "date": m.date.isoformat() if m.date else None, "from": name,
           "text": (m.message or "")[:MAX_TEXT]}
    if chat_name:
        out["chat"] = chat_name
    if m.reply_to_msg_id:
        out["reply_to"] = m.reply_to_msg_id
    if m.media:
        out["media"] = type(m.media).__name__.replace("MessageMedia", "").lower()
    return out


def clamp(n):
    return max(1, min(int(n), MAX_LIMIT))


@mcp.tool(annotations=RO)
async def list_chats(limit: int = 50) -> list[dict]:
    """List allowed Telegram chats (most recent first) with id, name, type, @username and unread count."""
    return [{"id": d.id, "name": d.name, "type": kind(d), "username": getattr(d.entity, "username", None),
             "unread": d.unread_count} for d in (await allowed_dialogs())[:clamp(limit)]]


@mcp.tool(annotations=RO)
async def read_messages(chat: str, limit: int = 30, before_id: int = 0) -> list[dict]:
    """Read recent messages (newest first) from an allowed chat, given its id, @username or exact name.
    Use before_id (a message id) to page further back. Does not mark anything as read."""
    d = await resolve(chat)
    c = await client()
    await pace()
    return [await fmt(m) async for m in c.iter_messages(d.entity, limit=clamp(limit), offset_id=max(0, int(before_id)))]


@mcp.tool(annotations=RO)
async def search_messages(query: str, chat: str = "", limit: int = 30) -> list[dict]:
    """Search message text in one allowed chat, or across all allowed chats when chat is empty."""
    query = (query or "").strip()[:200]
    if not query:
        raise ValueError("query is empty")
    c, n = await client(), clamp(limit)
    if chat:
        d = await resolve(chat)
        await pace()
        return [await fmt(m) async for m in c.iter_messages(d.entity, search=query, limit=n)]
    names = {d.id: d.name for d in await allowed_dialogs()}
    await pace()
    out = []
    async for m in c.iter_messages(None, search=query, limit=n * 5):  # global search, then keep allowed chats
        if m.chat_id in names:
            out.append(await fmt(m, names[m.chat_id]))
            if len(out) >= n:
                break
    return out


def main():
    transport = os.environ.get("TG_MCP_TRANSPORT", "http").strip().lower()
    if transport == "stdio":
        mcp.run("stdio")
        return
    if transport != "http":
        sys.exit("TG_MCP_TRANSPORT must be http or stdio")
    if len(SECRET) < 32:
        sys.exit("TG_MCP_SECRET missing or too short (need 32+ chars); see README")
    if HOST not in ("127.0.0.1", "localhost", "::1"):
        sys.exit("Refusing to listen on a non-loopback address; expose it with cloudflared instead")
    mcp.run("streamable-http", host=HOST, port=PORT, streamable_http_path=f"/{SECRET}/mcp",
            json_response=True, stateless_http=True,  # plain JSON: works through Cloudflare quick tunnels (no SSE)
            # The public Host header is the tunnel's random name, so Host checks can't be pinned; the secret path is the auth.
            transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False))


if __name__ == "__main__":
    main()

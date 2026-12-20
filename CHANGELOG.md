# Changelog

## 0.1.0 - 2026-12-20

First release.

- Read-only tools: `list_chats`, `read_messages`, `search_messages`, limited to chats in `TG_ALLOWED`.
- Streamable HTTP mode (secret URL path, loopback only) for Claude custom connectors via a Cloudflare tunnel.
- stdio mode (`TG_MCP_TRANSPORT=stdio`) for Claude Desktop and Claude Code.
- Account safety: 1 request/second pacing, FloodWait handling, 5-minute chat-list cache.
- One-command installer (`install.sh`), Docker image on GHCR (amd64/arm64), Docker Compose with a tunnel sidecar.
- CI: unit tests, end-to-end smoke test on Python 3.11-3.13, shellcheck, container test.

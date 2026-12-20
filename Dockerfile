FROM python:3.12-slim

LABEL org.opencontainers.image.source="https://github.com/amnindersingh12/telegram-readonly-mcp" \
      org.opencontainers.image.description="Read-only Telegram MCP server for Claude" \
      org.opencontainers.image.licenses="MIT" \
      io.modelcontextprotocol.server.name="io.github.amnindersingh12/telegram-readonly-mcp"

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY server.py login.py tgconf.py ./

# Unprivileged user; the Telegram session lives in the /data volume.
RUN useradd --uid 10001 --create-home app && mkdir /data && chown app:app /data && chmod 700 /data
USER app
ENV TG_DATA_DIR=/data PYTHONUNBUFFERED=1
VOLUME ["/data"]

CMD ["python", "server.py"]

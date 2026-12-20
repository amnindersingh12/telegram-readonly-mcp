"""One-time interactive Telegram login. Run it yourself in a terminal: it asks for your phone number,
the login code Telegram sends you, and your 2FA password (typed hidden). Creates tg.session (mode 600)."""
import getpass
import os
import sys

from telethon.sync import TelegramClient

import tgconf

tgconf.load_env()
os.umask(0o077)
creds = tgconf.api_credentials()
if not creds:
    sys.exit("Fill TG_API_ID and TG_API_HASH in .env first (from https://my.telegram.org > API development tools)")

with TelegramClient(tgconf.session_path(), creds[0], creds[1], receive_updates=False) as c:
    c.start(phone=lambda: input("Phone number (international format, e.g. +91...): "),
            password=lambda: getpass.getpass("2FA password (hidden; Enter if none): "))
    me = c.get_me()
    print(f"Logged in as {me.first_name or ''} (id {me.id}).")
os.chmod(tgconf.session_file(), 0o600)
print(f"Session saved: {tgconf.session_file()} (mode 600). Restart the server to use it.")

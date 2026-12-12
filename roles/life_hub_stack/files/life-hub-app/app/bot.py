"""Telegram thin client: /today, /week and a morning digest. Talks only to the backend API."""
import logging
import os
import time
from datetime import datetime
from zoneinfo import ZoneInfo

import requests

TOKEN = os.environ["TELEGRAM_BOT_TOKEN"]
OWNER = int(os.environ["TELEGRAM_OWNER_ID"])
API = os.getenv("API_URL", "http://lifehub-app:8000")
TZ = ZoneInfo(os.getenv("TIMEZONE", "America/New_York"))
DIGEST = os.getenv("DIGEST_TIME", "07:00")


def tg(method, **params):
    # Never log the exception text: it would contain the bot token in the URL.
    try:
        r = requests.post(f"https://api.telegram.org/bot{TOKEN}/{method}", json=params, timeout=70)
        return r.json().get("result")
    except Exception as exc:
        logging.error("telegram %s failed: %s", method, type(exc).__name__)
        time.sleep(5)


def fmt(events, week):
    if not events:
        return "Nothing scheduled."
    out, day = [], None
    for e in events:
        s, en = datetime.fromisoformat(e["start"]), datetime.fromisoformat(e["end"])
        if week and s.date() != day:
            day = s.date()
            out.append(f"\n{s:%a %b %d}")
        when = "All day" if e["all_day"] else f"{s:%-I:%M}-{en:%-I:%M %p}"
        out.append(f"{when}  {e['title']}" + (f" ({e['location']})" if e["location"] else ""))
    return "\n".join(out).strip()


def agenda(path, week=False):
    try:
        return fmt(requests.get(f"{API}/api/{path}", timeout=10).json(), week)
    except Exception:
        return "Couldn't reach the Life Hub backend."


def handle(msg):
    uid, text = msg["from"]["id"], (msg.get("text") or "").split("@")[0].strip()
    if uid != OWNER:
        if text == "/start":  # lets you find your own ID once; harmless to anyone else
            tg("sendMessage", chat_id=msg["chat"]["id"], text=f"Your Telegram ID: {uid}")
        return
    reply = {"/start": "Life Hub ready. /today and /week.",
             "/today": "Today\n" + agenda("today"),
             "/week": "This week" + agenda("week", True)}.get(text)
    if reply:
        tg("sendMessage", chat_id=OWNER, text=reply)


def main():
    offset, sent = 0, None
    now = datetime.now(TZ)
    if f"{now:%H:%M}" >= DIGEST:
        sent = now.date()  # don't re-send today's digest after a restart
    while True:
        now = datetime.now(TZ)
        if sent != now.date() and f"{now:%H:%M}" >= DIGEST:
            sent = now.date()
            tg("sendMessage", chat_id=OWNER, text=f"Good morning. Today:\n{agenda('today')}")
        for u in tg("getUpdates", offset=offset, timeout=50) or []:
            offset = u["update_id"] + 1
            if "message" in u:
                handle(u["message"])


if __name__ == "__main__":
    main()

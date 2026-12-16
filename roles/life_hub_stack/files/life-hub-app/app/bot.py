"""Telegram thin client: /today, /week, weekly check-in, morning digest. Talks only to the backend API."""
import html
import logging
import os
import threading
import time
from datetime import datetime
from zoneinfo import ZoneInfo

import requests

TOKEN = os.environ["TELEGRAM_BOT_TOKEN"]
OWNER = int(os.environ["TELEGRAM_OWNER_ID"])
BROTHER = int(os.getenv("TELEGRAM_BROTHER_ID") or 0)  # receipts only
SENDERS = {OWNER, BROTHER} - {0}
API = os.getenv("API_URL", "http://lifehub-app:8000")
TZ = ZoneInfo(os.getenv("TIMEZONE", "America/New_York"))
DIGEST = os.getenv("DIGEST_TIME", "07:00")
CHECKIN = os.getenv("CHECKIN_TIME", "20:00")  # Sundays
QUESTIONS = [
    ("done", "What got done from your schedule this week?"),
    ("quran", "How was Quran? Were you consistent?"),
    ("passed", "Did you pass everything (classes, assignments, quizzes)?"),
    ("rating", "Rate the week, 1 (rough) to 5 (great)."),
]
MENU = {"keyboard": [[{"text": "/today"}, {"text": "/week"}, {"text": "/checkin"}]], "resize_keyboard": True}
RATING = {"inline_keyboard": [[{"text": str(i), "callback_data": str(i)} for i in range(1, 6)]]}
state = {"step": None, "answers": {}}
esc = html.escape


def tg(method, **params):
    if method == "sendMessage":
        params.setdefault("parse_mode", "HTML")
    # Never log the exception text: it would contain the bot token in the URL.
    try:
        r = requests.post(f"https://api.telegram.org/bot{TOKEN}/{method}", json=params, timeout=70)
        return r.json().get("result")
    except Exception as exc:
        logging.error("telegram %s failed: %s", method, type(exc).__name__)
        time.sleep(5)


def fmt(events, week=False):
    if not events:
        return "✨ Nothing scheduled."
    now, out, day = datetime.now(TZ), [], None
    for e in events:
        s, en = datetime.fromisoformat(e["start"]), datetime.fromisoformat(e["end"])
        if week and s.date() != day:
            day = s.date()
            out.append(f"\n<b>{s:%A, %b %-d}</b>")
        if e["all_day"]:
            line = f"🗓 {esc(e['title'])}"
        else:
            mark = "▶️" if s <= now < en else "▫️"
            line = f"{mark} <code>{s:%-I:%M}–{en:%-I:%M %p}</code>  {esc(e['title'])}"
        out.append(line + (f"  📍 {esc(e['location'])}" if e["location"] else ""))
    return "\n".join(out).strip()


def agenda(path, week=False):
    try:
        return fmt(requests.get(f"{API}/api/{path}", timeout=10).json(), week)
    except Exception:
        return "⚠️ Couldn't reach the Life Hub backend."


def ask():
    n, (key, q) = state["step"], QUESTIONS[state["step"]]
    tg("sendMessage", chat_id=OWNER, text=f"📝 <b>Weekly check-in</b> · {n + 1}/{len(QUESTIONS)}\n{q}",
       **({"reply_markup": RATING} if key == "rating" else {}))


def start_checkin():
    state.update(step=0, answers={})
    ask()


def answer(text):
    key = QUESTIONS[state["step"]][0]
    if key == "rating":
        if text not in {"1", "2", "3", "4", "5"}:
            return tg("sendMessage", chat_id=OWNER, text="Tap or send a number from 1 to 5.")
        text = int(text)
    state["answers"][key] = text
    if key != "rating":
        state["step"] += 1
        return ask()
    try:
        ok = requests.post(f"{API}/api/checkins", json=state["answers"], timeout=10).ok
    except Exception:
        ok = False
    if ok:
        state["step"] = None
    tg("sendMessage", chat_id=OWNER,
       text="✅ <b>Saved.</b> Nice work this week 💪" if ok else "⚠️ Couldn't save it. Tap a rating again in a minute.")


def file_of(msg):
    if msg.get("photo"):
        return msg["photo"][-1]["file_id"], "receipt.jpg"
    d = msg.get("document") or {}
    if d.get("mime_type", "").startswith("image/") or d.get("mime_type") == "application/pdf":
        return d["file_id"], d.get("file_name") or "receipt"
    return None, None


def details(s):
    """Full picture for the owner: what the receipt was and how each item was tagged."""
    if s["status"] == "failed":
        return f"❌ Couldn't read <b>{esc(s['filename'])}</b>: {esc(s['error'] or 'unknown error')}"
    if s["status"] != "ready":
        return f"⏳ Still reading <b>{esc(s['filename'])}</b>. It will show up in Receipts."
    groups = {"business": "✅ Business", "unsure": "❓ Needs your review", "personal": "🚫 Personal"}
    head = f"🧾 <b>{esc(s['merchant'] or 'Unknown store')}</b> · {esc(s['date'] or 'no date')}"
    if s["total"] is not None:
        head += f" · ${s['total']:.2f}" + (f" (tax ${s['tax']:.2f})" if s["tax"] else "")
    lines = [head]
    for tag, label in groups.items():
        rows = [i for i in s["items"] if i["tag"] == tag]
        if rows:
            lines.append(f"{label}: " + ", ".join(f"{esc(i['description'])} ${i['price']:.2f}" for i in rows))
    return "\n".join(lines)


def receipt(msg):
    """Photo or PDF in: upload, wait for it to be read, tell the sender (brother: one short word, owner: all details)."""
    uid, chat = msg["from"]["id"], msg["chat"]["id"]
    brother = uid != OWNER
    say = lambda text: tg("sendMessage", chat_id=chat, text=text)
    file_id, name = file_of(msg)
    if not file_id:
        return say("Send a photo or a PDF of the receipt.")
    try:
        info = tg("getFile", file_id=file_id)
        blob = requests.get(f"https://api.telegram.org/file/bot{TOKEN}/{info['file_path']}", timeout=60)
        blob.raise_for_status()
        up = requests.post(f"{API}/api/ledger/upload", params={"source": "telegram-brother" if brother else "telegram"},
                           files={"files": (name, blob.content)}, timeout=60).json()[0]
    except Exception as exc:
        logging.error("receipt upload failed: %s", type(exc).__name__)
        return say("❌ Failed, retake it" if brother else "⚠️ Couldn't upload that receipt. Try again.")
    s = {"status": "processing", "filename": name}
    for _ in range(30):
        try:
            s = requests.get(f"{API}/api/ledger/receipts/{up['id']}/status", timeout=10).json()
        except Exception:
            pass
        if s["status"] != "processing" or up["result"] == "duplicate":
            break
        time.sleep(3)
    if brother:
        say("ℹ️ Already uploaded" if up["result"] == "duplicate" else "❌ Failed, retake it" if s["status"] == "failed" else "✅ Uploaded")
    note = "ℹ️ Already uploaded\n" if up["result"] == "duplicate" else ""
    tg("sendMessage", chat_id=OWNER, text=("📥 Brother sent a receipt\n" if brother else "") + note + details(s))


def handle(msg):
    uid, text = msg["from"]["id"], (msg.get("text") or "").split("@")[0].strip()
    if uid in SENDERS and (msg.get("photo") or msg.get("document")):
        return threading.Thread(target=receipt, args=(msg,), daemon=True).start()
    if uid != OWNER:
        if uid == BROTHER and text != "/start":
            return tg("sendMessage", chat_id=msg["chat"]["id"], text="Send a photo or a PDF of the receipt.")
        if text == "/start":  # lets you find your own ID once; harmless to anyone else
            tg("sendMessage", chat_id=msg["chat"]["id"], text=f"Your Telegram ID: <code>{uid}</code>")
        return
    if text == "/cancel":
        state["step"] = None
        return tg("sendMessage", chat_id=OWNER, text="Check-in cancelled.")
    if text == "/checkin":
        return start_checkin()
    if state["step"] is not None and text and not text.startswith("/"):
        return answer(msg["text"].strip())
    today = datetime.now(TZ)
    reply = {"/start": "👋 <b>Life Hub</b> is ready.", 
             "/today": f"📅 <b>Today · {today:%a %b %-d}</b>\n\n{agenda('today')}",
             "/week": f"🗓 <b>This week</b>\n{agenda('week', True)}"}.get(text)
    if reply:
        tg("sendMessage", chat_id=OWNER, text=reply, reply_markup=MENU)


def main():
    offset, sent, asked = 0, None, None
    now = datetime.now(TZ)
    if f"{now:%H:%M}" >= DIGEST:
        sent = now.date()  # don't re-send today's digest after a restart
    if f"{now:%H:%M}" >= CHECKIN:
        asked = now.date()
    while True:
        now = datetime.now(TZ)
        if sent != now.date() and f"{now:%H:%M}" >= DIGEST:
            sent = now.date()
            tg("sendMessage", chat_id=OWNER, text=f"☀️ <b>Good morning!</b>\n📅 {now:%A, %b %-d}\n\n{agenda('today')}")
        if now.weekday() == 6 and asked != now.date() and f"{now:%H:%M}" >= CHECKIN:
            asked = now.date()
            start_checkin()
        for u in tg("getUpdates", offset=offset, timeout=50) or []:
            offset = u["update_id"] + 1
            if "message" in u:
                handle(u["message"])
            elif "callback_query" in u:
                q = u["callback_query"]
                tg("answerCallbackQuery", callback_query_id=q["id"])
                if q["from"]["id"] == OWNER and state["step"] is not None and QUESTIONS[state["step"]][0] == "rating":
                    answer(q.get("data", ""))


if __name__ == "__main__":
    main()

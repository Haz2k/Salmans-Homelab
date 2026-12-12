"""Read-only Google Calendar sync using a service account."""
import logging
import os
import threading
from datetime import datetime, timedelta, timezone
from urllib.parse import quote
from zoneinfo import ZoneInfo

from google.auth.transport.requests import AuthorizedSession
from google.oauth2 import service_account

from .database import Event, SessionLocal

TZ = ZoneInfo(os.getenv("TIMEZONE", "America/New_York"))
CALENDARS = [c.strip() for c in os.getenv("CALENDAR_IDS", "").split(",") if c.strip()]
KEY_FILE = os.getenv("GOOGLE_KEY_FILE", "/secrets/google-sa.json")
SCOPES = ["https://www.googleapis.com/auth/calendar.readonly"]

status = {"last_success": None, "error": None}
_lock = threading.Lock()


def _when(value):
    if "date" in value:  # all-day: local midnight
        return datetime.fromisoformat(value["date"]).replace(tzinfo=TZ)
    return datetime.fromisoformat(value["dateTime"].replace("Z", "+00:00"))


def _fetch(session, calendar_id):
    now = datetime.now(timezone.utc)
    params = {
        "singleEvents": "true",  # expands recurring classes
        "timeMin": (now - timedelta(days=7)).isoformat(),
        "timeMax": (now + timedelta(days=60)).isoformat(),
        "maxResults": 2500,
    }
    url = f"https://www.googleapis.com/calendar/v3/calendars/{quote(calendar_id, safe='')}/events"
    while True:
        r = session.get(url, params=params, timeout=30)
        if r.status_code != 200:
            raise RuntimeError(f"Google returned HTTP {r.status_code}")
        data = r.json()
        yield from data.get("items", [])
        if "nextPageToken" not in data:
            return
        params["pageToken"] = data["nextPageToken"]


def sync():
    with _lock:
        try:
            if not CALENDARS:
                raise RuntimeError("CALENDAR_IDS is empty")
            creds = service_account.Credentials.from_service_account_file(KEY_FILE, scopes=SCOPES)
            session = AuthorizedSession(creds)
            rows = [
                Event(calendar_id=cal, event_id=e["id"], title=e.get("summary", "(busy)"),
                      location=e.get("location"), starts_at=_when(e["start"]),
                      ends_at=_when(e["end"]), all_day="date" in e["start"])
                for cal in CALENDARS for e in _fetch(session, cal)
                if e.get("status") != "cancelled"
            ]
            # Replace the cache in one transaction, so deletions carry over.
            with SessionLocal.begin() as db:
                db.query(Event).delete()
                db.add_all(rows)
            status.update(last_success=datetime.now(TZ).isoformat(), error=None)
        except Exception as exc:
            logging.error("calendar sync failed: %s", type(exc).__name__)
            status["error"] = str(exc) if isinstance(exc, RuntimeError) else type(exc).__name__
        return status

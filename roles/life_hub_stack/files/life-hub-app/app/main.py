import threading
import time
from contextlib import asynccontextmanager
from datetime import datetime, timedelta

from fastapi import FastAPI

from . import gcal
from .database import Base, Event, SessionLocal, engine


def _loop():
    while True:
        gcal.sync()
        time.sleep(900)


@asynccontextmanager
async def lifespan(app):
    Base.metadata.create_all(engine)
    threading.Thread(target=_loop, daemon=True).start()
    yield


app = FastAPI(title="Life Hub", lifespan=lifespan)


def _agenda(days):
    start = datetime.now(gcal.TZ).replace(hour=0, minute=0, second=0, microsecond=0)
    end = start + timedelta(days=days)
    with SessionLocal() as db:
        events = (db.query(Event).filter(Event.starts_at < end, Event.ends_at > start)
                  .order_by(Event.starts_at).all())
        return [{"title": e.title, "location": e.location, "all_day": e.all_day,
                 "start": e.starts_at.astimezone(gcal.TZ).isoformat(),
                 "end": e.ends_at.astimezone(gcal.TZ).isoformat()} for e in events]


@app.get("/health")
def health():
    return {"ok": True, "calendar": gcal.status}


@app.get("/")
@app.get("/api/today")
def today():
    return _agenda(1)


@app.get("/api/week")
def week():
    return _agenda(7)


@app.post("/api/sync")
def sync_now():
    return gcal.sync()

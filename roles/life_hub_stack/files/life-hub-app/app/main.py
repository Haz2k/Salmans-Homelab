import threading
import time
from contextlib import asynccontextmanager
from datetime import datetime, timedelta

import os

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from fastapi.staticfiles import StaticFiles

from . import gcal, hifth, home, ledger
from .database import Base, Checkin, Event, SessionLocal, engine


def _loop():
    while True:
        gcal.sync()
        time.sleep(900)


@asynccontextmanager
async def lifespan(app):
    Base.metadata.create_all(engine)
    ledger.seed()
    threading.Thread(target=_loop, daemon=True).start()
    yield


app = FastAPI(title="Life Hub", lifespan=lifespan)
app.include_router(home.router)
app.include_router(hifth.router)
app.include_router(ledger.router)
app.mount("/static", StaticFiles(directory=os.path.join(os.path.dirname(__file__), "static")), name="static")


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


@app.get("/api/today")
def today():
    return _agenda(1)


@app.get("/api/week")
def week():
    return _agenda(7)


@app.post("/api/sync")
def sync_now():
    return gcal.sync()


class CheckinIn(BaseModel):
    done: str
    quran: str
    passed: str
    rating: int = Field(ge=1, le=5)


@app.post("/api/checkins")
def add_checkin(c: CheckinIn):
    today = datetime.now(gcal.TZ).date()
    with SessionLocal.begin() as db:
        db.add(Checkin(week_of=today - timedelta(days=today.weekday()), **c.model_dump()))
    return {"saved": True}


@app.get("/api/checkins")
def list_checkins():
    with SessionLocal() as db:
        rows = db.query(Checkin).order_by(Checkin.id.desc()).limit(26).all()
        return [{"week_of": r.week_of.isoformat(), "done": r.done, "quran": r.quran,
                 "passed": r.passed, "rating": r.rating} for r in rows]


@app.get("/receipts", include_in_schema=False)
def receipts_page():
    return FileResponse(os.path.join(os.path.dirname(__file__), "static", "ledger.html"))


@app.get("/hifth", include_in_schema=False)
def hifth_page():
    return FileResponse(os.path.join(os.path.dirname(__file__), "static", "hifth.html"))


@app.middleware("http")
async def revalidate(request: Request, call_next):
    response = await call_next(request)
    response.headers["Cache-Control"] = "no-cache"  # browsers must check for a newer file
    return response


@app.get("/", include_in_schema=False)
def index(request: Request):
    if request.headers.get("host", "").startswith("hifth."):
        return hifth_page()
    return FileResponse(os.path.join(os.path.dirname(__file__), "index.html"))

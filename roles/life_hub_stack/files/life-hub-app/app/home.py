from datetime import datetime

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from .database import Reminder, SessionLocal

router = APIRouter(prefix="/api")


class ReminderIn(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    due_at: datetime | None = None
    done: bool = False


def _out(r):
    return {"id": r.id, "title": r.title, "done": r.done,
            "due_at": r.due_at.isoformat() if r.due_at else None}


@router.get("/reminders")
def list_reminders():
    with SessionLocal() as db:
        rows = db.query(Reminder).filter(Reminder.done.is_(False)).all()
        return [_out(r) for r in sorted(rows, key=lambda r: (r.due_at is None, r.due_at or datetime.min, r.id))]


@router.post("/reminders")
def add_reminder(body: ReminderIn):
    with SessionLocal.begin() as db:
        db.add(Reminder(**body.model_dump()))
    return {"saved": True}


@router.put("/reminders/{rid}")
def edit_reminder(rid: int, body: ReminderIn):
    with SessionLocal.begin() as db:
        r = db.get(Reminder, rid)
        if not r:
            raise HTTPException(404)
        for k, v in body.model_dump().items():
            setattr(r, k, v)
    return {"saved": True}

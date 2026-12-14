import uuid
from datetime import date
from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from .database import HifthEntry, SessionLocal

router = APIRouter(prefix="/api/hifth")
Status = Literal["", "passed", "weak", "failed"]
FIELDS = ("newStatus", "newNext", "wajhStatus", "wajhNext", "reviewStatus", "reviewNext", "comments")


class EntryIn(BaseModel):
    date: date
    newStatus: Status = ""
    newNext: str = ""
    wajhStatus: Status = ""
    wajhNext: str = ""
    reviewStatus: Status = ""
    reviewNext: str = ""
    comments: str = ""


def _out(r):
    return {"id": r.id, "date": r.date.isoformat(), **{f: getattr(r, f) for f in FIELDS}}


def _put(db, rid, data):
    row = db.get(HifthEntry, rid) or HifthEntry(id=rid)
    for k, v in data.items():
        setattr(row, k, v)
    row.deleted = False
    db.add(row)


@router.get("")
def entries(month: str):
    with SessionLocal() as db:
        rows = db.query(HifthEntry).filter(HifthEntry.deleted.is_(False)).order_by(HifthEntry.date.desc()).all()
        return [_out(r) for r in rows if r.date.isoformat().startswith(month)]


@router.put("/{rid}")
def save(rid: str, body: EntryIn):
    with SessionLocal.begin() as db:
        _put(db, rid, body.model_dump())
    return {"saved": True}


@router.delete("/{rid}")
def remove(rid: str):
    with SessionLocal.begin() as db:
        row = db.get(HifthEntry, rid)
        if not row:
            raise HTTPException(404)
        row.deleted = True
    return {"deleted": True}


@router.post("/import")
def import_old(data: dict[str, list[dict]]):
    """Load the old tracker's {"YYYY-MM": [entry]} file, then read it back and compare."""
    wanted = {}
    try:
        for month, items in data.items():
            for e in items:
                entry = EntryIn(date=e.get("date") or f"{month}-01", **{f: e.get(f) or "" for f in FIELDS})
                wanted[str(e.get("id") or uuid.uuid4())] = entry.model_dump()
    except ValueError as err:
        raise HTTPException(422, f"Nothing imported. One entry could not be read: {err}")
    with SessionLocal.begin() as db:
        for rid, entry in wanted.items():
            _put(db, rid, entry)
    with SessionLocal() as db:
        bad = [rid for rid, entry in wanted.items()
               if any(getattr(db.get(HifthEntry, rid), k) != v for k, v in entry.items())]
    months = {}
    for entry in wanted.values():
        key = entry["date"].isoformat()[:7]
        months[key] = months.get(key, 0) + 1
    return {"in_file": sum(len(i) for i in data.values()), "imported": len(wanted), "mismatched": len(bad), "months": months}

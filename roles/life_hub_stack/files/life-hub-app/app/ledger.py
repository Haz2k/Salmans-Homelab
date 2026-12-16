import base64
import csv
import hashlib
import io
import json
import mimetypes
import os
import re
import uuid
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation
from typing import Literal

import requests
from fastapi import APIRouter, BackgroundTasks, HTTPException, UploadFile
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel

from .database import LedgerItem, LedgerLearned, LedgerReceipt, LedgerWord, SessionLocal

router = APIRouter(prefix="/api/ledger")
DATA_DIR = os.environ.get("RECEIPTS_DATA_DIR", "/data/receipts")
OLD_LEDGER = os.environ.get("OLD_LEDGER_URL", "http://192.168.0.9:8000")
Tag = Literal["business", "personal", "unsure"]
SEED = {
    "business": ["sugar", "corn starch", "cornstarch", "food color", "food coloring", "gas", "gasoline", "nutmeg",
                 "peanut", "cardamom", "aluminum", "aluminium", "foil", "clear wrap", "plastic wrap", "ziploc", "zip lock"],
    "personal": ["candy", "gum", "soda", "chips", "ice cream"],
}
MONEY = Decimal("0.01")


# ---------- tagging: your word lists, then what you taught it ----------
def norm(text):
    return " ".join(re.findall(r"[a-z]+", (text or "").lower()))


def _same(p, t):
    return p == t or (len(t) >= 4 and p.startswith(t)) or (len(p) >= 4 and t.startswith(p))


def _hit(word, tokens):
    return all(any(_same(p, t) for t in tokens) for p in word.split())


def load_rules(db):
    words = {"business": [], "personal": []}
    for w in db.query(LedgerWord).all():
        words[w.kind].append(w.word)
    return words, {r.norm: r.tag for r in db.query(LedgerLearned).all()}


def classify(description, rules):
    words, learned = rules
    n = norm(description)
    if n in learned:
        return learned[n], "learned"
    tokens = n.split()
    biz = any(_hit(w, tokens) for w in words["business"])
    per = any(_hit(w, tokens) for w in words["personal"])
    return ("business" if biz and not per else "personal" if per and not biz else "unsure"), "rule"


def reclassify(db):
    rules = load_rules(db)
    for it in db.query(LedgerItem).filter(LedgerItem.tag_by != "you").all():
        it.tag, it.tag_by = classify(it.description, rules)


def seed():
    with SessionLocal.begin() as db:
        if not db.query(LedgerWord).count():
            db.add_all(LedgerWord(kind=k, word=w) for k, ws in SEED.items() for w in ws)


# ---------- reading receipts with Claude ----------
PROMPT = """You are reading a purchase receipt. Return ONLY one JSON object, no other text, no markdown:
{"merchant": string or null, "purchase_date": "YYYY-MM-DD" or null,
 "items": [{"description": string, "quantity": number, "price": number}],
 "subtotal": number or null, "tax": number or null, "total": number or null}
"price" is the line's total price (quantity already applied). Use null for anything you cannot read confidently."""


def read_receipt(path, filename):
    from anthropic import Anthropic
    media = mimetypes.guess_type(filename)[0]
    media = media if media in ("image/jpeg", "image/png", "image/webp", "image/gif", "application/pdf") else "image/jpeg"
    data = base64.standard_b64encode(open(path, "rb").read()).decode()
    reply = Anthropic(api_key=os.environ["ANTHROPIC_API_KEY"]).messages.create(
        model="claude-sonnet-4-6", max_tokens=1500,
        messages=[{"role": "user", "content": [
            {"type": "document" if media == "application/pdf" else "image", "source": {"type": "base64", "media_type": media, "data": data}},
            {"type": "text", "text": PROMPT}]}])
    text = "".join(b.text for b in reply.content if b.type == "text").strip()
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text)
    try:
        return json.loads(text)
    except json.JSONDecodeError as err:
        raise ValueError("Could not read the receipt") from err


def _dec(v):
    try:
        return None if v is None else Decimal(str(v))
    except (InvalidOperation, ValueError):
        return None


def _date(v):
    try:
        return datetime.strptime(v, "%Y-%m-%d").date()
    except (TypeError, ValueError):
        return None


def process(rid):
    with SessionLocal() as db:
        r = db.get(LedgerReceipt, rid)
        if not r:
            return
        try:
            res = read_receipt(r.file_path, r.filename)
            r.merchant, r.purchase_date = res.get("merchant"), _date(res.get("purchase_date"))
            r.subtotal, r.tax, r.total = _dec(res.get("subtotal")), _dec(res.get("tax")), _dec(res.get("total"))
            rules = load_rules(db)
            for it in res.get("items") or []:
                price = _dec(it.get("price"))
                if price is None:
                    continue
                desc = str(it.get("description") or "Item")[:255]
                tag, by = classify(desc, rules)
                db.add(LedgerItem(receipt_id=rid, description=desc, quantity=_dec(it.get("quantity")) or 1, price=price, tag=tag, tag_by=by))
            r.status, r.error = "ready", None
        except Exception as err:  # shown on the page, not hidden
            db.rollback()
            r = db.get(LedgerReceipt, rid)
            r.status, r.error = "failed", str(err)[:500]
        db.commit()


@router.post("/upload")
def upload(files: list[UploadFile], background: BackgroundTasks, source: str = "web"):
    os.makedirs(DATA_DIR, exist_ok=True)
    out = []
    for f in files:
        data = f.file.read()
        digest = hashlib.sha256(data).hexdigest()
        with SessionLocal.begin() as db:
            if db.query(LedgerReceipt).filter_by(sha256=digest).first():
                out.append({"filename": f.filename, "result": "duplicate", "id": db.query(LedgerReceipt).filter_by(sha256=digest).first().id})
                continue
            rid = str(uuid.uuid4())
            path = os.path.join(DATA_DIR, rid + (os.path.splitext(f.filename or "")[1].lower() or ".jpg"))
            open(path, "wb").write(data)
            db.add(LedgerReceipt(id=rid, filename=f.filename or rid, file_path=path, sha256=digest, source=source))
        background.add_task(process, rid)
        out.append({"filename": f.filename, "result": "uploaded", "id": rid})
    return out


@router.get("/receipts/{rid}/status")
def status(rid: str):
    with SessionLocal() as db:
        r = db.get(LedgerReceipt, rid)
        if not r:
            raise HTTPException(404)
        items = db.query(LedgerItem).filter_by(receipt_id=rid).filter(LedgerItem.deleted_at.is_(None)).order_by(LedgerItem.id).all()
        return {"status": r.status, "error": r.error, "filename": r.filename, "merchant": r.merchant, "date": str(_when(r) or ""),
                "total": float(r.total) if r.total is not None else None, "tax": float(r.tax) if r.tax is not None else None,
                "items": [{"description": i.description, "price": float(i.price), "tag": i.tag} for i in items]}


@router.post("/receipts/{rid}/retry")
def retry(rid: str, background: BackgroundTasks):
    with SessionLocal.begin() as db:
        r = db.get(LedgerReceipt, rid)
        if not r or r.status != "failed":
            raise HTTPException(404)
        r.status = "processing"
    background.add_task(process, rid)
    return {"ok": True}


# ---------- what the page shows ----------
def _when(r):
    return r.purchase_date or (r.created_at.date() if r.created_at else None)


def _money(x):
    return float(Decimal(x).quantize(MONEY))


def _rows(db, month, tags):
    q = (db.query(LedgerItem, LedgerReceipt).join(LedgerReceipt, LedgerReceipt.id == LedgerItem.receipt_id)
         .filter(LedgerItem.deleted_at.is_(None), LedgerReceipt.deleted_at.is_(None), LedgerReceipt.status == "ready"))
    rows = [(i, r) for i, r in q.all() if (not month or str(_when(r) or "").startswith(month))]
    totals = {}
    for i, r in rows:
        totals[r.id] = totals.get(r.id, 0) + i.price
    return [(i, r, totals) for i, r in rows if i.tag in tags]


def _share(i, r, totals):
    return (r.tax or Decimal(0)) * i.price / totals[r.id] if totals.get(r.id) else Decimal(0)


@router.get("/summary")
def summary(month: str):
    with SessionLocal() as db:
        biz = _rows(db, month, ("business",))
        by = {}
        for i, r, totals in biz:
            g = by.setdefault(r.id, {"id": r.id, "merchant": r.merchant, "date": str(_when(r) or ""), "items": [], "total": Decimal(0)})
            g["items"].append({"id": i.id, "description": i.description, "price": _money(i.price)})
            g["total"] += i.price + _share(i, r, totals)
        total = sum((g["total"] for g in by.values()), Decimal(0))
        waiting = db.query(LedgerItem).join(LedgerReceipt, LedgerReceipt.id == LedgerItem.receipt_id).filter(
            LedgerItem.tag == "unsure", LedgerItem.deleted_at.is_(None), LedgerReceipt.deleted_at.is_(None)).count()
        attention = [{"id": r.id, "filename": r.filename, "status": r.status, "error": r.error}
                     for r in db.query(LedgerReceipt).filter(LedgerReceipt.deleted_at.is_(None), LedgerReceipt.status != "ready")]
        receipts = sorted(by.values(), key=lambda g: g["date"], reverse=True)
        for g in receipts:
            g["total"] = _money(g["total"])
        return {"month": month, "business_total": _money(total), "waiting": waiting, "receipts": receipts, "attention": attention}


@router.get("/review")
def review():
    with SessionLocal() as db:
        rows = (db.query(LedgerItem, LedgerReceipt).join(LedgerReceipt, LedgerReceipt.id == LedgerItem.receipt_id)
                .filter(LedgerItem.tag == "unsure", LedgerItem.deleted_at.is_(None), LedgerReceipt.deleted_at.is_(None))
                .order_by(LedgerItem.id).all())
        return [{"id": i.id, "description": i.description, "price": _money(i.price), "merchant": r.merchant, "date": str(_when(r) or "")} for i, r in rows]


@router.get("/personal")
def personal(month: str):
    with SessionLocal() as db:
        return [{"id": i.id, "description": i.description, "price": _money(i.price)} for i, r, _ in _rows(db, month, ("personal",))]


class Answer(BaseModel):
    tag: Literal["business", "personal"]


@router.post("/items/{iid}/tag")
def answer(iid: int, body: Answer):
    with SessionLocal.begin() as db:
        it = db.get(LedgerItem, iid)
        if not it:
            raise HTTPException(404)
        it.tag, it.tag_by = body.tag, "you"
        key = norm(it.description)
        if key:
            row = db.get(LedgerLearned, key)
            if row:
                row.tag = body.tag
            else:
                db.add(LedgerLearned(norm=key, tag=body.tag))
            for other in db.query(LedgerItem).filter(LedgerItem.tag == "unsure", LedgerItem.id != iid).all():
                if norm(other.description) == key:
                    other.tag, other.tag_by = body.tag, "learned"
    return {"ok": True}


# ---------- trash ----------
def _now():
    return datetime.now(timezone.utc)


@router.delete("/receipts/{rid}")
def trash_receipt(rid: str):
    with SessionLocal.begin() as db:
        r = db.get(LedgerReceipt, rid)
        if not r:
            raise HTTPException(404)
        r.deleted_at = _now()
    return {"ok": True}


@router.delete("/items/{iid}")
def trash_item(iid: int):
    with SessionLocal.begin() as db:
        it = db.get(LedgerItem, iid)
        if not it:
            raise HTTPException(404)
        it.deleted_at = _now()
    return {"ok": True}


@router.get("/trash")
def trash():
    with SessionLocal() as db:
        return {"receipts": [{"id": r.id, "name": r.merchant or r.filename} for r in db.query(LedgerReceipt).filter(LedgerReceipt.deleted_at.isnot(None))],
                "items": [{"id": i.id, "name": i.description} for i in db.query(LedgerItem).filter(LedgerItem.deleted_at.isnot(None))]}


@router.post("/restore/{kind}/{oid}")
def restore(kind: Literal["receipt", "item"], oid: str):
    with SessionLocal.begin() as db:
        row = db.get(LedgerReceipt, oid) if kind == "receipt" else db.get(LedgerItem, int(oid))
        if not row:
            raise HTTPException(404)
        row.deleted_at = None
    return {"ok": True}


@router.get("/receipts/{rid}/file")
def original(rid: str):
    with SessionLocal() as db:
        r = db.get(LedgerReceipt, rid)
        if not r or not r.file_path or not os.path.exists(r.file_path):
            raise HTTPException(404)
        return FileResponse(r.file_path, filename=r.filename)


# ---------- your word lists, as data ----------
class Word(BaseModel):
    kind: Literal["business", "personal"]
    word: str


@router.get("/words")
def words():
    with SessionLocal() as db:
        return {k: sorted(w for w in load_rules(db)[0][k]) for k in ("business", "personal")}


@router.post("/words")
def add_word(body: Word):
    word = norm(body.word)
    if not word:
        raise HTTPException(422, "Type a word")
    with SessionLocal.begin() as db:
        if not db.query(LedgerWord).filter_by(kind=body.kind, word=word).first():
            db.add(LedgerWord(kind=body.kind, word=word))
            db.flush()
        reclassify(db)
    return {"ok": True}


@router.delete("/words")
def remove_word(body: Word):
    with SessionLocal.begin() as db:
        db.query(LedgerWord).filter_by(kind=body.kind, word=norm(body.word)).delete()
        reclassify(db)
    return {"ok": True}


# ---------- export ----------
def _cell(v):
    v = "" if v is None else str(v)
    return "'" + v if v[:1] in "=+-@" else v


@router.get("/export.csv")
def export(month: str):
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(["Date", "Store", "Item", "Quantity", "Price", "Tax share", "Total"])
    total = Decimal(0)
    with SessionLocal() as db:
        for i, r, totals in sorted(_rows(db, month, ("business",)), key=lambda x: (str(_when(x[1])), x[1].id)):
            share = _share(i, r, totals)
            total += i.price + share
            w.writerow([_when(r), _cell(r.merchant), _cell(i.description), i.quantity, i.price, share.quantize(MONEY), (i.price + share).quantize(MONEY)])
    w.writerow(["", "", "", "", "", "Business total", total.quantize(MONEY)])
    return Response(out.getvalue(), media_type="text/csv", headers={"Content-Disposition": f'attachment; filename="business-{month}.csv"'})


# ---------- bring over the old Ledger ----------
@router.post("/import-old")
def import_old():
    try:
        old = requests.get(f"{OLD_LEDGER}/api/receipts", timeout=30).json()
    except Exception as err:
        raise HTTPException(502, "Could not reach the old Ledger") from err
    os.makedirs(DATA_DIR, exist_ok=True)
    added = skipped = 0
    with SessionLocal.begin() as db:
        rules = load_rules(db)
        have = {r.old_id for r in db.query(LedgerReceipt).filter(LedgerReceipt.old_id.isnot(None))}
        for o in old:
            if o["id"] in have or not o.get("line_items"):
                continue
            path, digest = "", None
            try:
                blob = requests.get(f"{OLD_LEDGER}/files/{o['stored_filename']}", timeout=60)
                blob.raise_for_status()
                digest = hashlib.sha256(blob.content).hexdigest()
                path = os.path.join(DATA_DIR, o["id"] + os.path.splitext(o["stored_filename"])[1])
                open(path, "wb").write(blob.content)
            except Exception:
                path = ""
            if digest and db.query(LedgerReceipt).filter_by(sha256=digest).first():
                digest = None  # same picture already here: keep the data, skip the duplicate flag
            db.add(LedgerReceipt(id=str(uuid.uuid4()), old_id=o["id"], source="old", filename=o["filename"], file_path=path, sha256=digest,
                                 merchant=o.get("merchant"), purchase_date=_date(o.get("purchase_date")), subtotal=_dec(o.get("subtotal")),
                                 tax=_dec(o.get("tax")), total=_dec(o.get("total")), status="ready"))
            db.flush()
            rid = db.query(LedgerReceipt).filter_by(old_id=o["id"]).one().id
            for li in o["line_items"]:
                tag, by = classify(li["description"], rules)
                db.add(LedgerItem(receipt_id=rid, description=li["description"], quantity=_dec(li["quantity"]) or 1, price=_dec(li["price"]), tag=tag, tag_by=by))
            added += 1
    with SessionLocal() as db:
        want = sum((Decimal(str(li["price"])) for o in old if o.get("line_items") for li in o["line_items"]), Decimal(0))
        ids = [o["id"] for o in old if o.get("line_items")]
        rows = db.query(LedgerItem).join(LedgerReceipt, LedgerReceipt.id == LedgerItem.receipt_id).filter(LedgerReceipt.old_id.in_(ids)).all()
        got = sum((i.price for i in rows), Decimal(0))
        count = db.query(LedgerReceipt).filter(LedgerReceipt.old_id.in_(ids)).count()
    return {"old_receipts": len(ids), "in_ledger_v2": count, "added_now": added, "old_items_total": _money(want), "v2_items_total": _money(got), "match": count == len(ids) and want == got}

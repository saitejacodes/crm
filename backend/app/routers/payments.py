import csv
import io
from datetime import date

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from ..auth import STAFF, require
from ..db import get_db
from ..models import Member, Membership, Payment, User
from ..schemas import PaymentOut, RejectIn
from ..device import sync_member
from ..serializers import payment_out
from ..services import audit, local_day_bounds, mark_verified, now_utc, require_found, to_local

router = APIRouter(prefix="/api/payments", tags=["payments"])

LOAD = (
    selectinload(Payment.member).selectinload(Member.user),
    selectinload(Payment.membership).selectinload(Membership.plan),
)


def _query(status: str | None, start: date | None, end: date | None):
    q = select(Payment).options(*LOAD).order_by(Payment.id.desc())
    if status:
        q = q.where(Payment.status == status)
    # dates are gym-local days; the stored moments are UTC
    if start:
        q = q.where(Payment.created_at >= local_day_bounds(start)[0])
    if end:
        q = q.where(Payment.created_at < local_day_bounds(end)[1])
    return q


@router.get("", response_model=list[PaymentOut])
def list_payments(status: str | None = None, start: date | None = None, end: date | None = None,
                  limit: int = 300, _: User = Depends(require(*STAFF)), db: Session = Depends(get_db)):
    return [payment_out(p) for p in db.scalars(_query(status, start, end).limit(max(1, min(limit, 2000))))]


def _cell(v) -> str:
    """Excel runs cells starting with = + - @ as formulas; names come from a public form, so defuse them."""
    s = "" if v is None else str(v)
    return "'" + s if s[:1] in ("=", "+", "-", "@", "\t", "\r") else s


@router.post("/{payment_id}/verify", response_model=PaymentOut)
def verify(payment_id: int, staff: User = Depends(require(*STAFF)), db: Session = Depends(get_db)):
    p = require_found(db.get(Payment, payment_id), "Payment")
    if p.status != "pending":
        raise HTTPException(400, f"Payment is already {p.status}")
    mark_verified(db, p, staff.id)
    audit(db, staff, "payment_verify", "payment", p.id, {"status": "pending"},
          {"status": "verified", "receipt_no": p.receipt_no, "amount": p.amount})
    db.flush()
    db.refresh(p.member)
    sync_member(db, p.member)
    db.commit()
    return payment_out(p)


@router.post("/{payment_id}/reject", response_model=PaymentOut)
def reject(payment_id: int, body: RejectIn, staff: User = Depends(require(*STAFF)), db: Session = Depends(get_db)):
    p = require_found(db.get(Payment, payment_id), "Payment")
    if p.status != "pending":
        raise HTTPException(400, f"Payment is already {p.status}")
    p.status = "rejected"
    p.note = body.note or "Payment not received"
    p.verified_by = staff.id
    p.verified_at = now_utc()
    if p.membership and p.membership.status == "pending":
        p.membership.status = "cancelled"
    audit(db, staff, "payment_reject", "payment", p.id, {"status": "pending"}, {"status": "rejected"}, p.note)
    db.commit()
    return payment_out(p)


def _when(at) -> str:
    """Gym-local date and time, e.g. 30-11-2026 18:05."""
    return to_local(at).strftime("%d-%m-%Y %H:%M") if at else ""


@router.get("/export.csv")
def export_csv(status: str | None = "verified", start: date | None = None, end: date | None = None,
               _: User = Depends(require("owner")), db: Session = Depends(get_db)):
    buf = io.StringIO()
    buf.write("\ufeff")  # tells Excel the file is UTF-8, so Telugu / Hindi names and ₹ show correctly
    w = csv.writer(buf)
    w.writerow(["Receipt", "Date", "Member code", "Member", "Plan", "Plan price", "Discount", "Offer", "Amount paid", "Method", "UTR", "Status"])
    for p in db.scalars(_query(status, start, end)):
        o = payment_out(p)
        w.writerow([_cell(x) for x in (
            o.receipt_no, _when(o.verified_at or o.created_at), o.member_code, o.member_name, o.plan_name,
            o.list_price if o.list_price is not None else o.amount, o.discount, o.discount_note, o.amount,
            o.method, o.utr, o.status)])
    buf.seek(0)
    return StreamingResponse(
        iter([buf.getvalue()]), media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="payments.csv"'},
    )

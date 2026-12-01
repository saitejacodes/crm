import csv
import io
from datetime import date

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response, StreamingResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from ..auth import STAFF, require
from ..db import get_db
from ..models import Member, Membership, Payment, User
from ..schemas import PaymentOut, PaymentSummaryOut, ReceiptOut, RejectIn, VoidIn
from ..device import sync_member
from ..serializers import payment_out
from ..services import (
    audit, get_gym, local_day_bounds, mark_verified, now_utc, require_found, to_local, today_local, void_payment,
)

router = APIRouter(prefix="/api/payments", tags=["payments"])

LOAD = (
    selectinload(Payment.member).selectinload(Member.user),
    selectinload(Payment.member).selectinload(Member.memberships),
    selectinload(Payment.membership).selectinload(Membership.plan),
    selectinload(Payment.recorded_by),
)
STATUSES = {"pending", "verified", "rejected", "void"}
# the day money counts on: when it was confirmed (a member's UPI may be confirmed the next day)
PAID_ON = func.coalesce(Payment.verified_at, Payment.created_at)


def _statuses(status: str | None) -> list[str]:
    out = [s.strip() for s in (status or "").split(",") if s.strip()]
    if any(s not in STATUSES for s in out):
        raise HTTPException(400, "Unknown payment status")
    return out


def _query(status: str | None, start: date | None, end: date | None, method: str | None = None):
    q = select(Payment).options(*LOAD).order_by(PAID_ON.desc(), Payment.id.desc())
    if st := _statuses(status):
        q = q.where(Payment.status.in_(st))
    if method:
        if method not in ("upi", "cash"):
            raise HTTPException(400, "Method is upi or cash")
        q = q.where(Payment.method == method)
    # dates are gym-local days; the stored moments are UTC
    if start:
        q = q.where(PAID_ON >= local_day_bounds(start)[0])
    if end:
        q = q.where(PAID_ON < local_day_bounds(end)[1])
    return q


@router.get("", response_model=list[PaymentOut])
def list_payments(status: str | None = None, start: date | None = None, end: date | None = None,
                  method: str | None = None, limit: int = 300, _: User = Depends(require(*STAFF)),
                  db: Session = Depends(get_db)):
    return [payment_out(p) for p in db.scalars(_query(status, start, end, method).limit(max(1, min(limit, 2000))))]


@router.get("/summary", response_model=PaymentSummaryOut)
def summary(start: date | None = None, end: date | None = None, method: str | None = None,
            _: User = Depends(require("owner")), db: Session = Depends(get_db)):
    """Money actually taken in the range. Undone payments and register imports (no payment) don't count."""
    rows = db.scalars(_query("verified", start, end, method)).all()
    t0, t1 = local_day_bounds(today_local())
    cash_today = db.scalar(select(func.coalesce(func.sum(Payment.amount), 0)).where(
        Payment.status == "verified", Payment.method == "cash", Payment.verified_at >= t0, Payment.verified_at < t1))
    return PaymentSummaryOut(
        total=sum(p.amount for p in rows), upi=sum(p.amount for p in rows if p.method == "upi"),
        cash=sum(p.amount for p in rows if p.method == "cash"),
        discounts=sum((p.membership.discount or 0) for p in rows if p.membership), count=len(rows),
        cash_today=int(cash_today or 0))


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


@router.post("/{payment_id}/void", response_model=PaymentOut)
def void(payment_id: int, body: VoidIn, owner: User = Depends(require("owner")), db: Session = Depends(get_db)):
    """Recorded by mistake (wrong member, entered twice): within 24 hours, owner only, with a reason."""
    p = require_found(db.scalar(select(Payment).where(Payment.id == payment_id).with_for_update()), "Payment")
    db.scalar(select(Member).where(Member.id == p.member_id).with_for_update())  # one money change per member at a time
    void_payment(db, p, owner, body.reason)
    db.commit()
    db.refresh(p)
    return payment_out(p)


@router.get("/receipt/{receipt_no}", response_model=ReceiptOut)
def receipt(receipt_no: str, _: User = Depends(require(*STAFF)), db: Session = Depends(get_db)):
    p = db.scalar(select(Payment).options(*LOAD).where(Payment.receipt_no == receipt_no))
    require_found(p, "Receipt")
    gym, ms = get_gym(db), p.membership
    custom = ms is not None and ms.discount and not ms.offer_id
    return ReceiptOut(
        receipt_no=p.receipt_no, status=p.status, gym_name=gym.gym_name, gym_address=gym.address or None,
        gym_phone=gym.phone or None, member_name=p.member.user.name, member_code=p.member.code,
        plan_name=ms.plan.name if ms else None, period_start=ms.start_date if ms else None,
        period_end=ms.end_date if ms else None, list_price=ms.list_price if ms else None,
        discount=(ms.discount or 0) if ms else 0, offer_name=None if custom or not ms else ms.discount_note,
        custom_reason=ms.discount_note if custom else None, amount=p.amount, method=p.method,
        utr=p.utr, paid_at=p.verified_at, void_reason=p.void_reason)


# ---- downloads for the accountant: one row builder for CSV and Excel ----

HEAD = ["Receipt", "Date", "Time", "Member code", "Member", "Plan", "From", "To", "List price", "Discount", "Offer",
        "Custom reason", "Amount", "Method", "UTR", "Source", "Recorded by", "Status"]
SOURCE = {"desk": "Desk", "join": "QR form", "member_upi": "Member app"}
STATUS = {"verified": "Paid", "void": "Recorded by mistake", "pending": "Waiting", "rejected": "Not received"}


def _cell(v) -> str:
    """Excel runs cells starting with = + - @ as formulas; names come from a public form, so defuse them."""
    s = "" if v is None else str(v)
    return "'" + s if s[:1] in ("=", "+", "-", "@", "\t", "\r") else s


def _d(v) -> str:
    return v.strftime("%d-%m-%Y") if v else ""


def _rows(db: Session, status: str | None, start: date | None, end: date | None, method: str | None):
    """Yields lists of cells (numbers stay numbers); then opening balances; then the total row."""
    total = 0
    for p in db.scalars(_query(status, start, end, method)):
        ms, when = p.membership, to_local(p.verified_at or p.created_at)
        custom = ms is not None and ms.discount and not ms.offer_id
        if p.status == "verified":
            total += p.amount
        void = p.status == "void"  # listed, but its amount is left blank so adding up the column stays right
        yield [p.receipt_no, when.strftime("%d-%m-%Y"), when.strftime("%H:%M"), p.member.code, p.member.user.name,
               ms.plan.name if ms else None, _d(ms.start_date if ms else None), _d(ms.end_date if ms else None),
               ms.list_price if ms and ms.list_price is not None else p.amount, (ms.discount or 0) if ms else 0,
               None if custom or not ms else ms.discount_note, ms.discount_note if custom else None,
               None if void else p.amount, p.method.upper(), p.utr, SOURCE.get(p.source, p.source),
               p.recorded_by.name if p.recorded_by else None,
               f"Recorded by mistake (₹{p.amount:,}): {p.void_reason or ''}".rstrip(": ") if void else STATUS.get(p.status, p.status)]
    # members brought in from the paper register: ₹0, shown so the books start complete, not counted
    if not method and (not status or "verified" in _statuses(status)):
        q = select(Member).options(selectinload(Member.user), selectinload(Member.memberships).selectinload(
            Membership.plan)).where(Member.imported_at.is_not(None)).order_by(Member.imported_at)
        if start:
            q = q.where(Member.imported_at >= local_day_bounds(start)[0])
        if end:
            q = q.where(Member.imported_at < local_day_bounds(end)[1])
        for m in db.scalars(q):
            imp = next((x for x in m.memberships if x.source == "import"), None)
            when = to_local(m.imported_at)
            yield ["Opening balance", when.strftime("%d-%m-%Y"), when.strftime("%H:%M"), m.code, m.user.name,
                   imp.plan.name if imp else None, _d(imp.start_date if imp else None), _d(imp.end_date if imp else None),
                   None, None, None, None, 0, None, None, "Register", None, "From the register (not counted)"]
    yield ["Total", None, None, None, None, None, None, None, None, None, None, None, total, None, None, None, None, None]


def _name(start: date | None, end: date | None, ext: str) -> str:
    span = f"_{start:%Y-%m-%d}" if start else ""
    span += f"_to_{end:%Y-%m-%d}" if end else ""
    return f'attachment; filename="payments{span}.{ext}"'


@router.get("/export.csv")
def export_csv(status: str | None = "verified,void", start: date | None = None, end: date | None = None,
               method: str | None = None, _: User = Depends(require("owner")), db: Session = Depends(get_db)):
    buf = io.StringIO()
    buf.write("\ufeff")  # tells Excel the file is UTF-8, so Telugu / Hindi names and ₹ show correctly
    w = csv.writer(buf)
    w.writerow(HEAD)
    for row in _rows(db, status, start, end, method):
        w.writerow([_cell(x) for x in row])
    return StreamingResponse(iter([buf.getvalue()]), media_type="text/csv",
                             headers={"Content-Disposition": _name(start, end, "csv")})


@router.get("/export.xlsx")
def export_xlsx(status: str | None = "verified,void", start: date | None = None, end: date | None = None,
                method: str | None = None, _: User = Depends(require("owner")), db: Session = Depends(get_db)):
    from openpyxl import Workbook
    from openpyxl.styles import Font

    wb = Workbook()
    ws = wb.active
    ws.title = "Payments"
    ws.append(HEAD)
    for c in ws[1]:
        c.font = Font(bold=True)
    for row in _rows(db, status, start, end, method):
        # numbers stay numbers and dates stay dates so Excel can add and sort them; text that starts with "="
        # would become a formula in .xlsx, so only that is defused
        out_row = []
        for i, x in enumerate(row):
            if isinstance(x, str) and HEAD[i] in ("Date", "From", "To") and len(x) == 10 and x[2] == "-":
                x = date(int(x[6:]), int(x[3:5]), int(x[:2]))
            elif isinstance(x, str) and x.startswith("="):
                x = "'" + x
            out_row.append(x)
        ws.append(out_row)
    for col in ("B", "G", "H"):
        for c in ws[col][1:]:
            c.number_format = "DD-MM-YYYY"
    ws[ws.max_row][0].font = Font(bold=True)
    ws.freeze_panes = "A2"
    for col, width in zip("ABCDEFGHIJKLMNOPQR", (14, 11, 7, 11, 22, 12, 11, 11, 10, 9, 16, 18, 9, 7, 16, 11, 14, 18)):
        ws.column_dimensions[col].width = width
    out = io.BytesIO()
    wb.save(out)
    return Response(out.getvalue(), headers={"Content-Disposition": _name(start, end, "xlsx")},
                    media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")

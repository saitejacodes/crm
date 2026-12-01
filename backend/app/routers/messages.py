"""WhatsApp messages: the owner's wording and reminder days, one message ready for one member, a log of
what was opened, and a one-by-one round (today's reminders, or an offer)."""
from datetime import date, timedelta
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from .. import messaging as msg
from ..auth import STAFF, require
from ..config import settings
from ..db import get_db
from ..models import Member, Membership, MessageLog, MessageTemplate, Offer, Payment, Plan, User
from ..pricing import offer_applies
from ..services import audit, get_gym, member_status, now_utc, require_found, today_local

router = APIRouter(prefix="/api/messages", tags=["whatsapp"])

Lang = Literal["en", "te", "hi"]
Kind = Literal["reminder_before", "reminder_expired", "welcome", "receipt", "offer"]


class MsgSettingsIn(BaseModel):
    msg_lang: Lang = "en"
    remind_before: list[int] = Field(default_factory=lambda: [7, 3, 1])
    remind_after: list[int] = Field(default_factory=lambda: [1, 3, 7])
    upi_link: bool = False

    @field_validator("remind_before", "remind_after")
    @classmethod
    def _days(cls, v, info):
        low = 0 if info.field_name == "remind_before" else 1
        if len(v) > 6 or len(set(v)) != len(v) or any(d < low or d > 60 for d in v):
            raise ValueError("Use numbers from 0 to 60, like 7, 3, 1.")
        return v


class TemplateIn(BaseModel):
    body: str = Field(max_length=2000)


class PreviewIn(BaseModel):
    kind: Kind
    lang: Lang = "en"
    body: str = Field(max_length=2000)


class LogIn(BaseModel):
    member_id: int
    kind: Kind
    lang: Lang = "en"
    text: str = Field(min_length=1, max_length=2000)
    receipt_no: str | None = None
    offer_id: int | None = None


class OutcomeIn(BaseModel):
    status: Literal["sent", "skipped"]


def _settings_out(db: Session) -> dict:
    gym = get_gym(db)
    tpl = {(t.kind, t.lang): t.body for t in db.scalars(select(MessageTemplate))}
    return {
        "msg_lang": gym.msg_lang, "remind_before": msg.parse_days(gym.remind_before),
        "remind_after": msg.parse_days(gym.remind_after), "upi_link": gym.upi_link_in_reminder,
        "has_upi_id": bool(gym.upi_id), "member_app": settings.member_app_enabled,
        "placeholders": msg.PLACEHOLDERS,
        "templates": [{"kind": k, "lang": lang, "body": tpl.get((k, lang), msg.DEFAULTS[k][lang]),
                       "is_default": (k, lang) not in tpl, "default_body": msg.DEFAULTS[k][lang]}
                      for k in msg.KINDS for lang in msg.LANGS],
    }


@router.get("/settings")
def read_settings(_: User = Depends(require("owner")), db: Session = Depends(get_db)):
    return _settings_out(db)


@router.put("/settings")
def write_settings(body: MsgSettingsIn, owner: User = Depends(require("owner")), db: Session = Depends(get_db)):
    gym = get_gym(db)
    if body.upi_link and not gym.upi_id:
        raise HTTPException(400, "Add the gym's UPI ID in Gym details first.")
    new = {"msg_lang": body.msg_lang, "remind_before": ",".join(map(str, sorted(body.remind_before, reverse=True))),
           "remind_after": ",".join(map(str, sorted(body.remind_after))), "upi_link_in_reminder": body.upi_link}
    before = {k: getattr(gym, k) for k in new}
    changed = [k for k in new if before[k] != new[k]]
    for k in changed:
        setattr(gym, k, new[k])
    if changed:
        audit(db, owner, "message_settings_change", "gym_settings", gym.id,
              {k: before[k] for k in changed}, {k: new[k] for k in changed})
    db.commit()
    return _settings_out(db)


def _kind_lang(kind: str, lang: str):
    if kind not in msg.KINDS or lang not in msg.LANGS:
        raise HTTPException(404, "There's no such message.")


@router.put("/templates/{kind}/{lang}")
def save_template(kind: str, lang: str, body: TemplateIn, owner: User = Depends(require("owner")),
                  db: Session = Depends(get_db)):
    _kind_lang(kind, lang)
    try:
        msg.check_template(kind, body.body)
    except ValueError as e:
        raise HTTPException(422, str(e)) from None
    row = db.scalar(select(MessageTemplate).where(MessageTemplate.kind == kind, MessageTemplate.lang == lang))
    old = row.body if row else msg.DEFAULTS[kind][lang]
    if row is None:
        row = MessageTemplate(kind=kind, lang=lang, body=body.body)
        db.add(row)
    row.body, row.updated_at, row.updated_by = body.body, now_utc(), owner.id
    db.flush()
    audit(db, owner, "message_template_change", "message_templates", row.id,
          {"kind": kind, "lang": lang, "body": old}, {"kind": kind, "lang": lang, "body": body.body})
    db.commit()
    return {"kind": kind, "lang": lang, "body": row.body, "is_default": False, "default_body": msg.DEFAULTS[kind][lang]}


@router.delete("/templates/{kind}/{lang}")
def reset_template(kind: str, lang: str, owner: User = Depends(require("owner")), db: Session = Depends(get_db)):
    _kind_lang(kind, lang)
    row = db.scalar(select(MessageTemplate).where(MessageTemplate.kind == kind, MessageTemplate.lang == lang))
    if row is not None:
        audit(db, owner, "message_template_change", "message_templates", row.id,
              {"kind": kind, "lang": lang, "body": row.body}, {"kind": kind, "lang": lang, "default": True})
        db.delete(row)
        db.commit()
    d = msg.DEFAULTS[kind][lang]
    return {"kind": kind, "lang": lang, "body": d, "is_default": True, "default_body": d}


@router.post("/preview")
def preview(body: PreviewIn, _: User = Depends(require("owner")), db: Session = Depends(get_db)):
    """How the message looks for a sample member: Ravi Kumar, Monthly, ending in 3 days."""
    try:
        msg.check_template(body.kind, body.body)
    except ValueError as e:
        raise HTTPException(422, str(e)) from None
    gym = get_gym(db)
    t = today_local()
    plan = db.scalar(select(Plan).where(Plan.is_active.is_(True)).order_by(Plan.duration_days, Plan.id))
    offer = next((o for o in db.scalars(select(Offer).where(Offer.is_active.is_(True), Offer.starts_on <= t,
                                                              Offer.ends_on >= t))), None)
    price = plan.price if plan else 1000
    off = (price * offer.value // 100 if offer.kind == "percent" else offer.value) if offer else price // 10
    text = msg.render(body.body, {
        "first_name": "Ravi", "name": "Ravi Kumar", "member_code": "M0001", "gym_name": gym.gym_name,
        "gym_phone": gym.phone, "timings": gym.timings, "upi_id": gym.upi_id or "(your UPI ID)",
        "plan": plan.name if plan else "Monthly", "end_date": msg.day_text(t + timedelta(days=3)), "days_left": 3,
        "price": msg.inr_digits(price), "receipt_no": "R2612-00010", "amount": msg.inr_digits(price),
        "offer_name": offer.name if offer else "Festival offer", "offer_price": msg.inr_digits(max(0, price - off))})
    return {"text": text}


def _member(db: Session, member_id: int) -> Member:
    m = db.scalar(select(Member).where(Member.id == member_id).options(
        selectinload(Member.user), selectinload(Member.memberships).selectinload(Membership.plan)))
    return require_found(m, "Member")


def _running_offer(db: Session, offer_id: int) -> Offer:
    o = require_found(db.get(Offer, offer_id), "Offer")
    t = today_local()
    if not (o.is_active and o.starts_on <= t <= o.ends_on):
        raise HTTPException(400, "This offer isn't running today.")
    return o


def _offer_plan(db: Session, offer: Offer, member: Member, plans: list[Plan]):
    """The member's own plan if the offer covers it, else the shortest plan it covers."""
    ids = {int(x) for x in (offer.plan_ids or "").split(",") if x.strip()}
    own = max((x for x in member.memberships if x.status == "active" and x.end_date), key=lambda x: x.end_date, default=None)
    if own and (not ids or own.plan_id in ids):
        return own.plan
    covered = [p for p in plans if p.is_active and (not ids or p.id in ids)]
    return min(covered, key=lambda p: (p.duration_days, p.id), default=None)


@router.get("/prepare")
def prepare_one(kind: str, member_id: int | None = None, receipt_no: str | None = None, offer_id: int | None = None,
                lang: str | None = None, _: User = Depends(require(*STAFF)), db: Session = Depends(get_db)):
    """One message ready to open: the text and both links (phone app and WhatsApp Web)."""
    gym = get_gym(db)
    payment = None
    if kind == "receipt":
        payment = db.scalar(select(Payment).where(Payment.receipt_no == (receipt_no or "")))
        require_found(payment, "Receipt")
        if payment.status == "void":
            raise HTTPException(409, "This payment was recorded by mistake, so there's no receipt to send.")
        member_id = payment.member_id
    if member_id is None:
        raise HTTPException(400, "Say which member.")
    m = _member(db, member_id)
    st = member_status(m, gym.expiry_alert_days)
    if kind == "reminder":
        kind = msg.reminder_kind(m, gym.expiry_alert_days)
    if kind not in msg.KINDS:
        raise HTTPException(422, "Unknown message.")
    if kind in msg.REMINDERS:
        if not m.user.is_active:
            raise HTTPException(400, "They left the gym.")
        if st["end_date"] is None:
            raise HTTPException(400, "They have no plan yet.")
    offer = offer_plan = None
    if kind == "offer":
        offer = _running_offer(db, offer_id or 0)
        plans = list(db.scalars(select(Plan)))
        offer_plan = _offer_plan(db, offer, m, plans)
        if offer_plan is None or not offer_applies(offer, offer_plan, m, today_local()):
            raise HTTPException(400, "This offer isn't running for them today.")
    last = msg.last_reminders(db, [m.id]).get(m.id)
    return msg.prepare(db, gym, m, kind, templates=msg.load_templates(db), offers=msg.auto_offers(db),
                       payment=payment, offer=offer, offer_plan=offer_plan, lang=lang, last_reminded=last)


@router.post("/log", status_code=201)
def log_opened(body: LogIn, user: User = Depends(require(*STAFF)), db: Session = Depends(get_db)):
    """WhatsApp was opened with this text. Called as the link opens; it can't know if they pressed send."""
    require_found(db.get(Member, body.member_id), "Member")
    pay_id = None
    if body.receipt_no:
        pay = db.scalar(select(Payment).where(Payment.receipt_no == body.receipt_no))
        if pay is None or pay.member_id != body.member_id:
            raise HTTPException(400, "That receipt is not this member's.")
        pay_id = pay.id
    if body.offer_id is not None:
        require_found(db.get(Offer, body.offer_id), "Offer")
    row = MessageLog(member_id=body.member_id, kind=body.kind, lang=body.lang, channel="wa_link", status="opened",
                     text=body.text, sent_by=user.id, opened_at=now_utc(), payment_id=pay_id, offer_id=body.offer_id)
    db.add(row)
    db.commit()
    return {"id": row.id, "opened_at": row.opened_at.isoformat()}


@router.post("/{log_id}/outcome")
def outcome(log_id: int, body: OutcomeIn, _: User = Depends(require(*STAFF)), db: Session = Depends(get_db)):
    row = require_found(db.get(MessageLog, log_id), "Message")
    if row.status != "opened" or now_utc() - row.opened_at > timedelta(hours=24):
        raise HTTPException(409, "Too late to change this.")
    row.status, row.outcome_at = body.status, now_utc()
    db.commit()
    return {"id": row.id, "status": row.status}


@router.get("/round")
def message_round(kind: Literal["reminders", "offer"], offer_id: int | None = None,
                  _: User = Depends(require(*STAFF)), db: Session = Depends(get_db)):
    """Everyone to message, in order, each with the text ready. Reminders: due today (same order as Renew
    soon). Offer: plan ends in the next 30 days or ended in the last 90, and not sent this offer yet."""
    from .dashboard import _members, _renew_soon
    gym = get_gym(db)
    members, outs = _members(db, gym)
    by_id = {m.id: m for m in members}
    templates, offers = msg.load_templates(db), msg.auto_offers(db)
    last = msg.last_reminders(db)
    t = today_local()
    items = []
    if kind == "reminders":
        due_ids = {o.id for o in outs if o.end_date and msg.is_due(o.end_date, last.get(o.id), gym)}
        order = _renew_soon(outs)
        order_ids = [o.id for o in order if o.id in due_ids]
        rest = sorted((o for o in outs if o.id in due_ids and o.id not in set(order_ids)),
                      key=lambda o: (abs(o.days_left), o.status == "expired", o.name.lower(), o.id))
        chosen = [by_id[i] for i in order_ids] + [by_id[o.id] for o in rest]
        for m in chosen:
            items.append((m, msg.prepare(db, gym, m, msg.reminder_kind(m, gym.expiry_alert_days), templates=templates,
                                         offers=offers, last_reminded=last.get(m.id))))
    else:
        offer = _running_offer(db, offer_id or 0)
        plans = list(db.scalars(select(Plan)))
        sent = set(db.scalars(select(MessageLog.member_id).where(MessageLog.offer_id == offer.id,
                                                                 MessageLog.status != "skipped")))
        lo, hi = t - timedelta(days=90), t + timedelta(days=30)
        for o in sorted(outs, key=lambda o: (o.end_date or date.max, o.name.lower(), o.id)):
            if o.id in sent or not o.end_date or not (lo <= o.end_date <= hi):
                continue
            m = by_id[o.id]
            p = _offer_plan(db, offer, m, plans)
            if p is None or not offer_applies(offer, p, m, t):
                continue
            items.append((m, msg.prepare(db, gym, m, "offer", templates=templates, offers=offers, offer=offer,
                                         offer_plan=p)))
    out_by_id = {o.id: o for o in outs}
    return {"total": len(items), "items": [
        {"member": {"id": m.id, "code": m.code, "name": m.user.name, "plan": out_by_id[m.id].plan,
                    "status": out_by_id[m.id].status, "days_left": out_by_id[m.id].days_left,
                    "end_date": out_by_id[m.id].end_date},
         "kind": p["kind"], "prepared": p} for m, p in items]}

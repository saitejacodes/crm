"""WhatsApp messages: the wording (defaults in message_defaults.json, the owner's edits in message_templates),
filling it in for one member, the wa.me / WhatsApp Web links, and which day a reminder is due.

Nothing here sends anything. Today a person taps a link and presses send in WhatsApp (WHATSAPP_MODE=link).
An automatic sender would plug in where `prepare()` says `channel`."""
import json
import re
from datetime import date, datetime, timedelta
from pathlib import Path
from urllib.parse import quote as urlquote

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .config import settings
from .models import GymSettings, Member, MessageLog, MessageTemplate, Offer, Payment
from .pricing import offer_discount, quote
from .services import current_membership, member_status, to_local, today_local

KINDS = ("reminder_before", "reminder_expired", "welcome", "receipt", "offer")
REMINDERS = ("reminder_before", "reminder_expired")
LANGS = ("en", "te", "hi")
DEFAULTS: dict[str, dict[str, str]] = json.loads((Path(__file__).parent / "message_defaults.json").read_text("utf-8"))
MAX_LEN = 700
CATCH_UP = 2  # a reminder day that was missed stays due this many days more
HIDE_DAYS = 2  # "Hide people reminded in the last 2 days"

_COMMON = ["first_name", "name", "member_code", "gym_name", "gym_phone", "timings", "upi_id"]
PLACEHOLDERS: dict[str, list[str]] = {
    "reminder_before": _COMMON + ["plan", "end_date", "days_left", "price"],
    "reminder_expired": _COMMON + ["plan", "end_date", "days_left", "price"],
    "welcome": _COMMON + ["plan", "end_date"],
    "receipt": _COMMON + ["plan", "end_date", "receipt_no", "amount"],
    "offer": _COMMON + ["plan", "price", "offer_name", "offer_price", "end_date"],
}
ALL_WORDS = sorted({w for ws in PLACEHOLDERS.values() for w in ws})
ONLY_IN = {w: next(k for k in KINDS if w in PLACEHOLDERS[k]) for w in ALL_WORDS}
_WORD = re.compile(r"\{([a-z_]+)\}")
# words that send people to the members' app (not "any UPI app"): refused while that app is off
_APP = re.compile(r"\b(our|gym'?s?|members?'?|sv)\s+app\b|\b(in|on|through|via|use|open|download)\s+(the|our)\s+app\b"
                  r"|మా\s*యాప్|జిమ్\s*యాప్|हमारे\s*ऐप|जिम\s*(के\s*)?ऐप", re.IGNORECASE)
KIND_NAME = {"reminder_before": "before-the-end", "reminder_expired": "after-it-ended", "welcome": "welcome",
             "receipt": "receipt", "offer": "offer"}


def check_template(kind: str, body: str, member_app_on: bool | None = None) -> None:
    """Raises ValueError with plain words when the owner's text can't be used."""
    app_on = settings.member_app_enabled if member_app_on is None else member_app_on
    if not body.strip() or len(body) > MAX_LEN:
        raise ValueError(f"Write the message (up to {MAX_LEN} letters).")
    for w in _WORD.findall(body):
        if w not in ALL_WORDS:
            raise ValueError(f"{{{w}}} isn't something the app can fill in. Tap one of the buttons.")
        if w not in PLACEHOLDERS[kind]:
            raise ValueError(f"{{{w}}} can only be used in the {KIND_NAME[ONLY_IN[w]]} message.")
    if "{" in _WORD.sub("", body) or "}" in _WORD.sub("", body):
        raise ValueError("Use { and } only around the words from the list.")
    if not app_on and _APP.search(body):
        raise ValueError("The members' app is off, so don't ask people to use the app.")


def inr_digits(n: int) -> str:
    """1000 -> "1,000", 125000 -> "1,25,000" (Indian grouping, no ₹: the message has it)."""
    s = str(abs(int(n)))
    if len(s) > 3:
        head, tail = s[:-3], s[-3:]
        head = ",".join([head[max(0, i - 2):i] for i in range(len(head), 0, -2)][::-1])
        s = f"{head},{tail}"
    return ("-" if n < 0 else "") + s


def day_text(d: date | None) -> str:
    return f"{d.day} {d:%b %Y}" if d else ""


def render(body: str, values: dict) -> str:
    def one(m):
        v = values.get(m.group(1))
        return "" if v is None else str(v)
    return _WORD.sub(one, body)


def wa_phone(raw: str | None) -> str | None:
    """A 10-digit Indian mobile from what is stored: spaces, dashes, +91, 0091, 91 and a leading 0 removed.
    None when it can't be a mobile number. Stored numbers are never changed."""
    d = re.sub(r"\D", "", raw or "")
    for prefix in ("0091", "91", "0"):
        if len(d) > 10 and d.startswith(prefix):
            d = d[len(prefix):]
    return d if re.fullmatch(r"[6-9]\d{9}", d) else None


def links(phone: str, text: str) -> dict:
    q = urlquote(text, safe="")
    return {"app": f"https://wa.me/91{phone}?text={q}", "web": f"https://web.whatsapp.com/send?phone=91{phone}&text={q}"}


def parse_days(s: str | None) -> list[int]:
    return [int(x) for x in (s or "").split(",") if x.strip().isdigit()]


def due_point(end: date | None, today: date, before: list[int], after: list[int]) -> date | None:
    """The latest reminder day on or before today, if it is at most CATCH_UP days old."""
    if end is None:
        return None
    days = [end - timedelta(days=d) for d in before] + [end + timedelta(days=d) for d in after]
    ok = [d for d in days if today - timedelta(days=CATCH_UP) <= d <= today]
    return max(ok, default=None)


def is_due(end: date | None, last: datetime | None, gym: GymSettings, today: date | None = None) -> bool:
    t = today or today_local()
    p = due_point(end, t, parse_days(gym.remind_before), parse_days(gym.remind_after))
    return p is not None and (last is None or to_local(last).date() < p)


def last_reminders(db: Session, member_ids=None) -> dict[int, datetime]:
    """When each member was last reminded (a skipped message doesn't count). One query."""
    q = select(MessageLog.member_id, func.max(MessageLog.opened_at)).where(
        MessageLog.kind.in_(REMINDERS), MessageLog.status != "skipped").group_by(MessageLog.member_id)
    if member_ids is not None:
        q = q.where(MessageLog.member_id.in_(list(member_ids)))
    return {mid: at for mid, at in db.execute(q).all()}


def load_templates(db: Session) -> dict[tuple[str, str], str]:
    out = {(k, lang): body for k, by in DEFAULTS.items() for lang, body in by.items()}
    for t in db.scalars(select(MessageTemplate)):
        out[(t.kind, t.lang)] = t.body
    return out


def auto_offers(db: Session) -> list[Offer]:
    return list(db.scalars(select(Offer).where(Offer.code.is_(None))))


def _upi_line(gym: GymSettings, price: int | None, code: str) -> str:
    pn = gym.upi_payee_name or gym.gym_name
    am = f"&am={price}.00" if price else ""
    return (f"\nPay by UPI: upi://pay?pa={urlquote(gym.upi_id, safe='@')}&pn={urlquote(pn, safe='')}"
            f"{am}&cu=INR&tn={urlquote(code, safe='')}")


def prepare(db: Session, gym: GymSettings, member: Member, kind: str, *, templates: dict, offers: list[Offer],
            payment: Payment | None = None, offer: Offer | None = None, lang: str | None = None,
            last_reminded: datetime | None = None, offer_plan=None) -> dict:
    """The text and both links for one message. Problems (a wrong mobile, no UPI ID) come back as
    `problem`, with the text still filled in when possible."""
    lang = lang if lang in LANGS else (member.msg_lang if member.msg_lang in LANGS else
                                       (gym.msg_lang if gym.msg_lang in LANGS else "en"))
    t = today_local()
    st = member_status(member, gym.expiry_alert_days)
    cur = current_membership(member, t)
    plan = cur.plan if cur else None
    values = {
        "first_name": member.user.name.split(" ")[0], "name": member.user.name, "member_code": member.code,
        "gym_name": gym.gym_name, "gym_phone": gym.phone, "timings": gym.timings, "upi_id": gym.upi_id,
        "plan": plan.name if plan else "", "end_date": day_text(st["end_date"]),
        "days_left": max(st["days_left"], 0) if st["days_left"] is not None else "",
    }
    price = None
    if plan is not None and kind in REMINDERS:
        price = quote(db, plan, member, t, auto_offers=offers).price
        values["price"] = inr_digits(price)
    if kind == "receipt" and payment is not None:
        ms = payment.membership
        values.update(receipt_no=payment.receipt_no or "", amount=inr_digits(payment.amount),
                      plan=ms.plan.name if ms else values["plan"],
                      end_date=day_text(ms.end_date) if ms and ms.end_date else values["end_date"])
    if kind == "offer" and offer is not None:
        p = offer_plan or plan
        if p is not None:
            values.update(plan=p.name, price=inr_digits(p.price),
                          offer_price=inr_digits(p.price - offer_discount(offer, p.price)))
        values["offer_name"] = offer.name
    body = templates.get((kind, lang)) or DEFAULTS[kind]["en"]
    if not settings.member_app_enabled and _APP.search(body):
        body = DEFAULTS[kind][lang]  # saved while the members' app was on; it's off now
    text = render(body, values)
    if kind == "offer" and offer is not None and offer.code:
        text += f"\nCode: {offer.code}"  # a coded offer only applies when they say the code
    if kind in REMINDERS and gym.upi_link_in_reminder and gym.upi_id:
        text += _upi_line(gym, price, member.code)
    out = {"kind": kind, "lang": lang, "member_id": member.id, "channel": "wa_link", "text": text,
           "phone": None, "links": None, "problem": None, "problem_text": None,
           "last_reminded_at": last_reminded.isoformat() if last_reminded else None}
    phone = wa_phone(member.user.phone)
    if "{upi_id}" in body and not gym.upi_id:
        out.update(problem="upi_id", problem_text="Add the gym's UPI ID in Gym details first.")
    elif phone is None:
        out.update(problem="phone", problem_text=f"The mobile number {member.user.phone} looks wrong.")
    else:
        out.update(phone=phone, links=links(phone, text))
    return out


def reminder_kind(member: Member, alert_days: int = 7) -> str:
    st = member_status(member, alert_days)
    return "reminder_expired" if st["days_left"] is not None and st["days_left"] < 0 else "reminder_before"

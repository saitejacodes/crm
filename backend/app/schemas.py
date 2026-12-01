import re
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator

PHONE = r"^[6-9]\d{9}$"
PASSWORD_MAX = 72  # bcrypt only reads 72 bytes and refuses longer input


def _clean_phone(v: str) -> str:
    v = "".join(ch for ch in str(v) if ch.isdigit())
    if len(v) == 12 and v.startswith("91"):
        v = v[2:]
    return v


def _phone(v):
    """Accepts 98765 43210, +91 98765 43210 etc.; stores 10 digits."""
    if v is None:
        return v
    v = _clean_phone(v)
    if not re.fullmatch(PHONE, v):
        raise ValueError("enter a 10-digit mobile number")
    return v


def _text(v):
    """Trim and collapse spaces; empty becomes None."""
    if v is None:
        return None
    v = " ".join(str(v).split())
    return v or None


def _name(v):
    v = " ".join(str(v).split())
    if len(v) < 2:
        raise ValueError("enter the full name")
    return v


def _utr(v):
    if v is None:
        return None
    v = str(v).strip().replace(" ", "").upper()
    if not v:
        return None
    if not v.isalnum() or not 6 <= len(v) <= 40:
        raise ValueError("UTR should be 6 to 40 letters or numbers")
    return v


class LoginIn(BaseModel):
    phone: str = Field(max_length=20)
    password: str = Field(max_length=200)

    _p = field_validator("phone")(_clean_phone)


class TokenOut(BaseModel):
    token: str
    user: "UserOut"
    expires_in: int = 3600  # seconds the access token lasts


class UserOut(BaseModel):
    id: int
    name: str
    phone: str
    email: str | None
    role: str
    is_active: bool
    member_id: int | None = None
    must_change_password: bool = False


class UserCreate(BaseModel):
    name: str = Field(max_length=120)
    phone: str
    email: str | None = Field(default=None, max_length=200)
    password: str = Field(min_length=1, max_length=PASSWORD_MAX)  # the rule: auth.password_problem
    role: Literal["staff", "trainer"]

    _p = field_validator("phone", mode="before")(_phone)
    _n = field_validator("name")(_name)
    _e = field_validator("email")(_text)


class UserUpdate(BaseModel):
    name: str | None = Field(default=None, max_length=120)
    email: str | None = Field(default=None, max_length=200)
    is_active: bool | None = None
    password: str | None = Field(default=None, min_length=1, max_length=PASSWORD_MAX)

    @field_validator("name")
    @classmethod
    def _n(cls, v):
        return None if v is None else _name(v)

    _e = field_validator("email")(_text)


class PasswordChange(BaseModel):
    old_password: str = Field(max_length=200)
    new_password: str = Field(min_length=1, max_length=PASSWORD_MAX)


class RecoveryCodeIn(BaseModel):
    password: str = Field(max_length=200)


class RecoverIn(BaseModel):
    phone: str = Field(max_length=20)
    code: str = Field(max_length=40)
    new_password: str = Field(min_length=1, max_length=PASSWORD_MAX)

    _p = field_validator("phone")(_clean_phone)


class PlanIn(BaseModel):
    """Length is calendar months (1 month = 15 Jan to 14 Feb) or, for short plans like a trial, days."""
    name: str = Field(max_length=80)
    duration_days: int | None = Field(default=None, gt=0, le=3660)
    duration_months: int | None = Field(default=None, ge=1, le=36)
    price: int = Field(ge=0, le=10_00_000)
    description: str | None = Field(default=None, max_length=300)
    is_active: bool = True

    _n = field_validator("name")(_name)
    _d = field_validator("description")(_text)

    @model_validator(mode="after")
    def _length(self):
        if self.duration_months:
            # kept roughly in step so lists still sort shortest first
            self.duration_days = 365 * (self.duration_months // 12) + 30 * (self.duration_months % 12)
        elif not self.duration_days:
            raise ValueError("set the plan length in months or days")
        return self


class PlanOut(PlanIn):
    id: int


class MemberCreate(BaseModel):
    name: str = Field(max_length=120)
    phone: str
    email: str | None = Field(default=None, max_length=200)
    password: str | None = Field(default=None, min_length=6, max_length=PASSWORD_MAX)
    gender: Literal["male", "female", "other"] | None = None
    dob: date | None = None
    address: str | None = Field(default=None, max_length=300)
    emergency_contact: str | None = Field(default=None, max_length=100)
    joined_on: date | None = None
    trainer_id: int | None = None
    notes: str | None = Field(default=None, max_length=2000)
    # optional: start a plan right away (paid at the desk)
    plan_id: int | None = None
    payment_method: Literal["cash", "upi"] | None = None
    utr: str | None = None

    _p = field_validator("phone", mode="before")(_phone)
    _n = field_validator("name")(_name)
    _t = field_validator("email", "address", "emergency_contact")(_text)
    _u = field_validator("utr", mode="before")(_utr)


class MemberUpdate(BaseModel):
    name: str | None = Field(default=None, max_length=120)
    phone: str | None = None
    email: str | None = Field(default=None, max_length=200)
    gender: Literal["male", "female", "other"] | None = None
    dob: date | None = None
    address: str | None = Field(default=None, max_length=300)
    emergency_contact: str | None = Field(default=None, max_length=100)
    trainer_id: int | None = None
    notes: str | None = Field(default=None, max_length=2000)
    is_active: bool | None = None
    password: str | None = Field(default=None, min_length=6, max_length=PASSWORD_MAX)
    msg_lang: Literal["en", "te", "hi"] | None = None  # WhatsApp language; null = the gym's

    _p = field_validator("phone", mode="before")(_phone)
    _t = field_validator("email", "address", "emergency_contact")(_text)

    @field_validator("name")
    @classmethod
    def _n(cls, v):
        return None if v is None else _name(v)

    @field_validator("password", mode="before")
    @classmethod
    def _pw(cls, v):
        return v or None  # empty box = keep the current password


class MembershipOut(BaseModel):
    id: int
    plan_id: int
    plan_name: str
    start_date: date | None
    end_date: date | None
    amount: int
    list_price: int | None
    discount: int
    discount_note: str | None
    status: str
    created_at: datetime | None
    source: str = "app"  # app | import | adjustment


class MemberOut(BaseModel):
    id: int
    user_id: int
    code: str
    name: str
    phone: str
    email: str | None
    gender: str | None
    dob: date | None
    address: str | None
    emergency_contact: str | None
    joined_on: date
    trainer_id: int | None
    trainer_name: str | None
    notes: str | None
    is_active: bool
    device_enabled: bool | None = None
    device_pin: str | None = None
    source: str = "desk"
    has_fingerprint: bool = False
    admission_done: bool = False
    status: str
    end_date: date | None
    days_left: int | None
    plan: str | None
    msg_lang: str | None = None


class PaymentOut(BaseModel):
    id: int
    member_id: int
    member_name: str
    member_code: str
    amount: int
    method: str
    utr: str | None
    status: str
    note: str | None
    receipt_no: str | None
    plan_name: str | None
    list_price: int | None = None
    discount: int = 0
    discount_note: str | None = None
    created_at: datetime | None
    verified_at: datetime | None
    source: str = "desk"
    period_start: date | None = None
    period_end: date | None = None
    can_void: bool = False
    void_reason: str | None = None
    voided_at: datetime | None = None


class DeskPaymentIn(BaseModel):
    """Staff records a payment received at the desk (verified immediately).
    Offers apply automatically; `code` adds a coupon offer.
    `amount` (a custom price) is owner-only, with `discount_reason`."""
    plan_id: int
    method: Literal["cash", "upi"]
    utr: str | None = None
    code: str | None = Field(default=None, max_length=30)
    amount: int | None = Field(default=None, ge=0)
    discount_reason: str | None = Field(default=None, max_length=120)
    note: str | None = Field(default=None, max_length=300)
    from_old_end: bool = False  # owner only: a lapsed member's plan counts from their old end date

    _u = field_validator("utr", mode="before")(_utr)
    _t = field_validator("discount_reason", "note")(_text)

    @model_validator(mode="after")
    def _custom_needs_reason(self):
        if self.amount is not None and len((self.discount_reason or "").strip()) < 3:
            raise ValueError("write why you are giving a different price (at least 3 letters)")
        return self


class VoidIn(BaseModel):
    reason: str = Field(max_length=200)

    @field_validator("reason")
    @classmethod
    def _r(cls, v):
        v = _text(v)
        if len(v or "") < 3:
            raise ValueError("write why (at least 3 letters)")
        return v


class PaymentSummaryOut(BaseModel):
    total: int
    upi: int
    cash: int
    discounts: int
    count: int
    cash_today: int


class ReceiptOut(BaseModel):
    receipt_no: str
    status: str
    gym_name: str
    gym_address: str | None
    gym_phone: str | None
    member_name: str
    member_code: str
    plan_name: str | None
    period_start: date | None
    period_end: date | None
    list_price: int | None
    discount: int
    offer_name: str | None
    custom_reason: str | None
    amount: int
    method: str
    utr: str | None
    paid_at: datetime | None
    void_reason: str | None


class UpiSubmitIn(BaseModel):
    """Member says they paid via UPI QR and gives the UTR / reference no."""
    plan_id: int
    utr: str = Field(min_length=6, max_length=40)
    code: str | None = Field(default=None, max_length=30)

    @field_validator("utr")
    @classmethod
    def _u(cls, v: str) -> str:
        v = v.strip().replace(" ", "")
        if not v.isalnum():
            raise ValueError("UTR should be letters/numbers only")
        return v.upper()


class RejectIn(BaseModel):
    note: str | None = Field(default=None, max_length=300)


class AttendanceOut(BaseModel):
    id: int
    member_id: int
    member_name: str
    member_code: str
    day: date
    check_in_at: datetime
    method: str


class WorkoutIn(BaseModel):
    workout: str = Field(default="", max_length=10_000)
    diet: str = Field(default="", max_length=10_000)


class WorkoutOut(WorkoutIn):
    member_id: int
    trainer_id: int | None
    trainer_name: str | None
    updated_at: datetime | None


class GymSettingsIn(BaseModel):
    gym_name: str = Field(min_length=2, max_length=120)
    upi_id: str = Field(default="", max_length=100)
    upi_payee_name: str = Field(default="", max_length=120)
    phone: str = Field(default="", max_length=20)
    address: str = Field(default="", max_length=300)
    timings: str = Field(default="", max_length=200)
    expiry_alert_days: int = Field(default=7, ge=1, le=60)

    @field_validator("upi_id")
    @classmethod
    def _upi(cls, v: str) -> str:
        v = v.strip()
        if v and "@" not in v:
            raise ValueError("UPI ID looks wrong (should be like name@bank)")
        return v


class GymSettingsOut(GymSettingsIn):
    pass


class CheckinIn(BaseModel):
    token: str = Field(max_length=64)


class OfferIn(BaseModel):
    name: str = Field(min_length=2, max_length=80)
    kind: Literal["percent", "flat"]
    value: int = Field(gt=0)
    starts_on: date
    ends_on: date
    plan_ids: list[int] = []
    code: str | None = Field(default=None, max_length=30)
    new_members_only: bool = False
    is_active: bool = True

    @field_validator("code")
    @classmethod
    def _code(cls, v):
        if not v or not v.strip():
            return None
        v = v.strip().upper()
        if not v.replace("-", "").isalnum():
            raise ValueError("Use only letters, numbers and dashes")
        return v

    @model_validator(mode="after")
    def _check(self):
        if self.ends_on < self.starts_on:
            raise ValueError("End date is before the start date")
        if self.kind == "percent" and self.value > 90:
            raise ValueError("Percentage discount can be at most 90%")
        return self


class OfferOut(BaseModel):
    id: int
    name: str
    kind: str
    value: int
    starts_on: date
    ends_on: date
    plan_ids: list[int]
    code: str | None
    new_members_only: bool
    is_active: bool
    state: str  # running | upcoming | ended | paused
    times_used: int


class QuoteOut(BaseModel):
    plan_id: int
    plan_name: str
    duration_days: int
    duration_months: int | None = None
    start_date: date | None = None  # when the period would run, worked out on the server
    end_date: date | None = None
    list_price: int
    discount: int
    price: int
    offer_name: str | None


class DeviceIn(BaseModel):
    serial: str = Field(min_length=3, max_length=40, pattern=r"^\s*[A-Za-z0-9_-]+\s*$")
    name: str = Field(default="Entrance", min_length=1, max_length=80)


class DeviceOut(BaseModel):
    id: int
    serial: str
    name: str
    is_active: bool
    last_seen: datetime | None
    online: bool
    pending_commands: int
    users_on_machine: int = 0
    with_fingerprint: int = 0
    linked: int = 0
    unlinked: int = 0


class MemberRef(BaseModel):
    id: int
    code: str
    name: str


class DeviceUserOut(BaseModel):
    id: int
    device_id: int
    pin: str
    name: str | None
    privilege: int
    has_fingerprint: bool
    template_count: int
    last_seen_at: datetime | None
    ignored: bool
    member: MemberRef | None


TokenOut.model_rebuild()


# ---------- QR join form (public) and the owner's approval ----------

def _no_tags(values: dict) -> dict:
    for k, v in values.items():
        if isinstance(v, str) and ("<" in v or ">" in v):
            raise ValueError(f"Please remove < and > from {k.replace('_', ' ')}")
    return values


def _age_ok(v: date | None) -> date | None:
    if v is None:
        return v
    from .services import today_local  # gym date, not the server's
    age = (today_local() - v).days // 365
    if not 8 <= age <= 100:
        raise ValueError("check the date of birth")
    return v


class JoinFields(BaseModel):
    """What the visitor fills in. The owner may correct any of it before approving."""
    name: str = Field(min_length=2, max_length=80)
    phone: str
    gender: Literal["male", "female"]
    dob: date | None = None
    guardian_name: str | None = Field(default=None, max_length=80)
    address: str | None = Field(default=None, max_length=300)
    height_cm: int | None = Field(default=None, ge=80, le=250)
    weight_kg: int | None = Field(default=None, ge=20, le=250)
    qualification: str | None = Field(default=None, max_length=80)
    purpose: str | None = Field(default=None, max_length=120)
    preferred_timings: Literal["Morning", "Evening"] | None = None
    emergency_contact_name: str | None = Field(default=None, max_length=80)
    emergency_contact_phone: str | None = None
    preferred_plan_id: int | None = None
    utr: str | None = None
    health_note: str | None = Field(default=None, max_length=300)

    _p = field_validator("phone", mode="before")(_phone)
    _ep = field_validator("emergency_contact_phone", mode="before")(lambda v: _phone(v) if v not in (None, "") else None)
    _n = field_validator("name")(_name)
    _t = field_validator("guardian_name", "address", "qualification", "purpose", "emergency_contact_name",
                         "health_note", mode="before")(_text)
    _d = field_validator("dob")(_age_ok)

    @field_validator("utr", mode="before")
    @classmethod
    def _utr_join(cls, v):
        if v is None or not str(v).strip():
            return None
        v = str(v).strip().replace(" ", "").upper()
        if not re.fullmatch(r"[A-Z0-9]{6,30}", v):
            raise ValueError("transaction ID should be 6 to 30 letters or numbers")
        return v

    @model_validator(mode="before")
    @classmethod
    def _tags(cls, values):
        return _no_tags(values) if isinstance(values, dict) else values


class JoinSubmitIn(JoinFields):
    agree: bool
    signed_name: str = Field(min_length=2, max_length=80)
    terms_version: int
    edit_key: str | None = Field(default=None, max_length=64)  # given back after the first send

    _s = field_validator("signed_name")(_name)

    @field_validator("agree")
    @classmethod
    def _agree(cls, v: bool) -> bool:
        if not v:
            raise ValueError("please accept the terms and conditions")
        return v


class JoinFieldsPatch(JoinFields):
    """Owner's corrections: every field optional."""
    name: str | None = Field(default=None, min_length=2, max_length=80)
    phone: str | None = None
    gender: Literal["male", "female"] | None = None

    _n = field_validator("name")(lambda v: _name(v) if v is not None else v)


class JoinApproveIn(BaseModel):
    plan_id: int
    method: Literal["upi", "cash"]
    utr: str | None = None
    start_date: date | None = None
    renew_member_id: int | None = None
    fields: JoinFieldsPatch | None = None
    custom_amount: int | None = Field(default=None, ge=0)
    reason: str | None = Field(default=None, max_length=120)
    edits: int | None = None  # the version of the details the owner looked at

    _u = field_validator("utr", mode="before")(_utr)
    _r = field_validator("reason")(_text)

    @model_validator(mode="after")
    def _custom_needs_reason(self):
        if self.custom_amount is not None and len((self.reason or "").strip()) < 3:
            raise ValueError("write why you are giving a different price (at least 3 letters)")
        return self


class JoinRejectIn(BaseModel):
    reason: str = Field(min_length=2, max_length=200)
    _r = field_validator("reason")(_name)


class TermsIn(BaseModel):
    text: str = Field(min_length=20, max_length=10_000)


class AdmissionOut(BaseModel):
    member_id: int
    code: str
    name: str
    phone: str
    guardian_name: str | None
    dob: date | None
    qualification: str | None
    purpose: str | None
    preferred_timings: str | None
    address: str | None
    gender: str | None
    height_cm: int | None
    weight_kg: int | None
    photo: str | None
    signature: str | None
    joined_on: date
    terms_accepted_at: datetime | None
    signed_name: str | None = None
    emergency_contact: str | None = None
    health_note: str | None = None


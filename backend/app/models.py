from datetime import date, datetime, timezone

from sqlalchemy import false as sa_false
from sqlalchemy import (
    JSON, Boolean, Date, DateTime, ForeignKey, Index, Integer, String, Text, TypeDecorator, UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


class UTCDateTime(TypeDecorator):
    """A moment in time, always stored as UTC and always read back timezone-aware.
    Postgres keeps it as timestamptz; SQLite (tests, local dev) has no time zones, so it stores the UTC
    wall-clock. A naive datetime is refused, so local and UTC times can never be mixed by accident."""
    impl = DateTime(timezone=True)
    cache_ok = True

    def process_bind_param(self, value, dialect):
        if value is None:
            return None
        if value.tzinfo is None:
            raise ValueError("naive datetime: use models.now_utc() or attach a time zone")
        value = value.astimezone(timezone.utc)
        return value.replace(tzinfo=None) if dialect.name == "sqlite" else value

    def process_result_value(self, value, dialect):
        if value is None:
            return None
        return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)

ROLES = ("owner", "staff", "trainer", "member")


class User(Base):
    __tablename__ = "users"
    # Logins (owner/staff/trainer) need a unique phone; members may share one (families).
    __table_args__ = (Index("uq_users_login_phone", "phone", unique=True,
                            sqlite_where=text("role != 'member'"), postgresql_where=text("role != 'member'")),)
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    phone: Mapped[str] = mapped_column(String(15), index=True)
    email: Mapped[str | None] = mapped_column(String(200), nullable=True)
    password_hash: Mapped[str] = mapped_column(String(200))
    role: Mapped[str] = mapped_column(String(20), index=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=now_utc)
    # raised whenever every sign-in must end (password changed, account switched off)
    token_version: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    # the owner's one-time recovery code (bcrypt of the code; never the code itself)
    recovery_code_hash: Mapped[str | None] = mapped_column(String(200), nullable=True)
    recovery_code_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)

    member: Mapped["Member | None"] = relationship(
        back_populates="user", foreign_keys="Member.user_id", uselist=False
    )


class Member(Base):
    __tablename__ = "members"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), unique=True)
    code: Mapped[str] = mapped_column(String(20), unique=True, index=True)
    gender: Mapped[str | None] = mapped_column(String(10), nullable=True)
    dob: Mapped[date | None] = mapped_column(Date, nullable=True)
    address: Mapped[str | None] = mapped_column(String(300), nullable=True)
    emergency_contact: Mapped[str | None] = mapped_column(String(100), nullable=True)
    joined_on: Mapped[date] = mapped_column(Date)
    trainer_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    # admission form (filled by the member on their phone after scanning the join QR)
    guardian_name: Mapped[str | None] = mapped_column(String(120), nullable=True)
    qualification: Mapped[str | None] = mapped_column(String(120), nullable=True)
    purpose: Mapped[str | None] = mapped_column(String(200), nullable=True)
    preferred_timings: Mapped[str | None] = mapped_column(String(60), nullable=True)
    height_cm: Mapped[int | None] = mapped_column(Integer, nullable=True)
    weight_kg: Mapped[int | None] = mapped_column(Integer, nullable=True)
    photo: Mapped[str | None] = mapped_column(Text, nullable=True)  # small JPEG data URL, optional
    signature: Mapped[str | None] = mapped_column(Text, nullable=True)  # PNG data URL drawn by finger
    terms_accepted_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    # is the member currently allowed on the fingerprint machine(s)? None = never pushed
    device_enabled: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    # the member's user ID on the BioMax machine (existing members keep the ID they already have)
    device_pin: Mapped[str | None] = mapped_column(String(20), nullable=True, unique=True, index=True)
    source: Mapped[str] = mapped_column(String(10), default="desk", server_default="desk")  # import | qr_join | desk
    imported_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    health_note: Mapped[str | None] = mapped_column(Text, nullable=True)  # private: owner only
    msg_lang: Mapped[str | None] = mapped_column(String(2), nullable=True)  # WhatsApp language; empty = the gym's
    signed_name: Mapped[str | None] = mapped_column(String(80), nullable=True)  # typed as the signature
    terms_version_id: Mapped[int | None] = mapped_column(ForeignKey("terms_versions.id"), nullable=True)

    user: Mapped[User] = relationship(back_populates="member", foreign_keys=[user_id])
    trainer: Mapped[User | None] = relationship(foreign_keys=[trainer_id])
    memberships: Mapped[list["Membership"]] = relationship(
        back_populates="member", order_by="Membership.end_date.desc()"
    )
    templates: Mapped[list["FingerTemplate"]] = relationship(order_by="FingerTemplate.fid")


class Plan(Base):
    __tablename__ = "plans"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(80))
    duration_days: Mapped[int] = mapped_column(Integer)
    # when set, the plan runs in calendar months (15 Jan -> 14 Feb) and duration_days is only for sorting
    duration_months: Mapped[int | None] = mapped_column(Integer, nullable=True)
    price: Mapped[int] = mapped_column(Integer)  # rupees
    description: Mapped[str | None] = mapped_column(String(300), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class Membership(Base):
    """One paid period. status: pending (awaiting payment verification), active, cancelled."""
    __tablename__ = "memberships"
    __table_args__ = (Index("ix_memberships_member_status_end", "member_id", "status", "end_date"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    member_id: Mapped[int] = mapped_column(ForeignKey("members.id"), index=True)
    plan_id: Mapped[int] = mapped_column(ForeignKey("plans.id"))
    start_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    end_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    amount: Mapped[int] = mapped_column(Integer)
    list_price: Mapped[int | None] = mapped_column(Integer, nullable=True)
    discount: Mapped[int] = mapped_column(Integer, default=0)
    offer_id: Mapped[int | None] = mapped_column(ForeignKey("offers.id"), nullable=True)
    discount_note: Mapped[str | None] = mapped_column(String(120), nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="pending")
    # app = paid in the app; import = paid-till copied from the paper register (₹0, not revenue);
    # adjustment = owner changed the end date
    source: Mapped[str] = mapped_column(String(12), default="app", server_default="app")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=now_utc)

    member: Mapped[Member] = relationship(back_populates="memberships")
    plan: Mapped[Plan] = relationship()


class Payment(Base):
    """status: pending (member submitted UTR), verified, rejected, void (recorded by mistake; never deleted).
    method: upi | cash. source: desk | join (QR form) | member_upi (member paid in the app)."""
    __tablename__ = "payments"
    id: Mapped[int] = mapped_column(primary_key=True)
    member_id: Mapped[int] = mapped_column(ForeignKey("members.id"), index=True)
    membership_id: Mapped[int | None] = mapped_column(ForeignKey("memberships.id"), nullable=True)
    amount: Mapped[int] = mapped_column(Integer)
    method: Mapped[str] = mapped_column(String(10))
    utr: Mapped[str | None] = mapped_column(String(40), nullable=True, unique=True)
    status: Mapped[str] = mapped_column(String(20), default="pending", index=True)
    note: Mapped[str | None] = mapped_column(String(300), nullable=True)
    receipt_no: Mapped[str | None] = mapped_column(String(30), nullable=True, unique=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=now_utc)
    verified_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    verified_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True, index=True)
    source: Mapped[str] = mapped_column(String(10), default="desk", server_default="desk")
    voided_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    voided_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", name="fk_payments_voided_by_users"), nullable=True)
    void_reason: Mapped[str | None] = mapped_column(String(200), nullable=True)

    member: Mapped[Member] = relationship()
    membership: Mapped[Membership | None] = relationship()
    recorded_by: Mapped["User | None"] = relationship(foreign_keys=[verified_by])


class Attendance(Base):
    __tablename__ = "attendance"
    __table_args__ = (UniqueConstraint("member_id", "day", name="uq_attendance_member_day"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    member_id: Mapped[int] = mapped_column(ForeignKey("members.id"), index=True)
    day: Mapped[date] = mapped_column(Date, index=True)
    check_in_at: Mapped[datetime] = mapped_column(UTCDateTime)
    method: Mapped[str] = mapped_column(String(10))  # qr | manual | finger

    member: Mapped[Member] = relationship()


class WorkoutPlan(Base):
    __tablename__ = "workout_plans"
    id: Mapped[int] = mapped_column(primary_key=True)
    member_id: Mapped[int] = mapped_column(ForeignKey("members.id"), unique=True)
    trainer_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    workout: Mapped[str] = mapped_column(Text, default="")
    diet: Mapped[str] = mapped_column(Text, default="")
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=now_utc, onupdate=now_utc)


class GymSettings(Base):
    __tablename__ = "gym_settings"
    id: Mapped[int] = mapped_column(primary_key=True)
    gym_name: Mapped[str] = mapped_column(String(120), default="My Gym")
    upi_id: Mapped[str] = mapped_column(String(100), default="")
    upi_payee_name: Mapped[str] = mapped_column(String(120), default="")
    phone: Mapped[str] = mapped_column(String(20), default="")
    address: Mapped[str] = mapped_column(String(300), default="")
    timings: Mapped[str] = mapped_column(String(200), default="")
    expiry_alert_days: Mapped[int] = mapped_column(Integer, default=7)
    checkin_secret: Mapped[str] = mapped_column(String(64))
    # off = only read the machine; add_only = add/update, never delete; full = also remove expired
    device_sync_mode: Mapped[str] = mapped_column(String(10), default="off", server_default="off")
    # WhatsApp: the language messages use, which days to remind on, and an optional tap-to-pay UPI line
    msg_lang: Mapped[str] = mapped_column(String(2), default="en", server_default="en")
    remind_before: Mapped[str] = mapped_column(String(40), default="7,3,1", server_default="7,3,1")
    remind_after: Mapped[str] = mapped_column(String(40), default="1,3,7", server_default="1,3,7")
    upi_link_in_reminder: Mapped[bool] = mapped_column(Boolean, default=False, server_default=sa_false())


class Offer(Base):
    """Owner-created discount, e.g. Diwali / New Year / gym anniversary.
    kind: percent | flat. plan_ids: comma list, empty = all plans.
    code: empty = applied automatically during the dates; else member/desk must enter it."""
    __tablename__ = "offers"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(80))
    kind: Mapped[str] = mapped_column(String(10))
    value: Mapped[int] = mapped_column(Integer)
    starts_on: Mapped[date] = mapped_column(Date)
    ends_on: Mapped[date] = mapped_column(Date)
    plan_ids: Mapped[str] = mapped_column(String(200), default="")
    code: Mapped[str | None] = mapped_column(String(30), nullable=True, unique=True)
    new_members_only: Mapped[bool] = mapped_column(Boolean, default=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=now_utc)


class Device(Base):
    """Fingerprint terminal talking ADMS / push protocol to /iclock/*."""
    __tablename__ = "devices"
    id: Mapped[int] = mapped_column(primary_key=True)
    serial: Mapped[str] = mapped_column(String(40), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(80), default="Entrance")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    last_seen: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    attlog_stamp: Mapped[str] = mapped_column(String(20), default="0")
    operlog_stamp: Mapped[str] = mapped_column(String(20), default="0")
    last_sweep: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)


class DeviceCommand(Base):
    """status: pending -> sent -> done | failed"""
    __tablename__ = "device_commands"
    id: Mapped[int] = mapped_column(primary_key=True)
    device_id: Mapped[int] = mapped_column(ForeignKey("devices.id"), index=True)
    member_id: Mapped[int | None] = mapped_column(ForeignKey("members.id"), nullable=True)
    command: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(10), default="pending", index=True)
    return_code: Mapped[str | None] = mapped_column(String(20), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=now_utc)
    sent_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    attempts: Mapped[int] = mapped_column(Integer, default=0, server_default="0")  # times sent to the machine


class IclockLog(Base):
    """What a machine sent and what we answered, kept 7 days while ICLOCK_DEBUG is on (fingerprints blanked)."""
    __tablename__ = "iclock_log"
    id: Mapped[int] = mapped_column(primary_key=True)
    at: Mapped[datetime] = mapped_column(UTCDateTime, default=now_utc, index=True)
    serial: Mapped[str] = mapped_column(String(40))
    method: Mapped[str] = mapped_column(String(8))
    path: Mapped[str] = mapped_column(String(40))
    query: Mapped[str] = mapped_column(String(400))
    body: Mapped[str] = mapped_column(Text, default="")
    reply: Mapped[str] = mapped_column(Text, default="")


class FingerTemplate(Base):
    """Backup of a member's enrolled fingerprint so it can be restored after renewal."""
    __tablename__ = "finger_templates"
    __table_args__ = (UniqueConstraint("member_id", "fid", name="uq_template_member_fid"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    member_id: Mapped[int] = mapped_column(ForeignKey("members.id"), index=True)
    fid: Mapped[int] = mapped_column(Integer)
    kind: Mapped[str] = mapped_column(String(10), default="FP")  # FP (FINGERTMP) | BIODATA
    raw: Mapped[str] = mapped_column(Text)  # tab-separated key=value body as the device sent it


class Punch(Base):
    """Every fingerprint punch. result: ok | expired | unknown | disabled"""
    __tablename__ = "punches"
    __table_args__ = (Index("ix_punches_device_pin_at", "device_id", "pin", "punched_at"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    device_id: Mapped[int] = mapped_column(ForeignKey("devices.id"))
    pin: Mapped[str] = mapped_column(String(20))
    member_id: Mapped[int | None] = mapped_column(ForeignKey("members.id"), nullable=True)
    punched_at: Mapped[datetime] = mapped_column(UTCDateTime, index=True)
    result: Mapped[str] = mapped_column(String(10))


class Counter(Base):
    """Gap-free number sequences (receipts per financial year, member codes). See services.next_number."""
    __tablename__ = "counters"
    name: Mapped[str] = mapped_column(String(40), primary_key=True)
    value: Mapped[int] = mapped_column(Integer, default=0)


class DeviceUser(Base):
    """Our copy of who is on the machine (read from it), linked to a member when we know who it is."""
    __tablename__ = "device_users"
    __table_args__ = (UniqueConstraint("device_id", "pin", name="uq_device_user_pin"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    device_id: Mapped[int] = mapped_column(ForeignKey("devices.id"), index=True)
    pin: Mapped[str] = mapped_column(String(20))
    name: Mapped[str | None] = mapped_column(String(120), nullable=True)
    privilege: Mapped[int] = mapped_column(Integer, default=0)
    has_fingerprint: Mapped[bool] = mapped_column(Boolean, default=False)
    template_count: Mapped[int] = mapped_column(Integer, default=0)
    raw: Mapped[str | None] = mapped_column(Text, nullable=True)  # JSON: {"user": "...", "templates": {"FP:6": "..."}}
    last_seen_at: Mapped[datetime] = mapped_column(UTCDateTime, default=now_utc)
    member_id: Mapped[int | None] = mapped_column(ForeignKey("members.id"), nullable=True, index=True)
    ignored: Mapped[bool] = mapped_column(Boolean, default=False)  # owner said: staff / old member, leave alone


class AuditLog(Base):
    """Who changed what, and why. Written for money, dates, machine and settings changes."""
    __tablename__ = "audit_log"
    id: Mapped[int] = mapped_column(primary_key=True)
    at: Mapped[datetime] = mapped_column(UTCDateTime, default=now_utc, index=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    action: Mapped[str] = mapped_column(String(40))
    entity: Mapped[str] = mapped_column(String(40))
    entity_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    before: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    after: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    reason: Mapped[str | None] = mapped_column(String(300), nullable=True)


class TermsVersion(Base):
    """The gym's rules. Every change is a new row, so we always know which text a member agreed to."""
    __tablename__ = "terms_versions"
    id: Mapped[int] = mapped_column(primary_key=True)
    text: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=now_utc)
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)


JOIN_STATUSES = ("open", "submitted", "approved", "rejected", "cancelled")  # "expired" is worked out, never stored


class JoinRequest(Base):
    """One QR shown by the owner. The visitor fills it in on their phone; nothing becomes a member until the
    owner approves. Only the token's hash is stored."""
    __tablename__ = "join_requests"
    id: Mapped[int] = mapped_column(primary_key=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=now_utc)
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime)
    status: Mapped[str] = mapped_column(String(12), default="open", index=True)
    opened_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)  # the visitor first opened the form
    edit_key_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)  # only the first sender may edit
    edits: Mapped[int] = mapped_column(Integer, default=0)  # bumped on every send; approve checks the owner saw the latest
    name: Mapped[str | None] = mapped_column(String(80), nullable=True)
    phone: Mapped[str | None] = mapped_column(String(15), nullable=True, index=True)
    gender: Mapped[str | None] = mapped_column(String(10), nullable=True)
    dob: Mapped[date | None] = mapped_column(Date, nullable=True)
    guardian_name: Mapped[str | None] = mapped_column(String(80), nullable=True)
    address: Mapped[str | None] = mapped_column(String(300), nullable=True)
    height_cm: Mapped[int | None] = mapped_column(Integer, nullable=True)
    weight_kg: Mapped[int | None] = mapped_column(Integer, nullable=True)
    qualification: Mapped[str | None] = mapped_column(String(80), nullable=True)
    purpose: Mapped[str | None] = mapped_column(String(120), nullable=True)
    preferred_timings: Mapped[str | None] = mapped_column(String(40), nullable=True)
    emergency_contact_name: Mapped[str | None] = mapped_column(String(80), nullable=True)
    emergency_contact_phone: Mapped[str | None] = mapped_column(String(15), nullable=True)
    preferred_plan_id: Mapped[int | None] = mapped_column(ForeignKey("plans.id"), nullable=True)
    utr: Mapped[str | None] = mapped_column(String(30), nullable=True)
    notes: Mapped[str | None] = mapped_column(String(300), nullable=True)
    health_note: Mapped[str | None] = mapped_column(String(300), nullable=True)
    signed_name: Mapped[str | None] = mapped_column(String(80), nullable=True)
    terms_version_id: Mapped[int | None] = mapped_column(ForeignKey("terms_versions.id"), nullable=True)
    terms_accepted_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    submitted_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    decided_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    decided_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    member_id: Mapped[int | None] = mapped_column(ForeignKey("members.id"), nullable=True)
    reject_reason: Mapped[str | None] = mapped_column(String(200), nullable=True)
    client_ip: Mapped[str | None] = mapped_column(String(45), nullable=True)
    user_agent: Mapped[str | None] = mapped_column(String(200), nullable=True)

    preferred_plan: Mapped["Plan | None"] = relationship(foreign_keys=[preferred_plan_id])


class MessageTemplate(Base):
    """The owner's own wording for one WhatsApp message in one language. The defaults live in code."""
    __tablename__ = "message_templates"
    __table_args__ = (UniqueConstraint("kind", "lang", name="uq_message_template_kind_lang"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(20))
    lang: Mapped[str] = mapped_column(String(2))
    body: Mapped[str] = mapped_column(Text)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=now_utc)
    updated_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)


class MessageLog(Base):
    """A WhatsApp message the desk opened for a member. status: opened (WhatsApp opened with the text),
    sent (they said they pressed send), skipped (they said they didn't). kind: reminder_before |
    reminder_expired | welcome | receipt | offer. channel: wa_link today; an API sender later."""
    __tablename__ = "message_log"
    __table_args__ = (Index("ix_message_log_member_kind_at", "member_id", "kind", "opened_at"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    member_id: Mapped[int] = mapped_column(ForeignKey("members.id"))
    kind: Mapped[str] = mapped_column(String(20))
    lang: Mapped[str] = mapped_column(String(2))
    channel: Mapped[str] = mapped_column(String(10), default="wa_link", server_default="wa_link")
    status: Mapped[str] = mapped_column(String(10), default="opened", server_default="opened")
    text: Mapped[str] = mapped_column(Text)
    sent_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    opened_at: Mapped[datetime] = mapped_column(UTCDateTime)
    outcome_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    payment_id: Mapped[int | None] = mapped_column(ForeignKey("payments.id"), nullable=True)
    offer_id: Mapped[int | None] = mapped_column(ForeignKey("offers.id"), nullable=True)

    payment: Mapped["Payment | None"] = relationship()
    offer: Mapped["Offer | None"] = relationship()


class AuthSession(Base):
    """One signed-in phone or computer. The browser holds the refresh secret in an HttpOnly cookie; we keep
    only its sha256. Each refresh swaps the secret (prev_hash keeps the last one for a 60-second grace)."""
    __tablename__ = "auth_sessions"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    refresh_hash: Mapped[str] = mapped_column(String(64), unique=True)
    prev_hash: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    device: Mapped[str] = mapped_column(String(80))
    user_agent: Mapped[str | None] = mapped_column(String(200), nullable=True)
    ip: Mapped[str | None] = mapped_column(String(45), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime)
    last_used_at: Mapped[datetime] = mapped_column(UTCDateTime)
    rotated_at: Mapped[datetime] = mapped_column(UTCDateTime)
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime)
    revoked_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    revoke_reason: Mapped[str | None] = mapped_column(String(30), nullable=True)


class RateHit(Base):
    """One failed sign-in or one open of the joining form, for the rate limits. Kept 24 hours."""
    __tablename__ = "rate_hits"
    __table_args__ = (Index("ix_rate_hits_bucket_key_at", "bucket", "key", "at"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    bucket: Mapped[str] = mapped_column(String(20))
    key: Mapped[str] = mapped_column(String(80))
    at: Mapped[datetime] = mapped_column(UTCDateTime, index=True)

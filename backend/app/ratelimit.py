"""Rate limits counted in the database (table rate_hits), so they hold across restarts and several API
processes. Rows older than a day are removed as new ones are added.

check-then-add isn't atomic: a burst of parallel tries can let 1 or 2 extra through. That's accepted."""
import ipaddress
from datetime import timedelta

from fastapi import HTTPException
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from .config import settings
from .models import RateHit, now_utc


class Limiter:
    def __init__(self, bucket: str, limit: int, window_seconds: int, message: str):
        self.bucket, self.limit, self.window, self.message = bucket, limit, window_seconds, message

    def check(self, db: Session, *keys: str) -> None:
        """Raise 429 if any key is already at the limit (does not count a try)."""
        since = now_utc() - timedelta(seconds=self.window)
        for k in keys:
            n = db.scalar(select(func.count()).select_from(RateHit).where(
                RateHit.bucket == self.bucket, RateHit.key == k[:80], RateHit.at > since))
            if n >= self.limit:
                raise HTTPException(429, self.message)

    def hit(self, db: Session, *keys: str) -> None:
        """Count a try. Commits on purpose, so the count stays even when the request then fails."""
        now = now_utc()
        for k in keys:
            db.add(RateHit(bucket=self.bucket, key=k[:80], at=now))
        db.execute(delete(RateHit).where(RateHit.at < now - timedelta(days=1)))
        db.commit()

    def clear(self, db: Session, *keys: str) -> None:
        db.execute(delete(RateHit).where(RateHit.bucket == self.bucket, RateHit.key.in_([k[:80] for k in keys])))


TOO_MANY = "Too many attempts. Try again in 15 minutes."
# 5 wrong passwords for one number, or 20 from one network, in 15 minutes
login_phone = Limiter("login_phone", 5, 15 * 60, TOO_MANY)
login_ip = Limiter("login_ip", 20, 15 * 60, TOO_MANY)
recover_phone = Limiter("recover_phone", 5, 15 * 60, TOO_MANY)
# the public admission form: 10 submissions per network per 10 minutes
join_submits = Limiter("join_submit", 10, 10 * 60, "Too many forms sent from this network. Wait a few minutes and try again.")
# opening the form: 30 per network per minute (stops someone guessing links)
join_reads = Limiter("join_read", 30, 60, "Too many tries from this network. Wait a minute and try again.")


def client_ip(request) -> str:
    """The visitor's address. Behind a hosting proxy that sets a trusted header (Vercel: x-real-ip), use it;
    a header is never trusted unless TRUSTED_PROXY_HEADER names it, since anyone can send one."""
    if settings.trusted_proxy_header:
        raw = (request.headers.get(settings.trusted_proxy_header) or "").split(",")[0].strip()
        try:
            return str(ipaddress.ip_address(raw))
        except ValueError:
            pass
    return request.client.host if request.client else "unknown"

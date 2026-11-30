from contextlib import asynccontextmanager

import logging

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from .auth import hash_password
from .config import production_problems, settings
from .db import Base, SessionLocal, engine
from .models import Plan, User
from .routers import attendance, auth, dashboard, devices, join, me, members, offers, payments, plans
from .services import get_gym

DEFAULT_PLANS = [
    ("Monthly", 30, 1000), ("Quarterly", 90, 2700), ("Half-yearly", 180, 5000), ("Yearly", 365, 9000),
]


log = logging.getLogger("gym")


def init_db() -> None:
    problems = production_problems()
    if problems:
        raise RuntimeError("Refusing to start: " + "; ".join(problems))
    Base.metadata.create_all(engine)
    with SessionLocal() as db:
        get_gym(db)
        if not db.scalar(select(User).where(User.role == "owner")):
            db.add(User(name=settings.owner_name, phone=settings.owner_phone,
                        password_hash=hash_password(settings.owner_password), role="owner"))
        if not db.scalar(select(Plan).limit(1)):
            db.add_all(Plan(name=n, duration_days=d, price=p) for n, d, p in DEFAULT_PLANS)
        db.commit()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    yield


app = FastAPI(title="Gym Management API", version="1.0.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware, allow_origins=settings.cors_origins, allow_credentials=True,
    allow_methods=["*"], allow_headers=["*"],
)
for r in (auth, plans, join, members, payments, attendance, dashboard, me, offers, devices):
    app.include_router(r.router)
app.include_router(devices.iclock)


@app.exception_handler(IntegrityError)
async def integrity_error(_request: Request, exc: IntegrityError):
    """Two people saved the same thing at the same moment (same phone, UTR, ...)."""
    log.warning("integrity error: %s", exc.orig)
    return JSONResponse({"detail": "Someone else just saved this. Refresh the page and check before trying again."},
                        status_code=409)


@app.get("/api/health")
def health():
    return {"ok": True}

from contextlib import asynccontextmanager

import logging

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy.exc import IntegrityError

from .config import production_problems, settings
from .routers import (
    attendance, auth, dashboard, devices, imports, join, me, members, messages, offers, payments, plans,
)

log = logging.getLogger("gym")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    # Startup only checks settings. It never writes to the database: tables, the gym settings row,
    # the owner and the plans are made by `python -m app.manage init`.
    problems = production_problems()
    if problems:
        raise RuntimeError("Refusing to start: " + "; ".join(problems))
    yield


app = FastAPI(title="Gym Management API", version="1.0.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware, allow_origins=settings.cors_origins, allow_credentials=True,
    allow_methods=["*"], allow_headers=["*"],
)
for r in (auth, plans, join, members, payments, attendance, dashboard, me, offers, devices, imports, messages):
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

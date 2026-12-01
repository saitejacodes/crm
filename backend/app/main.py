from contextlib import asynccontextmanager

import logging

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, IntegrityError

from .config import production_problems, settings
from .db import engine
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
app.include_router(devices.cron)


@app.exception_handler(IntegrityError)
async def integrity_error(_request: Request, exc: IntegrityError):
    """Two people saved the same thing at the same moment (same phone, UTR, ...)."""
    log.warning("integrity error: %s", exc.orig)
    return JSONResponse({"detail": "Someone else just saved this. Refresh the page and check before trying again."},
                        status_code=409)


_head: list[str] = []


def _schema_head() -> tuple[str, set[str]]:
    """The newest migration in this code, and every migration it knows (read once)."""
    if not _head:
        from alembic.script import ScriptDirectory

        from .manage import alembic_config
        script = ScriptDirectory.from_config(alembic_config())
        _head.extend([script.get_current_head(), *(r.revision for r in script.walk_revisions())])
    return _head[0], set(_head[1:])


@app.get("/api/health")
def health():
    """For an uptime monitor: can the API reach the database, and has it been migrated to this code?"""
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
            try:
                version = conn.execute(text("SELECT version_num FROM alembic_version")).scalar()
            except DBAPIError:
                version = None
    except DBAPIError:
        log.error("health: the database can't be reached")
        return JSONResponse({"ok": False, "db": "down"}, status_code=503)
    head, known = _schema_head()
    if version == head:
        return {"ok": True, "db": "ok", "schema": "current"}
    if version is not None and version not in known:
        # the database is newer than this code (a rolled-back release): still fine to serve
        return {"ok": True, "db": "ok", "schema": "ahead"}
    return JSONResponse({"ok": False, "db": "ok", "schema": "behind" if version else "not_set_up"}, status_code=503)

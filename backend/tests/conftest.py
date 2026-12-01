import os
import shutil
import sys
import tempfile
from pathlib import Path

import pytest

_tmp = tempfile.mkdtemp()
_DB = f"{_tmp}/test.db"
os.environ["DATABASE_URL"] = os.environ.get("TEST_DATABASE_URL", f"sqlite:///{_DB}")
os.environ["JWT_SECRET"] = "test-secret-that-is-at-least-32-bytes-long"
os.environ["OWNER_PHONE"] = "9000000000"
os.environ["OWNER_PASSWORD"] = "ownerpass"
os.environ.pop("ENV", None)
os.environ.pop("MEMBER_APP_ENABLED", None)
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi.testclient import TestClient  # noqa: E402

from app import manage  # noqa: E402
from app.config import settings  # noqa: E402
from app.db import engine  # noqa: E402
from app.main import app  # noqa: E402

SQLITE = settings.database_url.startswith("sqlite")
_template: str | None = None


def fresh_db() -> None:
    """Every test starts from a database built by the real migrations + `manage init`.
    SQLite: built once, then copied (fast). Postgres: rebuilt each time."""
    global _template
    engine.dispose()
    if SQLITE:
        if _template is None:
            manage.init()
            engine.dispose()
            _template = f"{_tmp}/template.db"
            shutil.copy(_DB, _template)
        shutil.copy(_template, _DB)
        return
    with engine.begin() as conn:  # a clean slate (downgrade would refuse data the old schema can't hold)
        conn.exec_driver_sql("DROP SCHEMA public CASCADE; CREATE SCHEMA public")
    manage.init()


@pytest.fixture()
def client():
    fresh_db()  # rate-limit counts live in the database, so they start empty too
    with TestClient(app) as c:
        yield c


@pytest.fixture()
def member_app(monkeypatch):
    """Turns the member app on for tests of member features (it is off by default in this phase)."""
    monkeypatch.setattr(settings, "member_app_enabled", True)


def login(client, phone, password):
    r = client.post("/api/auth/login", json={"phone": phone, "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


@pytest.fixture()
def owner(client):
    return login(client, "9000000000", "ownerpass")


def set_sync_mode(mode: str) -> None:
    """Machine tests that expect adds and removals switch the app's machine sync on directly."""
    from app.db import SessionLocal
    from app.models import GymSettings
    with SessionLocal() as db:
        db.query(GymSettings).update({"device_sync_mode": mode})
        db.commit()

"""Prompt 9: Neon + Vercel settings, the protected hourly check, the health check, the public address."""
import json
import subprocess
from pathlib import Path
from types import SimpleNamespace

from sqlalchemy import pool

from app.config import Settings, production_problems, settings
from app.db import make_engine, migration_url
from app.ratelimit import client_ip

ROOT = Path(__file__).resolve().parents[2]
NEON_POOLED = "postgresql://u:p@ep-x-pooler.ap-southeast-1.aws.neon.tech/gym?sslmode=require"
NEON_DIRECT = "postgresql://u:p@ep-x.ap-southeast-1.aws.neon.tech/gym?sslmode=require"
GOOD = {"ENV": "production", "DATABASE_URL": NEON_POOLED, "DATABASE_URL_DIRECT": NEON_DIRECT,
        "JWT_SECRET": "f" * 64, "PUBLIC_BASE_URL": "https://gym.example.com"}


def problems(**over):
    return production_problems(Settings({**GOOD, **over}))


def test_neon_urls_get_the_driver_and_the_good_setup_passes():
    s = Settings(GOOD)
    assert s.database_url.startswith("postgresql+psycopg2://")
    assert Settings({"DATABASE_URL": "postgres://u@h/db"}).database_url == "postgresql+psycopg2://u@h/db"
    assert s.cors_origins == ["https://gym.example.com"]  # CORS follows PUBLIC_BASE_URL
    assert production_problems(s) == []
    assert production_problems(Settings({**GOOD, "VERCEL": "1", "TRUSTED_PROXY_HEADER": "x-real-ip"})) == []


def test_unsafe_hosting_settings_are_refused():
    assert any("PUBLIC_BASE_URL" in p for p in problems(PUBLIC_BASE_URL="http://gym.example.com"))
    assert any("sslmode" in p for p in problems(DATABASE_URL=NEON_POOLED.split("?")[0]))
    assert any("DATABASE_URL_DIRECT" in p for p in problems(DATABASE_URL_DIRECT=NEON_POOLED))  # swapped
    assert any("pooled" in p for p in problems(VERCEL="1", TRUSTED_PROXY_HEADER="x-real-ip", DATABASE_URL=NEON_DIRECT))
    assert any("TRUSTED_PROXY_HEADER" in p for p in problems(VERCEL="1"))
    assert any("DB_POOL" in p for p in problems(DB_POOL="huge"))
    assert any("PUBLIC_MACHINE_HOST" in p for p in problems(PUBLIC_MACHINE_HOST="http://iclock.gym.example.com"))
    assert any(".vercel.app" in p for p in problems(PUBLIC_MACHINE_HOST="gym.vercel.app"))
    assert not problems(PUBLIC_MACHINE_HOST="gym.vercel.app", PUBLIC_MACHINE_HTTPS="1")
    assert any("CRON_SECRET" in p for p in problems(CRON_SECRET="short"))


def test_no_pool_on_vercel_and_migrations_use_the_direct_url():
    url = "postgresql+psycopg2://u:p@localhost/x"
    assert isinstance(make_engine(url, Settings({"VERCEL": "1"})).pool, pool.NullPool)
    assert isinstance(make_engine(url, Settings({"DB_POOL": "null"})).pool, pool.NullPool)
    assert isinstance(make_engine(url, Settings({})).pool, pool.QueuePool)
    assert migration_url(Settings(GOOD)) == Settings(GOOD).database_url_direct
    assert migration_url(Settings({"DATABASE_URL": NEON_POOLED})) == Settings({"DATABASE_URL": NEON_POOLED}).database_url


def _req(headers, host="10.0.0.1"):
    return SimpleNamespace(headers=headers, client=SimpleNamespace(host=host))


def test_proxy_header_is_trusted_only_when_named(monkeypatch):
    sent = {"x-real-ip": "49.36.1.2"}
    assert client_ip(_req(sent)) == "10.0.0.1"  # anyone can send the header: ignored by default
    monkeypatch.setattr(settings, "trusted_proxy_header", "x-real-ip")
    assert client_ip(_req(sent)) == "49.36.1.2"
    assert client_ip(_req({"x-real-ip": "not-an-ip"})) == "10.0.0.1"
    assert client_ip(_req({})) == "10.0.0.1"


def test_cron_sweep_needs_the_secret(client, owner, monkeypatch):
    assert client.post("/api/cron/sweep").status_code == 404  # off without CRON_SECRET
    monkeypatch.setattr(settings, "cron_secret", "s" * 40)
    assert client.post("/api/cron/sweep").status_code == 401
    assert client.post("/api/cron/sweep", headers={"Authorization": "Bearer wrong"}).status_code == 401
    assert client.post("/api/cron/sweep", headers=owner).status_code == 401  # a sign-in isn't the secret
    r = client.post("/api/cron/sweep", headers={"Authorization": "Bearer " + "s" * 40})
    assert r.status_code == 200 and r.json()["ok"] is True


def test_health_checks_the_database_and_the_schema(client, monkeypatch):
    from sqlalchemy import create_engine, text

    from app import main
    from app.db import engine
    r = client.get("/api/health")
    assert r.status_code == 200 and r.json() == {"ok": True, "db": "ok", "schema": "current"}
    head, known = main._schema_head()
    monkeypatch.setattr(main, "_schema_head", lambda: ("9999_newer", known | {"9999_newer"}))
    r = client.get("/api/health")  # code newer than the database: the migration was skipped
    assert r.status_code == 503 and r.json()["schema"] == "behind"
    monkeypatch.setattr(main, "_schema_head", lambda: ("0001", {"0001"}))
    assert client.get("/api/health").json() == {"ok": True, "db": "ok", "schema": "ahead"}  # a rolled-back release
    monkeypatch.undo()
    with engine.begin() as conn:
        conn.execute(text("DELETE FROM alembic_version"))
    r = client.get("/api/health")
    assert r.status_code == 503 and r.json()["schema"] == "not_set_up"
    monkeypatch.setattr(main, "engine", create_engine("postgresql+psycopg2://u@127.0.0.1:1/x",
                                                       connect_args={"connect_timeout": 2}))
    r = client.get("/api/health")
    assert r.status_code == 503 and r.json() == {"ok": False, "db": "down"}


def test_a_preview_deploy_refuses_the_production_database():
    vercel = {"VERCEL": "1", "TRUSTED_PROXY_HEADER": "x-real-ip",
              "PRODUCTION_DB_HOST": "ep-x.ap-southeast-1.aws.neon.tech"}
    assert not problems(**vercel, VERCEL_ENV="production")
    assert any("Preview" in p for p in problems(**vercel, VERCEL_ENV="preview"))
    dev_branch = "postgresql://u:p@ep-dev-pooler.ap-southeast-1.aws.neon.tech/gym?sslmode=require"
    assert not problems(**vercel, VERCEL_ENV="preview", DATABASE_URL=dev_branch,
                        DATABASE_URL_DIRECT=dev_branch.replace("-pooler", ""))


def test_migrate_runs_on_the_direct_url(tmp_path, monkeypatch):
    from sqlalchemy import create_engine, inspect

    from app import manage
    direct = f"sqlite:///{tmp_path}/direct.db"
    monkeypatch.setattr(settings, "database_url_direct", direct)
    manage.migrate()
    assert "alembic_version" in inspect(create_engine(direct)).get_table_names()


def test_join_link_and_machine_address_come_from_settings(client, owner, monkeypatch):
    assert client.post("/api/join-requests", headers=owner).json()["url"] is None  # dev: the page builds it
    monkeypatch.setattr(settings, "public_base_url", "https://gym.example.com")
    r = client.post("/api/join-requests", headers=owner).json()
    assert r["url"] == "https://gym.example.com" + r["path"]

    assert client.get("/api/devices/setup", headers=owner).json()["ready"] is False
    monkeypatch.setattr(settings, "public_machine_host", "iclock.gym.example.com")
    s = client.get("/api/devices/setup", headers=owner).json()
    assert s["host"] == "iclock.gym.example.com" and s["port"] == 80 and s["https"] is False and s["ready"]


def test_vercel_files_route_api_and_machine_to_the_function():
    cfg = json.loads((ROOT / "vercel.json").read_text())
    dest = {r["source"]: r["destination"] for r in cfg["rewrites"]}
    assert dest["/api/:path*"] == dest["/iclock/:path*"] == "/api/index"
    assert cfg["regions"] == ["bom1"] and cfg["outputDirectory"] == "frontend/dist"
    assert "backend/requirements.txt" in (ROOT / "requirements.txt").read_text()
    import importlib.util
    spec = importlib.util.spec_from_file_location("vercel_entry", ROOT / "api" / "index.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    from app.main import app
    assert mod.app is app


def test_restore_drill_refuses_production():
    r = subprocess.run(["bash", str(ROOT / "scripts" / "restore_drill.sh"), "x.age"], capture_output=True, text=True,
                       env={"PATH": "/usr/bin:/bin", "DATABASE_URL": NEON_POOLED,
                            "RESTORE_URL": NEON_DIRECT, "AGE_KEY_FILE": "k"})
    assert r.returncode == 1 and "production" in r.stderr


def test_vercel_sends_the_security_headers():
    cfg = json.loads((ROOT / "vercel.json").read_text())
    every = {h["key"]: h["value"] for h in next(x for x in cfg["headers"] if x["source"] == "/(.*)")["headers"]}
    assert "frame-ancestors 'none'" in every["Content-Security-Policy"]
    assert "script-src 'self';" in every["Content-Security-Policy"]
    assert every["X-Content-Type-Options"] == "nosniff" and every["X-Frame-Options"] == "DENY"
    assert every["Strict-Transport-Security"].startswith("max-age=")
    assert every["Content-Security-Policy"] in (ROOT / "frontend" / "Caddyfile").read_text()  # same on the VPS
    api = next(x for x in cfg["headers"] if x["source"] == "/api/(.*)")["headers"]
    assert {"key": "Cache-Control", "value": "no-store"} in api


SB_TX = "postgresql://postgres.abcdprod:pw@aws-0-ap-south-1.pooler.supabase.com:6543/postgres"
SB_SESSION = "postgresql://postgres.abcdprod:pw@aws-0-ap-south-1.pooler.supabase.com:5432/postgres"


def test_supabase_setup_passes_and_mistakes_are_refused():
    sb = {**GOOD, "DATABASE_URL": SB_TX, "DATABASE_URL_DIRECT": SB_SESSION, "VERCEL": "1",
          "TRUSTED_PROXY_HEADER": "x-real-ip", "VERCEL_ENV": "production", "PRODUCTION_DB_HOST": "db.abcdprod.supabase.co"}
    assert production_problems(Settings(sb)) == []
    assert any("port 5432" in p for p in production_problems(Settings({**sb, "DATABASE_URL_DIRECT": SB_TX})))
    assert any("6543" in p for p in production_problems(Settings({**sb, "DATABASE_URL": SB_SESSION})))
    # every Supabase project shares the pooler host: a Preview on another project is fine, on production refused
    test_tx = SB_TX.replace("abcdprod", "efghtest")
    preview = {**sb, "VERCEL_ENV": "preview"}
    assert production_problems(Settings({**preview, "DATABASE_URL": test_tx,
                                         "DATABASE_URL_DIRECT": SB_SESSION.replace("abcdprod", "efghtest")})) == []
    assert any("Preview" in p for p in production_problems(Settings(preview)))

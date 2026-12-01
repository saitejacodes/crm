import os
from urllib.parse import urlsplit
from collections.abc import Mapping
from zoneinfo import ZoneInfo

DEFAULT_JWT_SECRET = "dev-secret-change-me"


def _flag(v: str | None) -> bool:
    return (v or "").strip().lower() in ("1", "true", "yes", "on")


def _pg(url: str) -> str:
    """Neon and Supabase hand out postgres:// URLs; SQLAlchemy needs the driver named."""
    for old in ("postgres://", "postgresql://"):
        if url.startswith(old):
            return "postgresql+psycopg2://" + url[len(old):]
    return url


class Settings:
    """Read once from the environment. Pass `env` to build one for a test."""

    def __init__(self, env: Mapping[str, str] = os.environ):
        self.env: str = env.get("ENV", "development").strip().lower()
        self.database_url: str = _pg(env.get("DATABASE_URL", "sqlite:///./gym.db"))
        # Neon/Supabase: the app uses the pooled URL; migrations need the direct (unpooled) one
        self.database_url_direct: str = _pg(env.get("DATABASE_URL_DIRECT", ""))
        # auto = no connection pool on Vercel (each function call is short-lived), a small pool elsewhere
        self.db_pool: str = env.get("DB_POOL", "auto").strip().lower()
        self.on_vercel: bool = _flag(env.get("VERCEL"))
        # Vercel: production, preview or development. A preview must never use the production database.
        self.vercel_env: str = env.get("VERCEL_ENV", "").strip().lower()
        # the production database's host name, set for ALL environments on Vercel (see docs/DEPLOY.md)
        self.production_db_host: str = env.get("PRODUCTION_DB_HOST", "").strip().lower()
        # the site's own address, e.g. https://gym.example.com (QR join links, CORS)
        self.public_base_url: str = env.get("PUBLIC_BASE_URL", "").strip().rstrip("/")
        # the header the hosting proxy sets to the visitor's real IP (Vercel: x-real-ip). Empty = trust no header.
        self.trusted_proxy_header: str = env.get("TRUSTED_PROXY_HEADER", "").strip().lower()
        # what the fingerprint machine is told to call (see docs/MACHINE.md and docs/DEPLOY.md)
        self.public_machine_host: str = env.get("PUBLIC_MACHINE_HOST", "").strip()
        self.public_machine_port: int = int(env.get("PUBLIC_MACHINE_PORT", "80"))
        self.public_machine_https: bool = _flag(env.get("PUBLIC_MACHINE_HTTPS"))
        # an outside timer (GitHub Actions) calls /api/cron/sweep with this; empty = that endpoint is off
        self.cron_secret: str = env.get("CRON_SECRET", "")
        self.jwt_secret: str = env.get("JWT_SECRET", DEFAULT_JWT_SECRET)
        # a short access token (kept in the page's memory) and a long sign-in kept in an HttpOnly cookie;
        # every use of the app pushes the sign-in's end SESSION_DAYS further
        self.access_minutes: int = int(env.get("ACCESS_MINUTES", "60"))
        self.session_days: int = int(env.get("SESSION_DAYS", "30"))
        # only read by `python -m app.manage init / create-owner`, never at startup
        self.owner_phone: str = env.get("OWNER_PHONE", "")
        self.owner_password: str = env.get("OWNER_PASSWORD", "")
        self.owner_name: str = env.get("OWNER_NAME", "Gym Owner")
        self.cors_origins: list[str] = [
            o.strip() for o in env.get("CORS_ORIGINS", self.public_base_url or "http://localhost:5173").split(",")
            if o.strip()
        ]
        self.timezone: str = env.get("GYM_TIMEZONE", "Asia/Kolkata")
        self.tz = ZoneInfo(self.timezone)
        self.member_app_enabled: bool = _flag(env.get("MEMBER_APP_ENABLED"))
        # keep 7 days of what the machine sends (fingerprints blanked), to check a new machine's format
        self.iclock_debug: bool = _flag(env.get("ICLOCK_DEBUG"))
        # link = WhatsApp opens with the message ready and a person presses send. An automatic sender
        # (WhatsApp Cloud API) would be another mode; it isn't built.
        self.whatsapp_mode: str = env.get("WHATSAPP_MODE", "link").strip().lower()
        self.checkin_window_seconds: int = 60
        # used only when the gym settings row is first created; the owner can change them in Settings
        self.gym_name: str = env.get("GYM_NAME", "SV Fitness Gym")
        self.gym_phone: str = env.get("GYM_PHONE", "9666645114")
        self.gym_address: str = env.get(
            "GYM_ADDRESS",
            "Shivaji Marg, Vinayaka Hills, Vignanapuri Teachers Colony, B.N Reddy Nagar, Hyderabad 500112")
        self.gym_timings: str = env.get("GYM_TIMINGS", "Mon to Sat 5 AM to 9 PM, Sun 6 AM to 10 AM")

    @property
    def is_production(self) -> bool:
        return self.env == "production"

    @property
    def cookie_secure(self) -> bool:
        """The sign-in cookie only travels over https in production."""
        return self.is_production


settings = Settings()

WEAK = ("change-me", "dev-secret", "admin123", "password", "123456")


def db_host(url: str) -> str:
    """Which database an address points at, so pooled and direct addresses compare equal.
    Neon: the host without -pooler. Supabase: the project id (the pooler host is shared by every project;
    the project is in the user name, postgres.<project>; the direct host is db.<project>.supabase.co)."""
    try:
        u = urlsplit(url if "://" in url else f"postgresql://x@{url}/x")
        host, user = (u.hostname or "").lower(), (u.username or "").lower()
    except ValueError:
        return ""
    if host.endswith(".pooler.supabase.com") and "." in user:
        return user.split(".", 1)[1] + ".supabase"
    if host.startswith("db.") and host.endswith(".supabase.co"):
        return host[3:-len(".supabase.co")] + ".supabase"
    return host.replace("-pooler", "")


def weak_secret(secret: str) -> bool:
    return len(secret) < 32 or any(w in secret.lower() for w in WEAK)


def production_problems(s: Settings = settings) -> list[str]:
    """Reasons the API must refuse to start. Checked in production, and also whenever a real
    (non-SQLite) database is used, in case someone forgot ENV=production."""
    out = []
    if s.env not in ("development", "production"):
        out.append("ENV must be 'development' or 'production'")
    if s.whatsapp_mode != "link":
        out.append(f"WHATSAPP_MODE={s.whatsapp_mode} isn't built yet. Use link (WhatsApp opens with the message ready).")
    if not 5 <= s.access_minutes <= 1440:
        out.append("ACCESS_MINUTES must be between 5 and 1440")
    if not 1 <= s.session_days <= 90:
        out.append("SESSION_DAYS must be between 1 and 90")
    real_db = not s.database_url.startswith("sqlite")
    if (s.is_production or real_db) and weak_secret(s.jwt_secret):
        out.append("JWT_SECRET must be at least 32 random characters (try: openssl rand -hex 32)")
    if s.is_production:
        if not real_db:
            out.append("DATABASE_URL must be a Postgres database in production, not SQLite")
        if not s.cors_origins:
            out.append("CORS_ORIGINS must list the web address, e.g. https://gym.example.com")
        if not s.public_base_url.startswith("https://"):
            out.append("PUBLIC_BASE_URL must be the site's https address, e.g. https://gym.example.com")
    for name, url in (("DATABASE_URL", s.database_url), ("DATABASE_URL_DIRECT", s.database_url_direct)):
        if "neon.tech" in url and "sslmode=require" not in url and "sslmode=verify-full" not in url:
            out.append(f"{name} for Neon must end with ?sslmode=require")
    if "-pooler" in s.database_url_direct:
        out.append("DATABASE_URL_DIRECT must be Neon's direct address (without -pooler); migrations can't run through the pooler")
    if s.on_vercel and "neon.tech" in s.database_url and "-pooler" not in s.database_url:
        out.append("On Vercel, DATABASE_URL must be Neon's pooled address (with -pooler)")
    if s.on_vercel and not s.trusted_proxy_header:
        out.append("On Vercel, set TRUSTED_PROXY_HEADER=x-real-ip so sign-in limits see each visitor's own address")
    if s.on_vercel and s.vercel_env != "production" and s.production_db_host and db_host(s.production_db_host) in (
            db_host(s.database_url), db_host(s.database_url_direct)):
        out.append("This is a Preview deploy but DATABASE_URL is the production database. Use the test database.")
    if "pooler.supabase.com:6543" in s.database_url_direct:
        out.append("DATABASE_URL_DIRECT must be Supabase's session pooler (port 5432); migrations can't run on port 6543")
    if s.on_vercel and "supabase" in s.database_url and ":6543" not in s.database_url:
        out.append("On Vercel, DATABASE_URL must be Supabase's transaction pooler (port 6543)")
    if s.db_pool not in ("auto", "null", "queue"):
        out.append("DB_POOL must be auto, null or queue")
    if "://" in s.public_machine_host or "/" in s.public_machine_host:
        out.append("PUBLIC_MACHINE_HOST is just the host name, like iclock.gym.example.com (no https://, no path)")
    if s.public_machine_host.endswith(".vercel.app") and not s.public_machine_https:
        out.append("The machine can't reach a .vercel.app address over plain HTTP. See docs/DEPLOY.md, machine options.")
    if s.cron_secret and len(s.cron_secret) < 32:
        out.append("CRON_SECRET must be at least 32 random characters (try: openssl rand -hex 32)")
    return out

import os
from collections.abc import Mapping
from zoneinfo import ZoneInfo

DEFAULT_JWT_SECRET = "dev-secret-change-me"


def _flag(v: str | None) -> bool:
    return (v or "").strip().lower() in ("1", "true", "yes", "on")


class Settings:
    """Read once from the environment. Pass `env` to build one for a test."""

    def __init__(self, env: Mapping[str, str] = os.environ):
        self.env: str = env.get("ENV", "development").strip().lower()
        self.database_url: str = env.get("DATABASE_URL", "sqlite:///./gym.db")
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
            o.strip() for o in env.get("CORS_ORIGINS", "http://localhost:5173").split(",") if o.strip()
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
    return out

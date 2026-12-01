from sqlalchemy import create_engine, pool
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from .config import settings


class Base(DeclarativeBase):
    pass


def make_engine(url: str, s=settings):
    kwargs: dict = {"pool_pre_ping": True}
    if url.startswith("sqlite"):
        kwargs["connect_args"] = {"check_same_thread": False}
        return create_engine(url, **kwargs)
    kwargs["connect_args"] = {"connect_timeout": 10}  # a sleeping Neon database takes a few seconds to wake
    if s.db_pool == "null" or (s.db_pool == "auto" and s.on_vercel):
        kwargs["poolclass"] = pool.NullPool  # short-lived functions: Neon's pooler does the pooling
    else:
        kwargs.update(pool_size=5, max_overflow=5)
    return create_engine(url, **kwargs)


def migration_url(s=settings) -> str:
    """Migrations go straight to the database (Neon's pooler can't hold the locks they need)."""
    return s.database_url_direct or s.database_url


engine = make_engine(settings.database_url)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

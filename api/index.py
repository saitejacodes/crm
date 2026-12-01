"""Vercel entry point: the FastAPI app from backend/, served at /api and /iclock on the same domain."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from app.main import app  # noqa: E402,F401

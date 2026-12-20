"""Vercel serverless entrypoint for the FareRadar Pakistan FastAPI app.

Vercel loads the top-level ``app`` (ASGI) from this file. The backend package
lives in ``backend/``, so it is added to ``sys.path`` before importing.
"""
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

# Vercel's filesystem is read-only apart from /tmp; keep the SQLite file there
# unless an external DATABASE_URL is configured.
if os.environ.get("VERCEL") and not os.environ.get("DATABASE_URL"):
    os.environ["DATABASE_URL"] = "sqlite:////tmp/fareradar.db"

from app.main import app  # noqa: E402

__all__ = ["app"]

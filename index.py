"""Hosting entry point for the API (see vercel.json; the web page is a separate static service)."""
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "api"))
os.environ.setdefault("ANALYSIS_WORKERS", "1")  # one vCPU on the host: threads gain nothing

from app.main import app  # noqa: E402

__all__ = ["app"]

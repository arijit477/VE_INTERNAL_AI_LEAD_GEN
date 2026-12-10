"""Same-origin entry point for the local Windows build."""
from pathlib import Path

from fastapi.staticfiles import StaticFiles

from app.main import app

dist = Path(__file__).resolve().parents[2] / "frontend" / "dist"
app.mount("/", StaticFiles(directory=dist, html=True), name="console")

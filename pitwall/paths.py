"""Filesystem layout shared by the CLI, notebooks and ASGI server."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"
DATA = ROOT / "data" / "processed"
TELEMETRY = ROOT / "data" / "telemetry"
MODEL = ROOT / "models" / "pace_xgb.json"
REPORTS = ROOT / "reports"

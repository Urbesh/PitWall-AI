"""Lesson 1. Generate an offline, interactive report from the held-out laps."""
from pitwall.paths import DATA, REPORTS
import pandas as pd

rows = pd.read_csv(DATA / "predictions.csv")
template = (REPORTS / "template.html").read_text(encoding="utf8")
payload = rows.to_json(orient="records").replace("<", r"\u003c")
(REPORTS / "report.html").write_text(template.replace("/*DATA*/[]", payload), encoding="utf8")

"""Phase 2 pilot inputs. No requests occur on import or in the web service."""
from datetime import datetime, timedelta, timezone
import gzip
import json
import time
import zlib

import requests

from pitwall.data.fetch_telemetry import atomic_save
from pitwall.paths import ROOT

CACHE = ROOT / ".pilot-cache"
PILOTS = {9173: (2023, 16), 7787: (2023, 3), 9839: (2025, 24), 9550: (2024, 11)}
FIELDS = {"location": ("x", "y", "z"),
          "car_data": ("speed", "throttle", "brake", "n_gear", "rpm", "drs")}


def calendar():
    rows = json.loads((ROOT / "data/weekends/index.json").read_bytes())
    races = sorted((s for s in rows if s["session_name"] == "Race" and not s["is_cancelled"]),
                   key=lambda s:s["date_start"])
    result = {}
    rounds = {}
    for race in races:
        year = race["year"]
        rounds[year] = rounds.get(year,0)+1
        key = race["session_key"]
        if key in result:
            raise ValueError("Duplicate race session")
        result[key] = (year, rounds[year])
    return result


def archive(key):
    if key not in calendar():
        raise ValueError("Unknown race session")
    with gzip.open(ROOT / "data/weekends" / f"{key}.json.gz") as f:
        return json.load(f)


def bounds(data):
    laps = [(datetime.fromisoformat(r["date_start"]), r["lap_duration"]) for r in data["laps"]
            if r["date_start"] and (r["lap_duration"] or 0) > 0]
    lo = min(t for t, _ in laps) - timedelta(minutes=4)
    hi = max(t+timedelta(seconds=d) for t, d in laps) + timedelta(minutes=1)
    return lo.astimezone(timezone.utc).replace(microsecond=0), hi.astimezone(timezone.utc).replace(microsecond=0)


def windows(key):
    a, finish = bounds(archive(key))
    while a < finish:
        b = min(a + timedelta(minutes=10), finish)
        for channel in FIELDS:
            name = f"{channel}-{a:%Y%m%dT%H%M%S}-{b:%H%M%S}.json.gz"
            yield channel, a, b, CACHE / "openf1" / str(key) / name
        a = b


def validate(rows, key, channel, a, b):
    if not isinstance(rows, list) or not rows:
        raise ValueError("Missing observations")
    for row in rows:
        if (not isinstance(row, dict) or row.get("session_key") != key
                or not isinstance(row.get("driver_number"), int)
                or not all(field in row for field in FIELDS[channel])
                or not row.get("date") or not a <= datetime.fromisoformat(row["date"]) < b):
            raise ValueError("Unexpected session, time or channel schema")


def fetch(key, http):
    for channel, a, b, path in windows(key):
        if path.exists():
            try:
                validate(json.loads(gzip.decompress(path.read_bytes())), key, channel, a, b)
                continue
            except (ValueError, TypeError, OSError, EOFError, zlib.error):
                pass
        url = (f"https://api.openf1.org/v1/{channel}?session_key={key}"
               f"&date>={a:%Y-%m-%dT%H:%M:%S}&date<{b:%Y-%m-%dT%H:%M:%S}")
        for attempt in range(4):
            try:
                response = http.get(url, timeout=(10, 60))
                response.raise_for_status()
                rows = response.json()
                validate(rows, key, channel, a, b)
                path.parent.mkdir(parents=True, exist_ok=True)
                atomic_save(path, gzip.compress(response.content, compresslevel=2, mtime=0))
                print(key, path.name, len(rows), flush=True)
                time.sleep(1.5)
                break
            except (requests.RequestException, ValueError, TypeError) as exc:
                print(key, channel, type(exc).__name__, str(exc)[:120], flush=True)
                if attempt == 3:
                    raise
                time.sleep(30 if getattr(getattr(exc, "response", None), "status_code", 0) == 429 else 3*2**attempt)


if __name__ == "__main__":
    with requests.Session() as http:
        for key in PILOTS:
            fetch(key, http)

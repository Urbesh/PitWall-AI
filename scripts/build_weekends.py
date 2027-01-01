"""Build the public, compact weekend dataset. Run from repository root."""
from collections import defaultdict
from pathlib import Path
import gzip
import json
import time

import requests

CACHE = Path(".weekend-cache")
DEST = Path("data/weekends")
BASE = "https://api.openf1.org/v1/"
FIELDS = {
    "session_result": "driver_number position number_of_laps points dnf dns dsq duration gap_to_leader",
    "drivers": "driver_number name_acronym full_name team_name",
    "stints": "driver_number lap_start lap_end tyre_age_at_start compound",
    "pit": "driver_number date lap_number pit_duration stop_duration",
    "weather": "date track_temperature rainfall air_temperature",
    "race_control": "date category flag message scope sector driver_number lap_number",
    "position": "date driver_number position",
    "laps": "driver_number lap_number date_start lap_duration is_pit_out_lap duration_sector_1 duration_sector_2 duration_sector_3",
}


def get(route, **params):
    path = CACHE / (route + "-" + "-".join(map(str, params.values())) + ".json")
    if not path.exists():
        for attempt in range(5):
            time.sleep(2.1 if not attempt else 5 * attempt)
            try:
                r = requests.get(BASE + route, params=params, timeout=65)
                print(route, params, r.status_code, len(r.content), flush=True)
                if r.status_code == 429:
                    time.sleep(30)
                    continue
                if r.status_code == 404 and len(params) == 2:
                    return []
                r.raise_for_status()
                rows = r.json()
                if isinstance(rows, list):
                    path.write_bytes(r.content)
                    break
            except requests.RequestException as error:
                print(error, flush=True)
        else:
            raise RuntimeError(path)
    return json.loads(path.read_bytes())


def main():
    CACHE.mkdir(exist_ok=True)
    DEST.mkdir(parents=True, exist_ok=True)
    meetings = {}
    sessions = {}
    for year in range(2023, 2026):
        for m in get("meetings", year=year):
            meetings[m["meeting_key"]] = m
        for s in get("sessions", year=year):
            if s["session_name"].startswith("Day "):
                continue
            m = meetings[s["meeting_key"]]
            s["meeting_name"] = m["meeting_name"]
            s["is_cancelled"] = s.get("is_cancelled") or m.get("is_cancelled") or s["meeting_key"] == 1209
            sessions[s["session_key"]] = s
    active = sorted({s["meeting_key"] for s in sessions.values() if not s["is_cancelled"]})
    assert len(active) == 70
    for route, fields in FIELDS.items():
        size = 5 if route == "laps" else 12 if route == "position" else 25
        for i in range(0, len(active), size):
            group = active[i:i+size]
            data = defaultdict(list)
            for row in get(route, **{"meeting_key>": group[0], "meeting_key<": group[-1]}):
                if row["session_key"] in sessions and row["meeting_key"] in group:
                    data[row["session_key"]].append({k: row.get(k) for k in fields.split()})
            for key, s in sessions.items():
                if s["meeting_key"] in group and not s["is_cancelled"]:
                    path = DEST / f"{key}.json.gz"
                    obj = json.loads(gzip.decompress(path.read_bytes())) if path.exists() else {}
                    obj[route] = data[key]
                    path.write_bytes(gzip.compress(json.dumps(obj, separators=(",", ":"), allow_nan=False).encode(), mtime=0))
        print("finished", route, flush=True)
    (DEST / "index.json").write_text(json.dumps(sorted(sessions.values(), key=lambda s: s["date_start"]), indent=1), encoding="utf8")


if __name__ == "__main__":
    main()

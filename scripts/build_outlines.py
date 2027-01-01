"""Fetch one measured circuit outline per GP, using a representative flying lap."""
from datetime import datetime, timedelta
from math import dist
import json
import time
import requests
from pitwall.api.archive import catalog, recording, DIRECTORY


def trace(http, key, row):
    start = datetime.fromisoformat(row["date_start"])
    end = start + timedelta(seconds=row["lap_duration"])
    response = http.get("https://api.openf1.org/v1/location", params={
        "session_key": key, "driver_number": row["driver_number"],
        "date>": start.isoformat(), "date<": end.isoformat()}, timeout=16)
    if response.status_code == 429:
        time.sleep(35)
    response.raise_for_status()
    samples = sorted(response.json(), key=lambda r: r["date"])
    pts = [(r["x"], -r["y"]) for r in samples if r["session_key"] == key and (r["x"] or r["y"])]
    if len(pts) < 90:
        raise ValueError("short trace")
    x, y = zip(*pts)
    w, h = max(x)-min(x), max(y)-min(y)
    scale = min(530/w, 285/h)
    if max(dist(a, b) for a,b in zip(pts, pts[1:]+pts[:1])) * scale > 42:
        raise ValueError("location gap")
    return [[round(300+(a-min(x)-w/2)*scale,1), round(175+(b-min(y)-h/2)*scale,1)] for a,b in pts]


def main():
    path = DIRECTORY / "outlines.json"
    tracks = json.loads(path.read_bytes()) if path.exists() else {}
    with requests.Session() as http:
        for k,s in catalog().items():
            if s["session_name"] != "Race" or s["is_cancelled"] or str(k) in tracks:
                continue
            rows = sorted([r for r in recording(k)["laps"] if r["lap_duration"] and r["date_start"]
                           and not r["is_pit_out_lap"] and r["lap_number"] > 2], key=lambda r:r["lap_duration"])
            for r in rows[:5]:
                time.sleep(2.1)
                try:
                    pts = trace(http,k,r)
                except (ValueError, requests.RequestException, ZeroDivisionError) as e:
                    print(k,e,flush=True)
                    continue
                tracks[str(k)] = dict(points=pts, driver=r["driver_number"], lap=r["lap_number"])
                path.write_text(json.dumps(tracks,separators=(",",":")),encoding="utf8")
                print(k, len(tracks),flush=True)
                break


if __name__ == "__main__":
    main()

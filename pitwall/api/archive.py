"""Read one compressed public session at a time, independently of the live feed."""
from functools import lru_cache
import gzip
import json

from fastapi import HTTPException
from pitwall.paths import ROOT

DIRECTORY = ROOT / "data" / "weekends"


@lru_cache(maxsize=1)
def catalog():
    return {s["session_key"]: s for s in json.loads((DIRECTORY / "index.json").read_bytes())}


@lru_cache(maxsize=2)
def recording(key):
    if key not in catalog() or catalog()[key]["is_cancelled"]:
        raise HTTPException(404, "No recorded session")
    with gzip.open(DIRECTORY / f"{key}.json.gz", "rb") as stream:
        return json.load(stream)


def replay(key, checkpoint, snapshot, stamp, numeric):
    data = recording(key)
    session = catalog()[key]
    laps = [(r, stamp(r["date_start"]) + r["lap_duration"]) for r in data["laps"]
            if r["date_start"] and numeric(r["lap_duration"]) and r["lap_duration"] > 0
            and r["lap_number"]]
    race = session["session_name"] == "Race"
    timed = session["session_type"] != "Race"
    start = stamp(session["date_start"])
    end = max([stamp(session["date_end"])] + [t for _, t in laps])
    distance = max((r["lap_number"] for r, _ in laps), default=0)
    limit = 100 if timed or not distance else distance
    point = min(checkpoint or (max(1, limit // 2) if race else limit), limit)
    if point == limit:
        now = end + 1
    elif timed:
        now = start + (end - start) * point / 100
    else:
        # Stop when the first driver finishes this lap, including red-flag delays.
        now = min(t for r, t in laps if r["lap_number"] >= point)
    board = snapshot(dict(data, intervals=[]), now)
    if race and not data["pit"]:
        for car in board["cars"]:
            car["stops"] = None
    results = {r["driver_number"]: r for r in data["session_result"]}
    best = {}
    for r, t in laps:
        if t <= now:
            n = r["driver_number"]
            best[n] = min(best.get(n, float("inf")), r["lap_duration"])
    history = {}
    for r, t in laps:
        if t <= now:
            history.setdefault(r["driver_number"], []).append([
                r["lap_number"], r["lap_duration"], r["duration_sector_1"],
                r["duration_sector_2"], r["duration_sector_3"]])
    for car in board["cars"]:
        n = car["number"]
        car["best"] = best.get(n)
        car["history"] = sorted(history.get(n, []), key=lambda row: row[0], reverse=True)
        if point == limit:
            result = results.get(n, {})
            if not laps and result:
                car["lap"] = result.get("number_of_laps") or 0
                times = result.get("duration")
                if isinstance(times, list):
                    car["best"] = min((t for t in times if numeric(t) and t > 0), default=None)
            car["position"] = result.get("position")
            car["result"] = next((k.upper() for k in ("dsq", "dns", "dnf") if result.get(k)), None)
    if point == limit:
        board["cars"].sort(key=lambda c: c["position"] or 999)
    title = f'{session["meeting_name"]} {session["year"]} · {session["session_name"]}'
    return dict(board, title=title, session=key, race=race, state="archive",
                checkpoint=point, limit=limit, timed=timed, finish=distance if race else None,
                notice=None if laps else "Lap history unavailable. Final view uses published qualifying results.")

@lru_cache(maxsize=1)
def reports():
    return {int(k):v for k,v in json.loads((DIRECTORY / "scores.json").read_bytes()).items()}


@lru_cache(maxsize=1)
def outlines():
    return json.loads((DIRECTORY / "outlines.json").read_bytes())


def grand_prix(key):
    if key not in reports():
        raise HTTPException(404, "Select a completed Grand Prix from 2023 to 2025.")
    return reports()[key]


def timeline(key, stamp):
    """Align each car to the first timestamp. Never interpolate across missing laps."""
    score = grand_prix(key)
    data = recording(key)
    stops = {(r["driver_number"],r["lap_number"]) for r in data["pit"]}
    rows = sorted((stamp(r["date_start"]),r["driver_number"],r["lap_number"],r["lap_duration"])
                  for r in data["laps"] if r["date_start"] and r["lap_number"] and
                  r["lap_duration"] and r["lap_duration"]>0)
    origin = rows[0][0]
    drivers = {}
    names = {r["driver_number"]:r["name_acronym"] for r in data["drivers"]}
    for start,n,lap,duration in rows:
        if lap > score["laps"]:
            continue
        car = drivers.setdefault(n,[])
        a,b = round((start-origin)*1000),round((start+duration-origin)*1000)
        if car:
            if lap <= car[-1]["lap"]:
                continue
            previous = car[-1]
            # Timing feeds round duration and start independently. Only bridge
            # sub-second rounding gaps between consecutive laps.
            gap = a - previous["end_ms"]
            if gap < 0 or (lap == previous["lap"] + 1 and gap < 1000):
                a = previous["end_ms"]
        if a>=b:
            continue
        tyre = next((s["compound"] for s in data["stints"] if s["driver_number"]==n
                     and s["lap_start"]<=lap<=(s["lap_end"] or score["laps"])),None)
        car.append(dict(lap=lap,start_ms=a,end_ms=b,compound=tyre or "UNKNOWN",pit=(n,lap) in stops,
                        checkpoint=False))
    return [dict(number=n,laps=ls,code=names.get(n)) for n,ls in sorted(drivers.items()) if ls]

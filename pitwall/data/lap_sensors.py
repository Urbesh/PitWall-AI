"""Reproducible lap-level sensor features from the Phase 7 replay inventory."""

import csv
import gzip
import json
import math
from bisect import bisect_left
from hashlib import sha256

from pitwall.data.phase7 import OUTPUT, REPORT, acceptable, atomic_save, encode
from pitwall.data.pilot_fetch import CACHE, ROOT, archive, calendar
from pitwall.data.pilots import millis

LOCAL = CACHE / "phase8"
SIGNALS = (
    "mean_speed",
    "braking",
    "full_throttle",
    "coasting",
    "shifts_min",
    "speed_sd",
)
VERSION = 1


def check_stream(stream):
    last = None
    for row in stream:
        if (
            not isinstance(row, list)
            or len(row) != 6
            or type(row[0]) is not int
            or (last is not None and row[0] <= last)
            or not acceptable(row[1:])
        ):
            raise ValueError("Invalid or unordered reading")
        last = row[0]


def summarize(stream, start, end):
    """Use adjacent readings wholly inside [start, end). Never extend a boundary."""
    if type(start) is not int or type(end) is not int or end <= start:
        raise ValueError("Lap clock")
    i = bisect_left(stream, [start])
    j = bisect_left(stream, [end])
    total = speed = squared = braking = full = coast = known = shifts = 0
    for t in range(i + 1, j):
        a, v, gas, brake, gear, _ = stream[t - 1]
        b = stream[t]
        dt = b[0] - a
        if not 0 < dt <= 1000:
            continue
        total += dt
        speed += dt * v
        squared += dt * v * v
        braking += dt * brake
        shifts += int(gear != b[4])
        if gas is not None:
            known += dt
            full += dt * (gas >= 95)
            coast += dt * (gas <= 5 and not brake)
    coverage = total / (end - start)
    record = {"coverage": coverage, **dict.fromkeys(SIGNALS)}
    if coverage >= 0.9 and j - i >= 10:
        mean = speed / total
        record.update(
            mean_speed=mean,
            braking=braking / total,
            shifts_min=60000 * shifts / total,
            speed_sd=math.sqrt(max(0, squared / total - mean**2)),
        )
        if known >= 0.9 * total:
            record.update(full_throttle=full / known, coasting=coast / known)
    return record


def inventory():
    with (REPORT / "sessions.csv").open(encoding="utf8") as f:
        rows = list(csv.DictReader(f))
    if [int(r["session"]) for r in rows] != list(calendar()):
        raise ValueError("Incomplete Phase 7 inventory")
    return rows


def extract(meta):
    key = int(meta["session"])
    raw = (OUTPUT / f"{key}.json.gz").read_bytes()
    if sha256(raw).hexdigest() != meta["sha256"]:
        raise ValueError(f"Damaged pack {key}")
    signature = sha256(
        raw
        + (ROOT / "data" / "weekends" / f"{key}.json.gz").read_bytes()
        + str(VERSION).encode()
    ).hexdigest()
    dest = LOCAL / f"laps-{key}.json"
    data = json.loads(gzip.decompress(raw))
    if data["session"] != key:
        raise ValueError("Wrong race")
    base = millis(data["origin"])
    cars = data["cars"]
    if sum(len(c["sensors"]) for c in cars.values()) != int(meta["sensors"]):
        raise ValueError("Truncated stream")
    for c in cars.values():
        check_stream(c["sensors"])
    rows = []
    for lap in archive(key)["laps"]:
        if (
            not lap["date_start"]
            or not lap["lap_number"]
            or not (lap["lap_duration"] or 0) > 0
        ):
            continue
        n = lap["driver_number"]
        start = millis(lap["date_start"]) - base
        end = start + round(lap["lap_duration"] * 1000)
        r = summarize(cars.get(str(n), {}).get("sensors", []), start, end)
        rows.append(
            dict(
                driver=n, lap=lap["lap_number"], start=start + base, end=end + base, **r
            )
        )
    if not rows or min(r["start"] for r in rows) != base:
        raise ValueError("Inconsistent origin")
    LOCAL.mkdir(parents=True, exist_ok=True)
    atomic_save(
        dest,
        encode(
            {
                "session": key,
                "signature": signature,
                "rows": rows,
                "checksum": sha256(encode(rows)).hexdigest(),
            }
        ),
    )
    print(key, len(rows), sum(r["mean_speed"] is not None for r in rows), flush=True)


if __name__ == "__main__":
    for meta in inventory():
        extract(meta)

"""Build offline replay packs from verified OpenF1 windows, one session at a time."""

import argparse
import gzip
import json
import time
from bisect import bisect_left
from collections import Counter
from datetime import datetime
from hashlib import sha256
from pathlib import Path
from tempfile import NamedTemporaryFile

from pitwall.data import phase5, phase6
from pitwall.data.audit import valid
from pitwall.data.pilot_fetch import CACHE, ROOT, calendar, windows
from pitwall.data.pilots import channels, millis
from pitwall.data.pit_clocks import DIR
from pitwall.data.telemetry import project, reference_lap

OUTPUT = CACHE / "replay"
REPORT = ROOT / "reports" / "replay"
VERSION = 1


def atomic_save(path, data):
    """Windows can temporarily lock the destination during playback."""
    with NamedTemporaryFile(dir=path.parent, suffix=".part", delete=False) as stream:
        temporary = Path(stream.name)
    try:
        temporary.write_bytes(data)
        for delay in (0.1, 0.3, 0.6, 1.2, 2.4, None):
            try:
                temporary.replace(path)
                return
            except PermissionError:
                if delay is None:
                    raise
                time.sleep(delay)
    finally:
        temporary.unlink(missing_ok=True)


def encode(data):
    return json.dumps(data, separators=(",", ":"), allow_nan=False).encode()


def acceptable(fields):
    speed, gas, brake, gear, rpm = fields
    return (
        valid(speed)
        and 0 <= speed <= 450
        and (gas is None or valid(gas) and 0 <= gas <= 100)
        and brake in (0, 1)
        and valid(gear)
        and 0 <= gear <= 8
        and valid(rpm)
        and 0 <= rpm <= 25000
    )


def cues(rows, samples, origin):
    """Only use a supported stop centre. The API retains recorded service duration."""
    out = []
    for r in rows:
        if r["status"] not in ("agreement", "realigned", "recovered", "open_only"):
            continue
        if r["quality"] not in ("high", "medium") or not r["after_ms"]:
            continue
        end = r["proposal_ms"]
        lane = r["lane_ms"] or r["other_ms"]
        if not end or not lane or not 5000 <= lane < 180000:
            continue
        start = end - lane
        stream = samples[str(r["driver"])]["car_data"]
        i = bisect_left(stream, [start])
        j = bisect_left(stream, [end])
        zeros = [t for t, speed in stream[i:j] if speed <= 1]
        if len(zeros) < 3:
            continue
        centre = (zeros[0] + zeros[-1]) // 2
        duration = r["recorded_ms"] or r["after_ms"]
        if (
            not 0 < duration < lane
            or not start < centre - duration // 2 < centre + (duration + 1) // 2 < end
        ):
            continue
        if r["recorded_ms"] and abs(duration - r["after_ms"]) > 1000:
            continue
        out.append(
            {
                "driver": r["driver"],
                "lap": r["lap"],
                "source": r["status"],
                "entry": start - origin,
                "end": end - origin,
                "centre": centre - origin,
                "hold": duration,
                "quality": r["quality"],
            }
        )
    return out


def convert_session(k, data, rows, source):
    laps = [
        r
        for r in data["laps"]
        if r["date_start"] and r["lap_number"] and (r["lap_duration"] or 0) > 0
    ]
    origin = min(datetime.fromisoformat(r["date_start"]) for r in laps)
    base = millis(origin.isoformat())
    samples = {
        str(n): {"car_data": [[t, v[0]] for t, v in sorted(ch["car_data"].items())]}
        for n, ch in source.items()
    }
    phase6.score(k, data, rows, samples)
    stops = cues(rows, samples, base)
    del samples
    xy = {
        n: {t - base: (v[0], v[1]) for t, v in ch.pop("location").items()}
        for n, ch in source.items()
    }
    pits = {(r["driver"], r["lap"]) for r in rows}
    number, lap, points, _ = reference_lap(laps, xy, origin, pits)
    convert = project(points)
    cars = {}
    for n in sorted({r["driver_number"] for r in laps}):
        positions = xy.pop(n, {})
        times = sorted(positions)
        coords = convert([positions[t] for t in times]) if times else []
        readings = source.pop(n, {}).get("car_data", {})
        cars[n] = {
            "xy": [
                [t, x, y]
                for t, (x, y) in zip(times, coords, strict=True)
                if 0 <= x <= 600 and 0 <= y <= 350
            ],
            "sensors": [
                [t - base, *v[:5]]
                for t, v in sorted(readings.items())
                if acceptable(v[:5])
            ],
        }
    if not any(c["xy"] and c["sensors"] for c in cars.values()):
        raise ValueError("No usable driver telemetry")
    return {
        "session": k,
        "origin": origin.isoformat(),
        "reference": {"number": number, "lap": lap},
        "track": convert(points),
        "cars": cars,
    }, stops


def inputs(k, hashes):
    for path in [
        ROOT / "data" / "weekends" / f"{k}.json.gz",
        ROOT / "data" / "weekends" / "index.json",
        DIR / f"{k}-Results.json",
        DIR / f"{k}-PitStops.json",
    ]:
        hashes[path.name] = sha256(path.read_bytes()).hexdigest()
    return sha256(encode(sorted(hashes.items()))).hexdigest()


def build(k):
    data, rows = phase6.align(k)
    stats = Counter()
    hashes = {}
    source = channels(k, {r["driver_number"] for r in data["drivers"]}, stats, hashes)
    payload, stops = convert_session(k, data, rows, source)
    raw = gzip.compress(encode(payload), compresslevel=3, mtime=0)
    digest = sha256(raw).hexdigest()
    cars = list(payload["cars"].values())
    summary = {
        "session": k,
        "windows": len(hashes),
        "cars": len(cars),
        "xy": sum(len(c["xy"]) for c in cars),
        "sensors": sum(len(c["sensors"]) for c in cars),
        "both": sum(bool(c["xy"] and c["sensors"]) for c in cars),
        "visits": len(rows),
        "supported": len(stops),
        "adjusted": sum(c["source"] == "realigned" for c in stops),
        "recovered": sum(c["source"] == "recovered" for c in stops),
        "bytes": len(raw),
        "sha256": digest,
    }
    OUTPUT.mkdir(parents=True, exist_ok=True)
    atomic_save(OUTPUT / f"{k}.json.gz", raw)
    atomic_save(
        OUTPUT / f"{k}.json",
        encode(
            {
                "version": VERSION,
                "session": k,
                "inputs": inputs(k, hashes),
                "summary": summary,
                "stops": stops,
                "stop_hash": sha256(encode(stops)).hexdigest(),
            }
        ),
    )
    return summary


def resume(k):
    try:
        obj = json.loads((OUTPUT / f"{k}.json").read_bytes())
        summary = obj["summary"]
        if obj.get("inputs") != inputs(
            k, {p.name: sha256(p.read_bytes()).hexdigest() for *_, p in windows(k)}
        ):
            return None
        if obj["stop_hash"] != sha256(encode(obj["stops"])).hexdigest():
            return None
        if (
            obj["version"] == VERSION
            and obj["session"] == summary["session"] == k
            and summary["sha256"]
            == sha256((OUTPUT / f"{k}.json.gz").read_bytes()).hexdigest()
        ):
            return summary
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return None


def run(keys, follow=False, rebuild=False):
    phase6.frozen()
    if not keys or len(set(keys)) != len(keys) or not set(keys) <= calendar().keys():
        raise ValueError("Expected distinct completed race sessions")
    deadline = time.monotonic() + 3600
    pending = {k: [p for *_, p in windows(k)] for k in keys}
    results = {}
    failures = []
    while pending:
        for k, paths in list(pending.items()):
            if not all(p.exists() for p in paths):
                continue
            del pending[k]
            try:
                summary = None if rebuild else resume(k)
                results[k] = summary or build(k)
                print(
                    "Reused" if summary else "Built",
                    k,
                    results[k]["both"],
                    results[k]["supported"],
                    flush=True,
                )
            except (
                ValueError,
                KeyError,
                TypeError,
                OSError,
                IndexError,
                EOFError,
            ) as exc:
                print("Failed", k, str(exc)[:170], flush=True)
                failures.append(k)
        if not follow or time.monotonic() > deadline:
            break
        if pending:
            time.sleep(10)
    if pending or failures:
        raise RuntimeError(f"Missing {list(pending)}, failed {failures}")
    if set(results) == set(calendar()):
        REPORT.mkdir(exist_ok=True, parents=True)
        phase5.save(REPORT / "sessions.csv", [results[k] for k in calendar()])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--follow", action="store_true")
    parser.add_argument("--rebuild", action="store_true")
    parser.add_argument("--sessions", nargs="+", type=int, default=list(calendar()))
    args = parser.parse_args()
    run(args.sessions, args.follow, args.rebuild)

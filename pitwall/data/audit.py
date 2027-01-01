"""Offline Phase 1 inventory. Read frozen inputs only, never fill missing values."""
import csv
import gzip
import hashlib
import json
import math
from bisect import bisect_left, bisect_right
from collections import Counter
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "reports" / "audit"
CHANNELS = ("x", "y", "speed", "throttle", "brake", "gear", "rpm")


def valid(x):
    return type(x) in (int, float) and math.isfinite(x)


def positive(x):
    return valid(x) and x > 0


def stream(rows, channel_names, max_gap):
    """Return complete observation times and counts of invalid, duplicate or stale rows."""
    times, counts = [], Counter()
    previous = None
    for row in rows:
        if not isinstance(row, list) or len(row) != len(channel_names)+1 or not valid(row[0]):
            counts["malformed"] += 1
            continue
        if previous is not None and row[0] <= previous:
            counts["unordered"] += 1
            continue
        previous = row[0]
        ok = True
        for key, value in zip(channel_names, row[1:]):
            bad = (not valid(value) or (key in ("speed", "rpm", "gear") and value < 0)
                   or (key == "throttle" and not 0 <= value <= 100)
                   or (key == "brake" and value not in (0, 1)))
            if bad:
                counts[key] += 1
                ok = False
        if ok:
            times.append(row[0])
    gaps = [b-a for a, b in zip(times, times[1:])]
    counts["gaps"] = sum(g > max_gap for g in gaps)
    counts["max_gap_ms"] = max(gaps, default=0)
    return times, counts


def covered(times, start, end, limit, xy):
    """XY needs bracketing samples. Sensors allow a prior reading up to 1 s old."""
    first = bisect_right(times, start)-1
    final = bisect_left(times, end)
    if first < 0 or (xy and final == len(times)):
        return False
    window = times[first:final+int(xy)]
    return bool(window and (xy or end-window[-1] <= limit)
                and all(b-a <= limit for a, b in zip(window, window[1:])))


def inventory(root=ROOT):
    folder = root / "data" / "weekends"
    manifest, races, drivers, issues = [], [], [], []

    def read(path):
        raw = path.read_bytes()
        if path.suffix == ".json":  # Git may check out text as CRLF on Windows.
            raw = raw.replace(b"\r\n", b"\n")
        manifest.append(dict(file=path.relative_to(root).as_posix(), bytes=len(raw),
                             sha256=hashlib.sha256(raw).hexdigest()))
        return json.loads(gzip.decompress(raw) if path.suffix == ".gz" else raw)

    calendar = read(folder / "index.json")
    outlines = read(folder / "outlines.json")
    events = sorted((s for s in calendar if s["session_name"] == "Race" and not s["is_cancelled"]),
                    key=lambda s: s["date_start"])
    if len({s["session_key"] for s in events}) != len(events):
        raise ValueError("Duplicate race session in calendar")
    for s in events:
        k = s["session_key"]
        meta = dict(year=s["year"], race=s["meeting_name"], session=k)
        data = read(folder / f"{k}.json.gz")
        path = root / "data" / "telemetry" / f"{k}.json.gz"
        trace = read(path) if path.exists() else None
        if trace is not None and trace.get("session") != k:
            raise ValueError(f"Wrong telemetry session for {k}")
        origin = datetime.fromisoformat(trace["origin"]) if trace else None
        cars = trace["cars"] if trace else {}
        roster = {r["driver_number"]: r["name_acronym"] for r in data["drivers"]}
        results = {r["driver_number"]: r for r in data["session_result"]}
        numbers = set(roster) | set(results) | {int(n) for n in cars}
        for name in ("laps", "stints", "pit", "position"):
            numbers.update(r["driver_number"] for r in data[name])
        group = []
        for n in sorted(numbers):
            ident = dict(**meta, driver=n, code=roster.get(n, "UNKNOWN"))
            car = cars.get(str(n), {})
            xy, xc = stream(car.get("xy", []), CHANNELS[:2], 1200)
            sensor, sc = stream(car.get("sensors", []), CHANNELS[2:], 1000)
            speeds, _ = stream((r[:2] for r in car.get("sensors", []) if isinstance(r, list)
                                and len(r) == 6), ("speed",), 1000)
            laps = [r for r in data["laps"] if r["driver_number"] == n]
            stints = [r for r in data["stints"] if r["driver_number"] == n]
            stops = [r for r in data["pit"] if r["driver_number"] == n]
            seen = set()
            stats = Counter()
            highest = 0
            for lap in sorted(laps, key=lambda r: datetime.fromisoformat(r["date_start"]).timestamp()
                              if r["date_start"] else math.inf):
                num = lap["lap_number"]
                flags = []
                if num in seen:
                    flags.append("duplicate")
                seen.add(num)
                if not positive(num) or not positive(lap["lap_duration"]) or not lap["date_start"]:
                    flags.append("untimed")
                if not all(positive(lap[f"duration_sector_{j}"]) for j in range(1, 4)):
                    flags.append("incomplete_sectors")
                if positive(num) and not any(r["lap_start"] <= num <= (r["lap_end"] or math.inf)
                                             and r["compound"] not in (None, "UNKNOWN") for r in stints):
                    flags.append("missing_tyre")
                if "untimed" not in flags and "duplicate" not in flags:
                    stats["timed"] += 1
                    if num < highest:
                        flags.append("lap_regression")
                    highest = max(highest, num)
                    if lap["lap_duration"] > 300:
                        flags.append("long_lap")
                    if origin:
                        start = round((datetime.fromisoformat(lap["date_start"])-origin).total_seconds()*1000)
                        end = start + round(lap["lap_duration"]*1000)
                        x = covered(xy, start, end, 1200, True)
                        y = covered(sensor, start, end, 1000, False)
                        stats["speed_laps"] += covered(speeds, start, end, 1000, False)
                        stats["xy_laps"] += x
                        stats["sensor_laps"] += y
                        stats["both_laps"] += x and y
                        if not x:
                            flags.append("xy_gap")
                        if not y:
                            flags.append("sensor_gap")
                stats.update(flags)
                if flags:
                    issues.append(dict(**ident, lap=num, flags="|".join(flags)))
            lane = [r.get("lane_duration") or r.get("pit_duration") for r in stops]
            holds = [r.get("stop_duration") for r in stops]
            row = dict(**ident, dns=int(bool(results.get(n, {}).get("dns"))),
                       lap_rows=len(laps), timed=stats["timed"], untimed=stats["untimed"],
                       lap_regression=stats["lap_regression"], duplicate=stats["duplicate"], incomplete_sectors=stats["incomplete_sectors"],
                       missing_tyre=stats["missing_tyre"], long_lap=stats["long_lap"],
                       pit_rows=len(stops), lane_times=sum(map(positive, lane)),
                       stationary_times=sum(map(positive, holds)),
                       impossible_holds=sum(positive(a) and positive(b) and b > a for a,b in zip(lane, holds)),
                       xy_rows=len(car.get("xy", [])), sensor_rows=len(car.get("sensors", [])),
                       usable_xy=len(xy), usable_sensors=len(sensor),
                       xy_laps=stats["xy_laps"], sensor_laps=stats["sensor_laps"],
                       speed_laps=stats["speed_laps"], both_laps=stats["both_laps"], xy_gaps=xc["gaps"], sensor_gaps=sc["gaps"],
                       malformed=xc["malformed"]+sc["malformed"],
                       unordered=xc["unordered"]+sc["unordered"],
                       **{"invalid_"+key: xc[key]+sc[key] for key in CHANNELS})
            group.append(row)
        drivers.extend(group)
        races.append(dict(**meta, telemetry_file=int(path.exists()),
                          outline=int(bool(outlines.get(str(k), {}).get("points"))),
                          weather=len(data["weather"]), control=len(data["race_control"]),
                          positions=len(data["position"]), results=len(results), stints=len(data["stints"]),
                          entrants=len(group), timed_drivers=sum(r["timed"] > 0 for r in group),
                          dual_drivers=sum(min(r["usable_xy"],r["usable_sensors"]) > 0 for r in group),
                          **{key:sum(r[key] for r in group) for key in group[0] if key not in ident}))
    return races, drivers, issues, manifest


def write(tables, dest=OUT):
    dest.mkdir(parents=True, exist_ok=True)
    for name, rows in zip(("races","drivers","lap_flags","inputs"),tables):
        with (dest / (name+".csv")).open("w", encoding="utf8", newline="") as out:
            if rows:
                writer = csv.DictWriter(out, fieldnames=rows[0].keys(),lineterminator="\n")
                writer.writeheader()
                writer.writerows(rows)


if __name__ == "__main__":
    tables = inventory()
    write(tables)
    print("Races, driver entries, flagged rows, input files", *(len(t) for t in tables))

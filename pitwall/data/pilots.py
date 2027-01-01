"""Offline reconciliation of FastF1/Jolpica and OpenF1 pilot sessions."""
from bisect import bisect_left
from collections import Counter
import csv
from datetime import datetime
import gzip
import hashlib
import json
from statistics import median
from io import StringIO

from pitwall.data.audit import CHANNELS, covered, positive, stream, valid
from pitwall.data.pilot_fetch import CACHE, FIELDS, PILOTS, ROOT, archive, atomic_save, validate, windows, calendar
from pitwall.data.pilot_timing import event, unique

REPORT = ROOT / "reports/pilots"


def millis(date):
    dt = datetime.fromisoformat(date)
    if dt.tzinfo is None:
        raise ValueError("UTC offset required")
    return round(dt.timestamp()*1000)


def stationary(samples, start, end):
    """Longest near-zero run bounded by moving readings within a lane visit."""
    left = bisect_left(samples, start, key=lambda row: row[0])
    right = bisect_left(samples, end, key=lambda row: row[0])
    best = None
    before = None
    previous = None
    for t, speed, *_ in samples[left:right]:
        if previous and t-previous[0] > 650:
            # Break the run at a gap. Missing samples on the approach need
            # not discard a separately bracketed stop later in the visit.
            previous = before = None
        if not valid(speed) or speed < 0:
            previous = before = None
            continue
        if speed <= 1 and previous and previous[1] > 1:
            before = (t+previous[0])/2
        if speed > 1 and before is not None:
            duration = round((t+previous[0])/2-before)
            if duration >= 500:
                best = max(best or 0, duration)
            before = None
        previous = t, speed
    return best


def index(rows, driver, lap):
    unique(rows, (driver, lap))
    return {(r[driver], r[lap]): r for r in rows}


def channels(key, drivers, stats, hashes):
    channels = {n: {ch: {} for ch in FIELDS} for n in drivers}
    for ch, a, b, path in windows(key):
        raw = path.read_bytes()
        hashes[path.name] = hashlib.sha256(raw).hexdigest()
        rows = json.loads(gzip.decompress(raw))
        validate(rows, key, ch, a, b)
        for r in rows:
            n = r["driver_number"]
            if n not in drivers:
                stats["off_roster"] += 1
                continue
            if ch == "location" and (not valid(r["x"]) or not valid(r["y"]) or not (r["x"] or r["y"])):
                stats["invalid_xy"] += 1
                continue
            ms = millis(r["date"])
            values = [r[f] for f in FIELDS[ch]]
            if ch == "car_data":
                if not valid(values[1]) or not 0 <= values[1] <= 100:
                    stats["unknown_throttle"] += 1
                    values[1] = None
                if valid(values[2]):
                    values[2] = int(values[2] > 0)
            table = channels[n][ch]
            if ms in table:
                if table[ms] != values:
                    raise ValueError(f"Conflicting {ch} samples for {key}/{n}/{ms}")
                stats["repeated"] += 1
            table[ms] = values
    return channels


def build(key):
    data = archive(key)
    timing_bytes = (CACHE / f"timing-{key}.json").read_bytes()
    timing = json.loads(timing_bytes)
    if timing["session"] != key or timing["source"] != "FastF1/Jolpica":
        raise ValueError("Wrong timing source")
    meta = dict(session=key, race=event(key)["meeting_name"], year=calendar()[key][0])
    drivers = {r["driver_number"] for r in data["drivers"]}
    if drivers != {r["driver"] for r in timing["results"]}:
        raise ValueError(f"Roster mismatch for session {key}")
    stats = Counter()
    hashes = {"timing": hashlib.sha256(timing_bytes).hexdigest(),
              "archive": hashlib.sha256((ROOT/f"data/weekends/{key}.json.gz").read_bytes()).hexdigest()}
    source = channels(key, drivers, stats, hashes)
    laps = index(data["laps"], "driver_number", "lap_number")
    alt = index(timing["laps"], "driver", "lap")
    pit = index(data["pit"], "driver_number", "lap_number")
    other = index(timing["stops"], "driver", "lap")
    comparison, visits, coverage, samples = [], [], [], {}
    for n in sorted(drivers):
        samples[n] = {ch: [[t, *v] for t,v in sorted(table.items())]
                      for ch,table in source.pop(n).items()}
        xy = samples[n]["location"]
        car = samples[n]["car_data"]
        positions = [row[0] for row in xy]
        complete, _ = stream((row[:6] for row in car), CHANNELS[2:], 1000)
        speeds = [t for t,v,*_ in car if valid(v) and v >= 0]
        counts = Counter()
        for driver, lap in sorted(laps.keys() | alt.keys()):
            if driver != n:
                continue
            r = laps.get((n,lap), {})
            t = r.get("lap_duration")
            a = round(t*1000) if positive(t) else None
            b = alt.get((n,lap), {}).get("ms")
            delta = abs(a-b) if a and b else None
            start = millis(r["date_start"]) if r.get("date_start") else None
            row = dict(session=key, driver=n, lap=lap, start_utc_ms=start, open_ms=a,
                       jolpica_ms=b, difference_ms=delta, xy=None, speed=None, sensors=None)
            if a and start:
                counts["timed"] += 1
                for name, times, limit in (("xy", positions, 1200), ("speed", speeds, 1000),
                                           ("sensors", complete, 1000)):
                    row[name] = int(covered(times, start, start+a, limit, name=="xy"))
                    counts[name] += row[name]
                counts["both"] += row["xy"] and row["sensors"]
            comparison.append(row)
        for driver, lap in sorted(pit.keys() | other.keys()):
            if driver != n:
                continue
            record = pit.get((n,lap), {})
            lane = record.get("lane_duration") or record.get("pit_duration")
            lane_ms = round(lane*1000) if positive(lane) else None
            stop = record.get("stop_duration")
            actual = round(stop*1000) if positive(stop) else None
            end = millis(record["date"]) if record.get("date") else None
            estimate = stationary(car, end-lane_ms, end) if end and lane_ms and lane_ms < 180000 else None
            visits.append(dict(session=key, driver=n, lap=lap, exit_proxy_ms=end, lane_ms=lane_ms,
                               jolpica_lane_ms=other.get((n,lap), {}).get("lane_ms"),
                               recorded_ms=actual, inferred_ms=estimate,
                               error_ms=abs(estimate-actual) if estimate and actual else None))
        coverage.append(dict(session=key, driver=n, locations=len(xy), sensors_raw=len(car),
                             **{f:counts[f] for f in ("timed","xy","speed","sensors","both")}))
    errors = [r["difference_ms"] for r in comparison if r["difference_ms"] is not None]
    holds = [r["error_ms"] for r in visits if r["error_ms"] is not None]
    summary = dict(**meta, drivers=len(drivers), matched=len(errors),
                   open_only=sum(bool(r["open_ms"] and not r["jolpica_ms"]) for r in comparison),
                   jolpica_only=sum(bool(r["jolpica_ms"] and not r["open_ms"]) for r in comparison),
                   median_delta_ms=median(errors) if errors else None, over_1s=sum(d>1000 for d in errors),
                   recorded=sum(bool(v["recorded_ms"]) for v in visits), compared=len(holds),
                   hold_mae_ms=round(sum(holds)/len(holds),1) if holds else None,
                   **{f:sum(r[f] for r in coverage) for f in list(coverage[0])[2:]},
                   **{f:stats[f] for f in ("off_roster","invalid_xy","unknown_throttle","repeated")})
    result = dict(schema=1, metadata=meta, fastf1=timing["fastf1"], inputs=hashes,
                  fields={ch:["utc_ms",*fields] for ch,fields in FIELDS.items()},
                  samples=samples, laps=comparison, visits=visits, results=timing["results"],
                  openf1=data)
    dest = CACHE / f"pilot-{key}.json.gz"
    atomic_save(dest, gzip.compress(json.dumps(result, separators=(",",":"), allow_nan=False).encode(),
                                   compresslevel=2, mtime=0))
    summary["visits"] = len(visits)
    summary["jolpica_visits_only"] = sum(v["lane_ms"] is None and v["jolpica_lane_ms"] is not None for v in visits)
    summary["with_lane_pair"] = sum(v["lane_ms"] is not None and v["jolpica_lane_ms"] is not None for v in visits)
    summary["inferred"] = sum(v["inferred_ms"] is not None for v in visits)
    summary["fastf1"] = timing["fastf1"]
    print(summary, flush=True)
    return [summary], coverage, comparison, visits


def main():
    tables = [[], [], [], []]
    for key in PILOTS:
        for dest, rows in zip(tables, build(key)):
            dest.extend(rows)
    REPORT.mkdir(parents=True, exist_ok=True)
    for name, rows in zip(("sessions", "drivers", "laps", "visits"), tables):
        out = StringIO()
        writer = csv.DictWriter(out, fieldnames=rows[0], lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
        atomic_save(REPORT / (name+".csv"), out.getvalue().encode("utf8"))


if __name__ == "__main__":
    main()

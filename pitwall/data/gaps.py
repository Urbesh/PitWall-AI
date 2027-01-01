"""Phase 3. Offline, non-destructive gap study for Phase 2 bundles."""

import csv
import gzip
import hashlib
import json
from bisect import bisect_right
from collections import Counter
from io import StringIO
from math import dist, hypot, isfinite
from statistics import mean

from pitwall.data.audit import covered
from pitwall.data.pilots import CACHE, PILOTS, ROOT, atomic_save, millis

OUT = ROOT / "reports" / "gaps"
LIMIT = {"xy": 1200, "speed": 1000}
MAX_SPAN = 1500
RULES = ((0, 450), (0, 100), (0, 1), (0, 8), (0, 20000), (0, 15))


def finite(value):
    return type(value) in (int, float) and -1e12 <= value <= 1e12 and isfinite(value)


def clean(rows, xy, counts):
    """Chronology is a hard invariant. Invalid channel values become null."""
    out = []
    prior = None
    for raw in rows:
        if (
            not isinstance(raw, list)
            or len(raw) != (4 if xy else 7)
            or type(raw[0]) is not int
            or not 0 <= raw[0] < 2**53
        ):
            raise ValueError("Invalid sample shape or timestamp")
        t = raw[0]
        if out and t <= out[-1][0]:
            if t == out[-1][0] and raw == prior:
                counts["duplicates"] += 1
                continue
            raise ValueError("Non-monotonic or conflicting observations")
        prior = raw
        row = raw.copy()
        if xy:
            if not (finite(row[1]) and finite(row[2]) and (row[1] or row[2])):
                row[1:3] = [None, None]
                counts["bad_xy"] += 1
            if not finite(row[3]):
                row[3] = None
        else:
            for i, (low, high) in enumerate(RULES, 1):
                v = row[i]
                if (
                    not finite(v)
                    or not low <= v <= high
                    or (i in (3, 4, 6) and int(v) != v)
                ):
                    counts[
                        ("speed", "throttle", "brake", "gear", "rpm", "drs")[i - 1]
                        + "_null"
                    ] += 1
                    row[i] = None
        out.append(row)
    if xy:
        # Remove only an isolated teleport with plausible immediate neighbours.
        points = [r for r in out if r[1] is not None]
        spikes = []
        for a, b, c in zip(points, points[1:], points[2:]):
            if c[0] - a[0] <= 1000 and (
                dist(a[1:3], b[1:3]) > max(1000, 3 * (b[0] - a[0]))
                and dist(b[1:3], c[1:3]) > max(1000, 3 * (c[0] - b[0]))
                and dist(a[1:3], c[1:3]) <= 1.5 * (c[0] - a[0])
            ):
                spikes.append(b)
        for b in spikes:
            b[1:3] = [None, None]
        counts["spikes"] += len(spikes)
    return out


def context(data, driver):
    """Whole laps including pit entry or exit are too ambiguous to fill."""
    red = [
        millis(r["date"])
        for r in data["openf1"]["race_control"]
        if r["flag"] == "RED" and r["scope"] == "Track" and r["date"]
    ]
    pit = {
        n
        for r in data["visits"]
        if r["driver"] == driver
        for n in (r["lap"], r["lap"] + 1)
    }
    pit.update(
        r["lap_number"]
        for r in data["openf1"]["laps"]
        if r["driver_number"] == driver and r["is_pit_out_lap"]
    )
    laps = []
    for r in data["laps"]:
        if r["driver"] != driver or not r["start_utc_ms"] or not r["open_ms"]:
            continue
        a = r["start_utc_ms"]
        b = a + r["open_ms"]
        reason = ""
        if r["open_ms"] > 300000 or any(a - 600000 <= t <= b for t in red):
            reason = "suspension_or_long_lap"
        elif r["lap"] in pit:
            reason = "pit_lap"
        laps.append((a, b, r["lap"], reason))
    laps.sort()
    starts = [r[0] for r in laps]

    def blocked(a, b):
        i = bisect_right(starts, a) - 1
        if i < 0 or b >= laps[i][1] or (i + 1 < len(laps) and b >= starts[i + 1]):
            return "outside_or_crossing"
        if i and a < laps[i - 1][1]:
            return "overlap"
        return laps[i][3]

    return laps, blocked


def reject(ch, prev, left, right, nxt):
    dt = right[0] - left[0]
    if dt <= LIMIT[ch] or dt > MAX_SPAN:
        return "span"
    if (
        not prev
        or not nxt
        or not (0 < left[0] - prev[0] <= 650 and 0 < nxt[0] - right[0] <= 650)
    ):
        return "weak_support"
    if ch == "speed":
        if any(
            r[1] < 40 or r[3] != 0 or r[4] is None or r[4] < 1
            for r in (prev, left, right, nxt)
        ):
            return "braking_or_slow"
        if left[4] != right[4] or abs(right[1] - left[1]) > 15:
            return "shift_or_change"
        if max(abs(left[1] - prev[1]), abs(right[1] - nxt[1])) > 10:
            return "speed_change"
    else:
        x, y = right[1] - left[1], right[2] - left[2]
        length = hypot(x, y)
        if not 0.1 * dt <= length <= 1.5 * dt:
            return "movement"
        for a, b in ((prev, left), (right, nxt)):
            u, v = b[1] - a[1], b[2] - a[2]
            size = hypot(u, v)
            if (
                not 0.1 * (b[0] - a[0]) <= size <= 2 * (b[0] - a[0])
                or x * u + y * v < 0.98 * length * size
            ):
                return "turn_or_jump"
    return ""


def interpolate(a, b, t, width):
    if width not in (1, 2) or not a[0] < t < b[0]:
        raise ValueError("No extrapolation")
    f = (t - a[0]) / (b[0] - a[0])
    return [a[i] + f * (b[i] - a[i]) for i in range(1, width + 1)]


def gaps(rows, ch, blocked, driver):
    for i in range(1, len(rows)):
        a, b = rows[i - 1], rows[i]
        span = b[0] - a[0]
        if span <= LIMIT[ch]:
            continue
        prev = rows[i - 2] if i >= 2 else None
        nxt = rows[i + 1] if i + 1 < len(rows) else None
        reason = (
            "span"
            if span > MAX_SPAN
            else (blocked(a[0], b[0]) or reject(ch, prev, a, b, nxt))
        )
        if not reason:
            reason = blocked(prev[0], nxt[0])
        t = (a[0] + b[0]) // 2
        yield {
            "driver": driver,
            "channel": ch,
            "start": a[0],
            "end": b[0],
            "span": span,
            "reason": reason or "interpolated",
            "time": t if not reason else None,
            "estimate": None
            if reason
            else interpolate(a, b, t, 2 if ch == "xy" else 1),
        }


def masked(rows, ch, blocked):
    """Hide blocks of contiguous readings. No hidden value enters the estimator."""
    width = 2 if ch == "xy" else 1
    for i in range(1, len(rows) - 3, 17):
        j = i + 2
        while j < len(rows) - 1 and rows[j][0] - rows[i][0] <= LIMIT[ch]:
            j += 1
        if j >= len(rows) - 1 or any(
            rows[k][0] - rows[k - 1][0] > 650 for k in range(i + 1, j + 1)
        ):
            continue
        a, b = rows[i], rows[j]
        if b[0] - a[0] > MAX_SPAN or blocked(rows[i - 1][0], rows[j + 1][0]):
            continue
        if reject(ch, rows[i - 1], a, b, rows[j + 1]):
            yield None
            continue
        for row in rows[i + 1 : j]:
            actual = row[1 : width + 1]
            estimate = interpolate(a, b, row[0], width)
            yield dist(actual, estimate), dist(actual, a[1 : width + 1])


def analyze(data, key):
    if data["schema"] != 1 or data["metadata"]["session"] != key:
        raise ValueError("Unexpected pilot bundle")
    if data["fields"] != {
        "location": ["utc_ms", "x", "y", "z"],
        "car_data": ["utc_ms", "speed", "throttle", "brake", "n_gear", "rpm", "drs"],
    }:
        raise ValueError("Unexpected channel order")
    roster = {str(r["driver"]) for r in data["results"]}
    if not roster or set(data["samples"]) != roster:
        raise ValueError("Incomplete roster")
    seen = set()
    for r in data["laps"]:
        ident = r["driver"], r["lap"]
        if ident in seen or r["session"] != key or str(r["driver"]) not in roster:
            raise ValueError("Duplicate or mismatched lap")
        seen.add(ident)
        if r["open_ms"] is not None and (
            type(r["open_ms"]) is not int or r["open_ms"] <= 0
        ):
            raise ValueError("Invalid lap duration")
    entries, intervals, scores = [], [], []
    errors = {"xy": [], "speed": []}
    skipped = Counter()
    for number, car in sorted(data["samples"].items(), key=lambda item: int(item[0])):
        n = int(number)
        counts = Counter()
        laps, blocked = context(data, n)
        clean_xy = clean(car["location"], True, counts)
        clean_car = clean(car["car_data"], False, counts)
        car["location"], car["car_data"] = clean_xy, clean_car
        coverage = {}
        for ch, records in (("xy", clean_xy), ("speed", clean_car)):
            valid = [r for r in records if r[1] is not None]
            events = list(gaps(valid, ch, blocked, n))
            intervals.extend(events)
            inserted = [e["time"] for e in events if e["estimate"] is not None]
            counts[ch + "_gaps"] = len(events)
            counts[ch + "_filled"] = len(inserted)
            counts[ch + "_longest_ms"] = max((e["span"] for e in events), default=0)
            raw = [r[0] for r in valid]
            for suffix, times in (
                ("clean", raw),
                ("augmented", sorted(raw + inserted)),
            ):
                coverage[ch + "_" + suffix] = {
                    num
                    for a, b, num, _ in laps
                    if covered(times, a, b, LIMIT[ch], ch == "xy")
                }
            for error in masked(valid, ch, blocked):
                if error is None:
                    skipped[ch] += 1
                else:
                    errors[ch].append(error)
        full = [row[0] for row in clean_car if None not in row[1:6]]
        full_laps = {num for a, b, num, _ in laps if covered(full, a, b, 1000, False)}
        for suffix in ("clean", "augmented"):
            coverage["full_" + suffix] = coverage["xy_" + suffix] & full_laps
            coverage["paired_" + suffix] = (
                coverage["xy_" + suffix] & coverage["speed_" + suffix]
            )
        entries.append(
            dict(
                session=key,
                driver=n,
                timed=len(laps),
                **{name: len(l) for name, l in coverage.items()},
                **{
                    f: counts[f]
                    for f in (
                        "xy_gaps",
                        "xy_filled",
                        "xy_longest_ms",
                        "speed_gaps",
                        "speed_filled",
                        "speed_longest_ms",
                        "bad_xy",
                        "spikes",
                        "speed_null",
                        "gear_null",
                        "throttle_null",
                        "brake_null",
                        "rpm_null",
                        "drs_null",
                        "duplicates",
                    )
                },
            )
        )
    for ch, pairs in errors.items():
        values = sorted(p[0] for p in pairs)
        scores.append(
            {
                "session": key,
                "channel": ch,
                "points": len(values),
                "rejected_blocks": skipped[ch],
                "mae": round(mean(values), 3) if values else None,
                "hold_mae": round(mean(p[1] for p in pairs), 3) if values else None,
                "p95": round(values[(95 * len(values) - 1) // 100], 3)
                if values
                else None,
                "worst": round(max(values), 3) if values else None,
            }
        )
    return entries, intervals, scores


def main():
    dest = CACHE / "phase3"
    dest.mkdir(exist_ok=True)
    OUT.mkdir(parents=True, exist_ok=True)
    drivers, validation, reasons, inputs = [], [], [], []
    for key in PILOTS:
        raw = (CACHE / f"pilot-{key}.json.gz").read_bytes()
        data = json.loads(gzip.decompress(raw))
        rows, events, scores = analyze(data, key)
        drivers.extend(rows)
        validation.extend(scores)
        groups = Counter((e["channel"], e["reason"]) for e in events)
        reasons.extend(
            {"session": key, "channel": c, "reason": r, "count": v}
            for (c, r), v in sorted(groups.items())
        )
        digest = hashlib.sha256(raw).hexdigest()
        overlay = {
            "schema": 1,
            "session": key,
            "source_sha256": digest,
            "fields": data["fields"],
            "cleaned": data["samples"],
            "intervals": events,
        }
        result = gzip.compress(
            json.dumps(overlay, allow_nan=False, separators=(",", ":")).encode(),
            compresslevel=2,
            mtime=0,
        )
        atomic_save(dest / f"{key}.json.gz", result)
        inputs.append(
            {
                "session": key,
                "source_sha256": digest,
                "output_sha256": hashlib.sha256(result).hexdigest(),
            }
        )
        print(key, len(events), scores, flush=True)
        del overlay, data
    for name, rows in (
        ("drivers", drivers),
        ("validation", validation),
        ("reasons", reasons),
        ("manifest", inputs),
    ):
        buf = StringIO()
        writer = csv.DictWriter(buf, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
        atomic_save(OUT / (name + ".csv"), buf.getvalue().encode())


if __name__ == "__main__":
    main()

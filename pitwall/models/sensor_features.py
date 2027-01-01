"""Construct a conditional forecast at each driver's own lap crossing."""

import itertools
import json
import math
from bisect import bisect_right
from collections import defaultdict
from hashlib import sha256
from statistics import median, pstdev

import pandas as pd

from pitwall.data.lap_sensors import LOCAL, SIGNALS, VERSION, inventory
from pitwall.data.phase7 import OUTPUT, encode
from pitwall.data.pilot_fetch import ROOT, archive, calendar
from pitwall.data.pilots import millis
from pitwall.strategy.live import control_periods

TYRES = ("SOFT", "MEDIUM", "HARD", "INTERMEDIATE", "WET")
TIMING = (
    "lap",
    "age",
    "pace",
    "last_change",
    "recent_delta",
    "spread",
    "field_delta",
    "crossing_gap",
    "track_c",
    "air_c",
    "rain",
    *TYRES,
)
SENSOR = (*SIGNALS, *("delta_" + k for k in SIGNALS))
HORIZON = 5


def number(x):
    return type(x) in (int, float) and math.isfinite(x)


def feature_row(history, field, gap, weather, compound, age):
    """Only past/current completed laps, no next-lap fields."""
    a, b, r = history
    pace = r["pace"]
    known = weather if weather and 0 <= r["end"] - weather["at"] <= 180000 else {}
    out = {
        "lap": r["lap"],
        "pace": pace,
        "age": age,
        "last_change": pace - b["pace"],
        "recent_delta": pace - (a["pace"] + b["pace"]) / 2,
        "spread": pstdev([a["pace"], b["pace"], pace]),
        "field_delta": pace - field,
        "crossing_gap": gap,
        "track_c": known.get("track_temperature"),
        "air_c": known.get("air_temperature"),
        "rain": known.get("rainfall"),
    }
    out.update({t: int(compound == t) for t in TYRES})
    for name in SIGNALS:
        x, y, z = (h[name] for h in history)
        out[name] = z
        out["delta_" + name] = (
            z - (x + y) / 2 if all(number(v) for v in (x, y, z)) else None
        )
    return out


def candidate_rows(k, data, sensors):
    laps = {}
    changes = defaultdict(list)
    for st in data["stints"]:
        if st["lap_start"]:
            changes[st["driver_number"]].append(st)
    pits = {(r["driver_number"], r["lap_number"]) for r in data["pit"]}
    outlaps = {
        (r["driver_number"], r["lap_number"])
        for r in data["laps"]
        if r["is_pit_out_lap"]
    }
    excluded = pits | outlaps
    seen = set()
    for row in sensors:
        n, i = row["driver"], row["lap"]
        if (n, i) in seen:
            raise ValueError("Duplicate driver lap")
        seen.add((n, i))
        duration = (row["end"] - row["start"]) / 1000
        if not 40 <= duration <= 240 or i < 2 or (n, i) in excluded:
            continue
        st = max(
            (s for s in changes[n] if s["lap_start"] <= i),
            key=lambda r: r["lap_start"],
            default=None,
        )
        if not st or st["compound"] not in TYRES or i == st["lap_start"]:
            continue
        laps[n, i] = dict(row, st=st, pace=duration)
    weather = sorted(
        [dict(r, at=millis(r["date"])) for r in data["weather"] if r["date"]],
        key=lambda r: r["at"],
    )
    wt = [r["at"] for r in weather]
    events = [
        r
        for r in data["race_control"]
        if r.get("date")
        and r.get("flag") not in ("CHEQUERED", "CHECKERED")
        and (r.get("message") or "").strip().upper() != "SESSION FINISHED"
    ]
    windows, flag = control_periods(events, max(s["end"] for s in sensors), millis)
    crossings = {}
    field = []
    result = []
    for r in sorted(laps.values(), key=lambda x: (x["end"], x["driver"])):
        n, i, end = r["driver"], r["lap"], r["end"]
        field = [(t, v) for t, v in field if t > end - 300000]
        field.append((end, r["pace"]))
        gap = (end - crossings[i]) / 1000 if i in crossings else None
        crossings[i] = end
        st = r["st"]
        age = st["tyre_age_at_start"]
        if not number(age) or not 0 <= age <= 150:
            continue
        history = [laps.get((n, j)) for j in range(i - 2, i + 1)]
        if any(not h or h["st"] is not st for h in history):
            continue
        if any(
            a["end"] >= b["end"] or abs(a["end"] - b["start"]) > 1000
            for a, b in itertools.pairwise(history)
        ):
            continue
        index = bisect_right(wt, end)
        features = feature_row(
            history,
            median(v for _, v in field),
            gap,
            weather[index - 1] if index else {},
            st["compound"],
            age + i - st["lap_start"],
        )
        # All future information below is for label eligibility and subgroup reporting only.
        future = [laps.get((n, j)) for j in range(i + 1, i + HORIZON + 1)]
        if any(not h or h["st"] is not st for h in future):
            continue
        if any(
            a["end"] >= b["end"] or abs(a["end"] - b["start"]) > 1000
            for a, b in zip([r, *future[:-1]], future, strict=True)
        ):
            continue
        if (n, i + HORIZON + 1) in outlaps:
            continue
        finish = future[-1]["end"]
        start = history[0]["start"]
        dry = (
            flag != "UNKNOWN"
            and st["compound"] in TYRES[:3]
            and features["rain"] == 0
            and not any(w.start < finish and w.end > start for w in windows)
            and all(
                w.get("rainfall") == 0
                for w in weather[bisect_right(wt, start) : bisect_right(wt, finish)]
            )
        )
        result.append(
            dict(
                session=k,
                driver=n,
                decision=end,
                target_at=finish,
                change=future[-1]["pace"] - r["pace"],
                dry_green=dry,
                coverage=r["coverage"],
                **features,
            )
        )
    return result


def dataset():
    rows = []
    for meta in inventory():
        k = int(meta["session"])
        cached = json.loads((LOCAL / f"laps-{k}.json").read_bytes())
        if cached.get("checksum") != sha256(encode(cached["rows"])).hexdigest():
            raise ValueError(f"Damaged lap summaries for {k}")
        raw = (OUTPUT / f"{k}.json.gz").read_bytes()
        if (
            cached["session"] != k
            or sha256(raw).hexdigest() != meta["sha256"]
            or cached["signature"]
            != sha256(
                raw
                + (ROOT / "data" / "weekends" / f"{k}.json.gz").read_bytes()
                + str(VERSION).encode()
            ).hexdigest()
        ):
            raise ValueError(f"Refresh lap summaries for {k}")
        sample = candidate_rows(k, archive(k), cached["rows"])
        if not sample:
            raise ValueError(f"No eligible examples for {k}")
        rows.extend(sample)
    frame = pd.DataFrame(rows)
    if frame.duplicated(["session", "driver", "lap"]).any() or set(
        frame.session
    ) != set(calendar()):
        raise ValueError("Incomplete or duplicate rows")
    return frame

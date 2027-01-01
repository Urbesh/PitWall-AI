"""Conservative historical clock alignment. Uses no stationary duration labels."""

import re
from collections import defaultdict
from datetime import UTC, datetime, time
from decimal import Decimal

from pitwall.data.pilots import millis

DAY = 86400000


def duration(value):
    if not re.fullmatch(r"(?:[0-9]{1,4}:){0,2}[0-9]{1,5}(?:[.][0-9]{1,3})?", value):
        raise ValueError("Invalid duration")
    parts = value.split(":")
    seconds = Decimal(parts[-1])
    if (len(parts) > 1 and seconds >= 60) or (len(parts) == 3 and int(parts[1]) >= 60):
        raise ValueError("Invalid clock component")
    total = sum(int(x) * 60**i for i, x in enumerate(reversed(parts[:-1]), 1)) + seconds
    if not 0 < total <= 86400:
        raise ValueError("Invalid duration")
    return round(total * 1000)


def utc_entry(clock, offset, anchor):
    if not re.fullmatch(r"[+-]?(?:0[0-9]|1[0-4]):[0-5][0-9]:00", offset):
        raise ValueError("Invalid timezone offset")
    local = time.fromisoformat(clock)
    if local.tzinfo or local.microsecond or len(clock) != 8:
        raise ValueError("Expected local hh:mm:ss")
    zone = datetime.fromisoformat(
        "2000-01-01T00:00:00"
        + (offset if offset.startswith(("-", "+")) else "+" + offset)
    ).tzinfo
    date = datetime.fromtimestamp(anchor / 1000, UTC).date()
    base = round(datetime.combine(date, local, zone).timestamp() * 1000)
    return min([base - DAY, base, base + DAY], key=lambda t: abs(t - anchor))


def decide(end, lane, start, other, anchor):
    """Return status and proposed exit. A conflict never silently moves a plausible clock."""
    if lane is not None and lane <= 0:
        raise ValueError("Invalid lane length")
    if start is None or other is None:
        return "open_only", end
    if lane is not None and abs(lane - other) > 250:
        return "duration_conflict", None
    candidate = start + other + 500
    if end is not None and abs(end - candidate) <= 2000:
        return "agreement", end
    if (
        anchor is None
        or not 5000 <= other < 180000
        or not start - 2000 <= anchor <= candidate + 2000
    ):
        return "unresolved", None
    if end is None:
        return "recovered", candidate
    if (
        lane
        and abs(end - candidate) > 10000
        and not end - lane - 2000 <= anchor <= end + 2000
    ):
        return "realigned", candidate
    return "unresolved", None


def align(k, data, pits, results, offset):
    ids = {r["Driver"]["driverId"]: int(r["number"]) for r in results}
    if len(ids) != len(results) or len(set(ids.values())) != len(ids):
        raise ValueError("Ambiguous race roster")
    grouped = defaultdict(list)
    opened = defaultdict(list)
    laps = defaultdict(list)
    for p in pits:
        grouped[ids[p["driverId"]], int(p["lap"])].append(p)
    for p in data["pit"]:
        opened[p["driver_number"], p["lap_number"]].append(p)
    for r in data["laps"]:
        if r.get("is_pit_out_lap") and r.get("date_start"):
            laps[r["driver_number"], r["lap_number"] - 1].append(
                millis(r["date_start"])
            )
    rows = []
    for key in sorted(grouped.keys() | opened.keys()):
        n, lap = key
        o = opened[key]
        j = grouped[key]
        anchor = laps[key][0] if len(laps[key]) == 1 else None
        end = lane = start = other = truth = None
        if len(o) == 1:
            r = o[0]
            end = millis(r["date"]) if r.get("date") else None
            lane = (
                round((r.get("lane_duration") or r.get("pit_duration") or 0) * 1000)
                or None
            )
            truth = round((r.get("stop_duration") or 0) * 1000) or None
        if len(j) == 1:
            other = duration(j[0]["duration"]) if j[0].get("duration") else None
            if (anchor or end) and j[0].get("time"):
                start = utc_entry(j[0]["time"], offset, anchor or end)
        if len(o) > 1 or len(j) > 1 or len(laps[key]) > 1:
            status, proposal = "duplicate", None
        elif j and (start is None or other is None) and end is None:
            status, proposal = "unresolved", None
        else:
            status, proposal = decide(end, lane, start, other, anchor)
        rows.append(
            {
                "session": k,
                "driver": n,
                "lap": lap,
                "exit_proxy_ms": end,
                "lane_ms": lane,
                "recorded_ms": truth,
                "anchor_ms": anchor,
                "entry_ms": start,
                "other_ms": other,
                "status": status,
                "proposal_ms": proposal,
            }
        )
    return rows

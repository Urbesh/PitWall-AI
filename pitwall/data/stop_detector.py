"""Offline pit-lane inference. No recorded stop labels enter the detector."""

import itertools
import math
import re
from dataclasses import dataclass, replace

BRIDGE_MS = 1250
EDGE_MS = 1000
NORMAL_MS = 650
MAX_LANE_MS = 180000
MAX_STOP_MS = 60000


@dataclass(frozen=True)
class Finding:
    kind: str
    reason: str
    quality: str = "unknown"
    duration_ms: int | None = None
    lower_ms: int | None = None
    upper_ms: int | None = None
    bridged: int = 0
    spikes: int = 0
    max_gap_ms: int | None = None
    penalty: str | None = None


def detect(samples, entry, exit_at, *, suspension=False):
    """Samples are (UTC milliseconds, km/h) pairs inside [entry, exit_at)."""
    if entry is None or exit_at is None:
        return Finding("unknown", "no_window")
    if (
        type(entry) is not int
        or type(exit_at) is not int
        or not 0 <= entry < exit_at < 2**53
    ):
        return Finding("unknown", "invalid_window")
    if suspension:
        return Finding("suspension", "red_flag")
    if exit_at - entry >= MAX_LANE_MS:
        return Finding("garage_candidate", "long_lane")
    clean = []
    for row in samples:
        if not isinstance(row, (list, tuple)) or len(row) != 2:
            return Finding("unknown", "bad_sample")
        t, v = row
        if type(t) is not int or not entry <= t < exit_at:
            return Finding("unknown", "bad_clock")
        if type(v) not in (int, float) or not 0 <= v <= 450 or not math.isfinite(v):
            return Finding("unknown", "bad_speed")
        if clean and clean[-1] == (t, v):
            continue
        if clean and clean[-1][0] >= t:
            return Finding("unknown", "bad_clock")
        clean.append((t, v))
    if len(clean) < 4:
        return Finding("unknown", "sparse")
    times = [entry] + [t for t, _ in clean] + [exit_at]
    gap = max(b - a for a, b in itertools.pairwise(times))

    def abstain(reason):
        return Finding("unknown", reason, max_gap_ms=gap)

    zero = [i for i, (_, speed) in enumerate(clean) if speed <= 1]
    if not zero:
        if (
            gap <= EDGE_MS
            and min(v for _, v in clean) >= 20
            and exit_at - entry >= 5000
        ):
            return Finding("moving_only", "continuous_motion", "medium", max_gap_ms=gap)
        return abstain("no_clear_stop")
    first, last = zero[0], zero[-1]
    if first == 0 or last == len(clean) - 1:
        return abstain("unbounded")
    if len(zero) < 3:
        return abstain("too_few_stationary")
    if gap > BRIDGE_MS:
        return abstain("outage")
    left = clean[first][0] - clean[first - 1][0]
    right = clean[last + 1][0] - clean[last][0]
    if max(left, right) > EDGE_MS:
        return abstain("uncertain_boundary")
    bridges = spikes = 0
    for i in range(first + 1, last + 1):
        if clean[i][0] - clean[i - 1][0] > NORMAL_MS:
            if max(clean[i][1], clean[i - 1][1]) > 1:
                return abstain("ambiguous_gap")
            bridges += 1
        if clean[i][1] > 1:
            if (
                clean[i][1] > 6
                or clean[i - 1][1] > 1
                or clean[i + 1][1] > 1
                or clean[i + 1][0] - clean[i - 1][0] > NORMAL_MS
            ):
                return abstain("multiple_runs")
            spikes += 1
    if bridges > 2 or spikes > 1:
        return abstain("fragmented")
    lower = clean[last][0] - clean[first][0]
    upper = lower + left + right
    duration = (lower + upper + 1) // 2
    if lower < 500 or duration > MAX_STOP_MS:
        return abstain("atypical_duration")
    quality = "high"
    if bridges or spikes or gap > NORMAL_MS or left + right > 900:
        quality = "medium"
    if bridges + spikes > 1 or max(left, right) > NORMAL_MS:
        quality = "low"
    kind = "extended_stop" if duration >= 15000 else "stationary"
    return Finding(
        kind, "bounded", quality, duration, lower, upper, bridges, spikes, gap
    )


# Require explicit issue and served notices. A delay or a long stop alone is
# insufficient evidence of a penalty. Match on number, wording and interval.
PENALTY = re.compile(
    r"\b(DRIVE THROUGH|(?:[0-9]+ SECOND )?STOP (?:AND )?GO|[0-9]+ SECOND TIME) PENALTY FOR CAR ([0-9]+)\b"
)


def penalties(notices, visits):
    """visits holds (driver, entry, exit, Finding). Return new findings."""
    results = [v[3] for v in visits]
    issued = {}
    for timestamp, message in sorted(notices):
        text = " ".join(message.upper().replace("-", " ").replace("/", " ").split())
        match = PENALTY.search(text)
        if not match or not text.startswith("FIA STEWARDS:"):
            continue
        name, number = match.groups()
        number = int(number)
        key = (number, name)
        if "PENALTY SERVED" not in text:
            if text.startswith("FIA STEWARDS: " + match.group(0)):
                issued.setdefault(key, set()).add(timestamp)
            continue
        starts = issued.pop(key, set())
        if len(starts) != 1:
            continue
        start = next(iter(starts))
        candidates = []
        for i, (driver, a, b, f) in enumerate(visits):
            if (
                driver != number
                or a is None
                or b is None
                or not start <= a < b <= timestamp + 1000
            ):
                continue
            if name == "DRIVE THROUGH":
                if f.kind == "moving_only":
                    candidates.append(i)
            elif f.duration_ms is not None:
                seconds = int(name.split()[0]) if name[0].isdigit() else 10
                if f.upper_ms >= seconds * 1000:
                    candidates.append(i)
        if len(candidates) == 1:
            i = candidates[0]
            label = (
                "drive_through"
                if name == "DRIVE THROUGH"
                else "stop_go"
                if "STOP" in name
                else "time_penalty"
            )
            results[i] = replace(results[i], penalty=label)
    return results


def reconstruct(samples, windows, notices, reds):
    """Read only visit keys, approximate clocks and raw speed. No target data."""
    from bisect import bisect_left
    from operator import itemgetter

    visits = []
    checked = set()
    for n, entry, end in windows:
        rows = samples.get(str(n), {}).get("car_data", [])
        if n not in checked:
            previous = -1
            for row in rows:
                if len(row) < 2 or type(row[0]) is not int or row[0] <= previous:
                    raise ValueError("Malformed or unordered car stream")
                previous = row[0]
            checked.add(n)
        pairs = []
        suspension = False
        if entry is not None and end is not None:
            i = bisect_left(rows, entry, key=itemgetter(0))
            j = bisect_left(rows, end, key=itemgetter(0))
            pairs = [(r[0], r[1]) for r in rows[i:j]]
            suspension = any(entry - 120000 <= t <= end for t in reds)
        visits.append((n, entry, end, detect(pairs, entry, end, suspension=suspension)))
    return penalties(notices, visits)

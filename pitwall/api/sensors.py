"""Discover optional local sensor replays without importing the research stack."""

import json
from functools import lru_cache
from hashlib import sha256

from pitwall.paths import ROOT, TELEMETRY

DIRECTORY = ROOT / ".pilot-cache" / "replay"


def verified_cues(rows):
    result = {}
    for row in rows:
        if not isinstance(row, dict) or not all(
            type(row.get(k)) is int
            for k in ("driver", "lap", "entry", "end", "centre", "hold")
        ):
            raise ValueError("Malformed pit timing")
        key = row["driver"], row["lap"]
        start, end, centre, hold = row["entry"], row["end"], row["centre"], row["hold"]
        if (
            key in result
            or min(key) < 1
            or not 5000 <= end - start < 180000
            or not 0 < hold < end - start
            or not start < centre - hold // 2 < centre + (hold + 1) // 2 < end
            or row["source"] not in ("realigned", "recovered", "agreement", "open_only")
            or row["quality"] not in ("high", "medium")
        ):
            raise ValueError("Unsafe pit timing")
        result[key] = row
    return result


@lru_cache(maxsize=96)
def verified(key, path, meta, signature):
    record = json.loads(meta.read_bytes())
    summary = record["summary"]
    if (
        record["version"] != 1
        or record["session"] != key
        or summary["session"] != key
        or summary["bytes"] != signature[0]
        or sha256(path.read_bytes()).hexdigest() != summary["sha256"]
    ):
        return None
    stops = record["stops"]
    if (
        sha256(json.dumps(stops, separators=(",", ":")).encode()).hexdigest()
        != record["stop_hash"]
    ):
        return None
    return path, verified_cues(stops)


def pack(key):
    path = DIRECTORY / f"{key}.json.gz"
    meta = DIRECTORY / f"{key}.json"
    try:
        a, b = path.stat(), meta.stat()
        return verified(
            key, path, meta, (a.st_size, a.st_mtime_ns, b.st_size, b.st_mtime_ns)
        )
    except (OSError, ValueError, TypeError, KeyError):
        return None


def sensor_file(key, legacy):
    result = pack(key)
    if result:
        return result[0]
    path = TELEMETRY / f"{key}.json.gz"
    if key in legacy and path.is_file():
        return path
    return None

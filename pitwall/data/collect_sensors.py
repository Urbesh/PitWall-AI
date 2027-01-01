"""Batch the Phase 2 sensor windows, preserving their half-open boundaries."""

import gzip
import json
import time
import zlib
from concurrent.futures import ThreadPoolExecutor
from threading import Lock

import requests

from pitwall.data.pilot_fetch import FIELDS, atomic_save, calendar, validate, windows

lock = Lock()
next_request = 0.0


def pace(delay=0):
    global next_request
    with lock:
        if delay:
            next_request = max(next_request, time.monotonic() + delay)
            return
        time.sleep(max(0, next_request - time.monotonic()))
        next_request = time.monotonic() + 2.1


def split(rows, k, ch, batch):
    from bisect import bisect_right
    from datetime import datetime

    starts = [a for a, _, _ in batch]
    validate(rows, k, ch, starts[0], batch[-1][1])
    parts = [[] for _ in batch]
    for row in rows:
        parts[bisect_right(starts, datetime.fromisoformat(row["date"])) - 1].append(row)
    for (a, b, _), part in zip(batch, parts, strict=True):
        validate(part, k, ch, a, b)
    return parts


def task(job):
    k, ch, batch = job
    a, b = batch[0][0], batch[-1][1]
    url = f"https://api.openf1.org/v1/{ch}?session_key={k}&date>={a:%Y-%m-%dT%H:%M:%S}&date<{b:%Y-%m-%dT%H:%M:%S}"
    try:
        pace()
        with requests.get(url, timeout=(12, 100)) as response:
            if response.status_code == 429:
                wait = response.headers.get("Retry-After", "")
                pace(max(60, int(wait) if wait.isdigit() else 60))
            response.raise_for_status()
            parts = split(response.json(), k, ch, batch)
        for (_, _, path), part in zip(batch, parts, strict=True):
            path.parent.mkdir(parents=True, exist_ok=True)
            atomic_save(
                path,
                gzip.compress(
                    json.dumps(part, separators=(",", ":")).encode(),
                    compresslevel=2,
                    mtime=0,
                ),
            )
        print("OK", k, ch, a, len(batch), sum(map(len, parts)), flush=True)
        return True
    except (requests.RequestException, OSError, ValueError, TypeError, KeyError) as exc:
        print("Retry", k, ch, a, str(exc)[:110], flush=True)
        return False


def usable(path, k, ch, a, b):
    try:
        rows = json.loads(gzip.decompress(path.read_bytes()))
        validate(rows, k, ch, a, b)
        return True
    except (OSError, ValueError, TypeError, EOFError, zlib.error):
        return False


def jobs(size, verify=False):
    for k in calendar():
        entries = list(windows(k))
        for ch in FIELDS:
            batch = []
            for channel, a, b, path in entries:
                if channel != ch:
                    continue
                if path.exists() and (not verify or usable(path, k, ch, a, b)):
                    if batch:
                        yield k, ch, batch
                    batch = []
                    continue
                batch.append((a, b, path))
                if len(batch) == size:
                    yield k, ch, batch
                    batch = []
            if batch:
                yield k, ch, batch


def main():
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--verify",
        action="store_true",
        help="Recheck existing windows and fetch damaged files again",
    )
    args = parser.parse_args()
    with ThreadPoolExecutor(max_workers=4) as pool:
        for size in (3, 1, 1):
            pending = list(jobs(size, args.verify))
            print("Pending", len(pending), flush=True)
            if all(list(pool.map(task, pending))):
                return
    raise RuntimeError("Missing sensor windows. Inspect logs and resume.")


if __name__ == "__main__":
    main()

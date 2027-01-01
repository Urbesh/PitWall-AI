"""Repeatable Phase 4 collection, verification and held-out evaluation."""

import argparse
import csv
import gzip
import json
import zlib
from hashlib import sha256
from io import StringIO
from pathlib import Path
from statistics import median

from pitwall.data import gaps, lake
from pitwall.data.holdout import GAP_SHA, HOLDOUT
from pitwall.data.pilot_fetch import (
    CACHE,
    PILOTS,
    ROOT,
    atomic_save,
    calendar,
    fetch,
    windows,
)
from pitwall.data.pilot_timing import collect, configure
from pitwall.data.pilots import build

OUT = ROOT / "reports/validation"
EXPERIMENT = CACHE / "validation"


def frozen():
    # Match the original Windows hash even on LF checkouts.
    source = (
        Path(gaps.__file__).read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")
    )
    if sha256(source).hexdigest() != GAP_SHA:
        raise ValueError("The Phase 3 algorithm changed. Version a new experiment.")
    if set(PILOTS).intersection(HOLDOUT) or len(set(HOLDOUT)) != 4:
        raise ValueError("Pilot and holdout sessions must be distinct")


def report(name, rows):
    if not rows:
        raise ValueError("Empty report")
    OUT.mkdir(parents=True, exist_ok=True)
    buf = StringIO()
    writer = csv.DictWriter(buf, fieldnames=rows[0], lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    atomic_save(OUT / (name + ".csv"), buf.getvalue().encode())


def inputs(key):
    files = {p.name: p for _, _, _, p in windows(key)}
    files.update(
        archive=ROOT / f"data/weekends/{key}.json.gz",
        timing=CACHE / f"timing-{key}.json",
    )
    return {name: lake.digest(path) for name, path in files.items()}


def collect_race(key):
    import requests

    ff = configure()
    from fastf1.ergast import Ergast

    path = CACHE / f"timing-{key}.json"
    try:
        timing = json.loads(path.read_bytes())
        if (
            timing["session"] != key
            or timing["source"] != "FastF1/Jolpica"
            or not all(
                isinstance(timing[name], list) and timing[name]
                for name in ("laps", "results", "stops")
            )
        ):
            raise ValueError("Invalid timing cache")
    except (OSError, ValueError, KeyError, TypeError):
        collect(key, Ergast(), ff.__version__)
    with requests.Session() as http:
        fetch(key, http)


def bundle(key):
    path = CACHE / f"pilot-{key}.json.gz"
    hashes = inputs(key)
    try:
        data = json.loads(gzip.decompress(path.read_bytes()))
        if data["metadata"]["session"] == key and data["inputs"] == hashes:
            return data, path
    except (ValueError, KeyError, TypeError, OSError, EOFError, zlib.error):
        pass
    build(key)
    data = json.loads(gzip.decompress(path.read_bytes()))
    if data["inputs"] != hashes:
        raise ValueError("Source files changed during build")
    return data, path


def process(key):
    frozen()
    lake.build_archive(key)
    data, path = bundle(key)
    rows, events, scores = gaps.analyze(data, key)
    source = lake.digest(path)
    fingerprint = source + ":" + GAP_SHA
    lake.publish(
        key, "telemetry", fingerprint, lambda: lake.telemetry_tables(data, events)
    )
    info = lake.verify(key, "telemetry", deep=True)
    if info["source"] != fingerprint:
        raise ValueError("Stale output")
    visits = data["visits"]
    paired = [v for v in visits if v["error_ms"] is not None]
    worst = max(paired, key=lambda v: v["error_ms"], default={})
    labels = sum(v["recorded_ms"] is not None for v in visits)
    errors = [v["error_ms"] for v in paired]
    summary = dict(
        **data["metadata"],
        drivers=len(rows),
        source_sha256=source,
        locations=info["tables"]["location"]["rows"],
        sensor_rows=info["tables"]["car_data"]["rows"],
        parquet_bytes=sum(t["bytes"] for t in info["tables"].values()),
        labels=labels,
        paired_stops=len(paired),
        stop_error_sum_ms=sum(errors),
        stop_median_ms=median(errors) if errors else None,
        stop_worst_ms=worst.get("error_ms"),
        worst_driver=worst.get("driver"),
        worst_lap=worst.get("lap"),
        **{
            c: sum(row[c] for row in rows)
            for c in (
                "timed",
                "xy_gaps",
                "speed_gaps",
                "xy_filled",
                "speed_filled",
                "paired_clean",
                "paired_augmented",
                "full_clean",
                "full_augmented",
            )
        },
    )
    result = {"summary": summary, "scores": scores}
    EXPERIMENT.mkdir(exist_ok=True, parents=True)
    payload = json.dumps(result, allow_nan=False, sort_keys=True).encode()
    atomic_save(EXPERIMENT / f"{key}.json", payload)
    atomic_save(EXPERIMENT / f"{key}.sha256", sha256(payload).hexdigest().encode())
    print("Verified", key, summary["timed"], "laps", flush=True)
    return result


def resume(key):
    try:
        path = CACHE / f"pilot-{key}.json.gz"
        payload = (EXPERIMENT / f"{key}.json").read_bytes()
        if sha256(payload).hexdigest() != (EXPERIMENT / f"{key}.sha256").read_text(
            encoding="ascii"
        ):
            return None
        result = json.loads(payload)
        digest = lake.digest(path)
        if (
            result["summary"]["session"] != key
            or result["summary"]["source_sha256"] != digest
        ):
            return None
        if lake.verify(key, "telemetry")["source"] != digest + ":" + GAP_SHA:
            return None
        if json.loads(gzip.decompress(path.read_bytes()))["inputs"] != inputs(key):
            return None
        return result
    except (ValueError, TypeError, KeyError, OSError, EOFError):
        return None


def publication():
    frozen()
    summaries, scores = [], []
    for key in HOLDOUT:
        result = resume(key)
        if not result or {
            r["channel"] for r in result["scores"] if r["session"] == key
        } != {"speed", "xy"}:
            raise ValueError(f"Missing or stale holdout {key}")
        summaries.append(result["summary"])
        scores.extend(result["scores"])
    report("holdout", summaries)
    report("masked", scores)


def inventory():
    rows = []
    for key, (year, number) in calendar().items():
        doc = lake.verify(key, "archive", deep=True)
        if doc["source"] != lake.digest(ROOT / f"data/weekends/{key}.json.gz"):
            raise ValueError(f"Stale archive {key}")
        rows.append(
            dict(
                session=key,
                year=year,
                round=number,
                parquet_bytes=sum(v["bytes"] for v in doc["tables"].values()),
                **{name: doc["tables"][name]["rows"] for name in lake.BASE},
            )
        )
    report("archive", rows)


def run(keys, online=False, refresh=False):
    frozen()
    if (
        not keys
        or len(set(keys)) != len(keys)
        or any(type(k) is not int or k not in calendar() for k in keys)
    ):
        raise ValueError("Choose distinct completed Grand Prix sessions")
    failures = []
    for key in keys:
        try:
            lake.build_archive(key)
            if not refresh and resume(key):
                print("Reused", key, flush=True)
                continue
            if online:
                collect_race(key)
            process(key)
        except Exception as error:  # noqa: BLE001 - isolate provider failures, fail batch below
            print("Failed", key, type(error).__name__, str(error)[:200], flush=True)
            failures.append(key)
    if failures:
        raise RuntimeError(f"Unfinished sessions: {failures}. Fix inputs and resume.")
    if set(HOLDOUT).issubset(keys):
        publication()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sessions", nargs="+", type=int, default=list(HOLDOUT))
    parser.add_argument(
        "--online",
        action="store_true",
        help="Allow public provider requests for missing windows",
    )
    parser.add_argument(
        "--rebuild", action="store_true", help="Recompute statistics from local inputs"
    )
    parser.add_argument(
        "--inventory",
        action="store_true",
        help="Verify and summarize the 70 race partitions only",
    )
    args = parser.parse_args()
    if args.inventory:
        inventory()
    else:
        run(args.sessions, args.online, args.rebuild)

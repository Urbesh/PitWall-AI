"""Cross-check pit clocks across the archive and evaluate complete telemetry sessions."""

import argparse
import json
from collections import Counter
from hashlib import sha256
from pathlib import Path

from pitwall.data import phase5, sync_clocks
from pitwall.data.pilot_fetch import (
    CACHE,
    ROOT,
    archive,
    atomic_save,
    calendar,
    windows,
)
from pitwall.data.pilots import channels
from pitwall.data.pit_clocks import event, load

NEW = (9955, 9928, 9920)
KNOWN = phase5.DEV + phase5.TEST
REPORT = ROOT / "reports" / "synchronization"
LOCAL = CACHE / "phase6"
STATUSES = (
    "agreement",
    "realigned",
    "recovered",
    "unresolved",
    "duration_conflict",
    "duplicate",
    "open_only",
)
LOCK = "9b7ecf131f1407ace2ba477e241f42a56fd3bda4b34ad278be0ed36d99164628"


def frozen():
    phase5.frozen()
    digest = sha256(
        Path(sync_clocks.__file__).read_bytes().replace(b"\r\n", b"\n")
    ).hexdigest()
    if digest != LOCK or set(NEW) & set(KNOWN) or len(set(NEW)) != 3:
        raise ValueError("Clock alignment or evaluation split changed")


def align(k):
    info = event(k)
    data = archive(k)
    rows = sync_clocks.align(k, data, *load(k), info["gmt_offset"])
    if not rows:
        raise ValueError("Empty visit list")
    return data, rows


def score(k, data, rows, samples):
    def run(visits):
        return phase5.infer(
            {
                "metadata": {"session": k},
                "visits": visits,
                "openf1": data,
                "samples": samples,
            }
        )

    proposals = [
        dict(r, exit_proxy_ms=r["proposal_ms"], lane_ms=r["lane_ms"] or r["other_ms"])
        for r in rows
    ]
    for r, old, new in zip(rows, run(rows), run(proposals), strict=True):
        truth = r["recorded_ms"]
        r.update(
            before_ms=old.duration_ms,
            after_ms=new.duration_ms,
            reason=new.reason,
            quality=new.quality,
            before_error=abs(old.duration_ms - truth)
            if old.duration_ms and truth
            else None,
            after_error=abs(new.duration_ms - truth)
            if new.duration_ms and truth
            else None,
        )


def fingerprint(k):
    files = [path for *_, path in windows(k)]
    if not all(path.exists() for path in files):
        return None
    return sha256(
        "".join(
            sorted(sha256(path.read_bytes()).hexdigest() for path in files)
        ).encode()
    ).hexdigest()


def telemetry(k, data, rows, signature, *, rebuild=False):
    """Reuse only evaluations with identical clocks, samples, controls and code."""
    cache = LOCAL / f"evaluated-{k}.json"
    source = Path(__file__).read_bytes()
    inputs = json.dumps(
        [k, signature, rows, data["drivers"], data["race_control"]],
        sort_keys=True,
        allow_nan=False,
    ).encode()
    key = sha256(
        source
        + inputs
        + Path(phase5.__file__).read_bytes()
        + Path(channels.__code__.co_filename).read_bytes()
    ).hexdigest()
    if not rebuild and cache.exists():
        try:
            record = json.loads(cache.read_bytes())
            payload = record["rows"]
            if (
                record["key"] == key
                and len(payload) == len(rows)
                and sha256(json.dumps(payload).encode()).hexdigest()
                == record["checksum"]
            ):
                rows[:] = payload
                return
        except (ValueError, TypeError, KeyError, OSError):
            pass
    drivers = {r["driver_number"] for r in data["drivers"]}
    hashes = {}
    source = channels(k, drivers, Counter(), hashes)
    samples = {}
    for n in sorted(drivers):
        stream = source.pop(n)
        samples[str(n)] = {
            "car_data": [[t, v[0]] for t, v in sorted(stream["car_data"].items())]
        }
    score(k, data, rows, samples)
    if sha256("".join(sorted(hashes.values())).encode()).hexdigest() != signature:
        raise ValueError("Telemetry changed during evaluation")
    record = {
        "key": key,
        "rows": rows,
        "checksum": sha256(json.dumps(rows).encode()).hexdigest(),
    }
    cache.parent.mkdir(parents=True, exist_ok=True)
    atomic_save(cache, json.dumps(record, allow_nan=False).encode())


def summary(k, rows, fingerprint):
    counts = Counter(r["status"] for r in rows)
    if set(counts) - set(STATUSES):
        raise ValueError("Unknown alignment status")
    result = dict(
        session=k,
        race=event(k)["meeting_name"],
        year=calendar()[k][0],
        split="new" if k in NEW else "previous" if k in KNOWN else "expansion",
        visits=len(rows),
        labels=sum(bool(r["recorded_ms"]) for r in rows),
        **{s: counts[s] for s in STATUSES},
        telemetry=bool(fingerprint),
        fingerprint=fingerprint,
    )
    common = [
        r
        for r in rows
        if r.get("before_error") is not None and r.get("after_error") is not None
    ]
    result["common"] = len(common) if fingerprint else None
    for key in ("before", "after"):
        errors = [r[key + "_error"] for r in rows if r.get(key + "_error") is not None]
        result[key + "_pairs"] = len(errors) if fingerprint else None
        result[key + "_sum_ms"] = sum(errors) if fingerprint else None
        result[key + "_max_ms"] = max(errors, default=None)
        result[key + "_estimates"] = (
            sum(r.get(key + "_ms") is not None for r in rows) if fingerprint else None
        )
        result[key + "_common_ms"] = (
            sum(r[key + "_error"] for r in common) if fingerprint else None
        )
    return result


def collect(keys):
    import requests

    from pitwall.data.pilot_fetch import fetch

    if not keys or len(keys) != len(set(keys)) or not set(keys) <= calendar().keys():
        raise ValueError("Expected distinct race keys")
    with requests.Session() as http:
        for k in keys:
            load(k, http)
            fetch(k, http)


def publish(*, rebuild=False):
    frozen()
    totals = []
    details = []
    for k in calendar():
        data, rows = align(k)
        signature = fingerprint(k)
        if not signature and k in KNOWN + NEW:
            raise ValueError(f"Missing required telemetry for {k}")
        if signature:
            telemetry(k, data, rows, signature, rebuild=rebuild)
        totals.append(summary(k, rows, signature))
        details.extend(rows)
        print(k, len(rows), bool(signature), flush=True)
    for folder in (REPORT, LOCAL):
        folder.mkdir(exist_ok=True, parents=True)
    fields = dict.fromkeys(key for row in details for key in row)
    phase5.save(LOCAL / "visits.csv", [{**fields, **row} for row in details])
    phase5.save(REPORT / "coverage.csv", totals)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--collect", nargs="+", type=int)
    parser.add_argument("--rebuild", action="store_true")
    args = parser.parse_args()
    if args.collect:
        collect(args.collect)
    else:
        publish(rebuild=args.rebuild)

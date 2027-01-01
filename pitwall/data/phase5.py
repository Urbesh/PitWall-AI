"""Evaluate an offline pit detector without changing the existing replay or labels."""

import csv
from collections import Counter
from dataclasses import asdict
from hashlib import sha256
from io import StringIO
from pathlib import Path
from statistics import median

from pitwall.data import stop_detector
from pitwall.data.holdout import HOLDOUT
from pitwall.data.phase4 import bundle
from pitwall.data.pilot_fetch import CACHE, PILOTS, ROOT, atomic_save
from pitwall.data.pilots import millis

DEV = (*PILOTS, *HOLDOUT)
TEST = (10014, 9971, 9963)
OUT = ROOT / "reports" / "stops"
LOCAL = CACHE / "phase5"


def infer(data):
    meta = data["metadata"]
    visits = data["visits"]
    windows = []
    seen = set()
    for v in visits:
        k = (v["driver"], v["lap"])
        if k in seen or v["session"] != meta["session"]:
            raise ValueError("Duplicate visit or wrong session")
        seen.add(k)
        end, lane = v["exit_proxy_ms"], v["lane_ms"]
        windows.append((v["driver"], end - lane if end and lane else None, end))
    notices, reds = [], []
    for r in data["openf1"]["race_control"]:
        if not r.get("date"):
            continue
        t = millis(r["date"])
        if r.get("scope") == "Track" and r.get("flag") == "RED":
            reds.append(t)
        if r.get("message"):
            notices.append((t, r["message"]))
    return stop_detector.reconstruct(data["samples"], windows, notices, reds)


def evaluate(data):
    findings = infer(data)
    results = []
    for v, f in zip(data["visits"], findings, strict=True):
        truth = v["recorded_ms"]
        old = v["inferred_ms"]
        new = f.duration_ms
        results.append(
            dict(
                session=v["session"],
                driver=v["driver"],
                lap=v["lap"],
                **asdict(f),
                actual_ms=truth,
                old_ms=old,
                old_error=abs(old - truth) if old is not None and truth else None,
                error=abs(new - truth) if new is not None and truth else None,
            )
        )
    return results


def metrics(rows):
    paired = [r for r in rows if r["error"] is not None]
    old = [r["old_error"] for r in rows if r["old_error"] is not None]
    errors = [r["error"] for r in paired]
    common = [r for r in paired if r["old_error"] is not None]
    return {
        "visits": len(rows),
        "labels": sum(bool(r["actual_ms"]) for r in rows),
        "estimates": sum(r["duration_ms"] is not None for r in rows),
        "paired": len(errors),
        "sum_ms": sum(errors),
        "median_ms": median(errors) if errors else None,
        "max_ms": max(errors, default=None),
        "over_1s": sum(e > 1000 for e in errors),
        "baseline_pairs": len(old),
        "baseline_sum_ms": sum(old),
        "common": len(common),
        "common_before_ms": sum(r["old_error"] for r in common),
        "common_after_ms": sum(r["error"] for r in common),
    }


def save(path, rows):
    buf = StringIO()
    writer = csv.DictWriter(buf, fieldnames=rows[0], lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    atomic_save(path, buf.getvalue().encode())


def main(keys=DEV):
    groups = []
    all_rows = []
    for k in keys:
        data, path = bundle(k)
        rows = evaluate(data)
        print(k, metrics(rows), Counter(r["reason"] for r in rows), flush=True)
        print(
            [
                (
                    r["driver"],
                    r["lap"],
                    r["kind"],
                    r["penalty"],
                    r["duration_ms"],
                    r["actual_ms"],
                )
                for r in rows
                if r["penalty"]
                or (r["error"] or 0) > 1000
                or r["kind"] == "extended_stop"
            ],
            flush=True,
        )
        groups.append(
            dict(
                session=k,
                split="test" if k in TEST else "development",
                race=data["metadata"]["race"],
                sha256=sha256(path.read_bytes()).hexdigest(),
                **metrics(rows),
            )
        )
        all_rows.extend(rows)
        del data
    return groups, all_rows


LOCK = "bcd62147abff54461cd87a3ee7d96cc2dbc42cb188f1605fefbd460d20fb947b"


def frozen():
    source = Path(stop_detector.__file__).read_bytes().replace(b"\r\n", b"\n")
    if sha256(source).hexdigest() != LOCK or len(set(DEV + TEST)) != len(DEV + TEST):
        raise ValueError(
            "Detector or session split changed. Reserve new evaluation races."
        )


def publish():
    frozen()
    groups, rows = main(DEV + TEST)
    quality = []
    decisions = []
    for split, keys in (("development", DEV), ("test", TEST)):
        subset = [r for r in rows if r["session"] in keys]
        print(split, metrics(subset))
        for grade in sorted({r["quality"] for r in subset}):
            quality.append(
                dict(
                    split=split,
                    quality=grade,
                    **metrics([r for r in subset if r["quality"] == grade]),
                )
            )
        counts = Counter(
            (
                r["session"],
                r["kind"],
                r["reason"],
                r["penalty"] or "",
                bool(r["actual_ms"]),
            )
            for r in subset
        )
        for (session, kind, reason, penalty, labelled), count in sorted(counts.items()):
            decisions.append(
                {
                    "split": split,
                    "session": session,
                    "kind": kind,
                    "reason": reason,
                    "penalty": penalty,
                    "labelled": labelled,
                    "count": count,
                }
            )
    for folder in (LOCAL, OUT):
        folder.mkdir(parents=True, exist_ok=True)
    save(LOCAL / "visits.csv", rows)
    save(OUT / "sessions.csv", groups)
    save(OUT / "quality.csv", quality)
    save(OUT / "decisions.csv", decisions)


if __name__ == "__main__":
    publish()

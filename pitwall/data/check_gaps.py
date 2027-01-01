"""Verify complete local reconstruction outputs separately from offline CI."""

import csv
import gzip
import hashlib
import itertools
import json
from math import isclose

from pitwall.data.gaps import CACHE, LIMIT, MAX_SPAN, OUT, PILOTS, context


def require(value, msg):
    if not value:
        raise ValueError(msg)


def verify(key, manifest):
    raw = (CACHE / f"pilot-{key}.json.gz").read_bytes()
    result = (CACHE / "phase3" / f"{key}.json.gz").read_bytes()
    overlay = json.loads(gzip.decompress(result))
    require(
        hashlib.sha256(raw).hexdigest()
        == overlay["source_sha256"]
        == manifest["source_sha256"],
        "Source changed",
    )
    require(
        hashlib.sha256(result).hexdigest() == manifest["output_sha256"],
        "Output changed",
    )
    original = json.loads(gzip.decompress(raw))
    require(
        key == overlay["session"] and overlay["fields"] == original["fields"],
        "Wrong output schema",
    )
    checks = 0
    events = overlay["intervals"]
    for n, car in original["samples"].items():
        _, blocked = context(original, int(n))
        for channel, field in (("xy", "location"), ("speed", "car_data")):
            rows = overlay["cleaned"][n][field]
            require(len(rows) == len(car[field]), "Unexpected row removal in pilot")
            for before, after in zip(car[field], rows):
                require(
                    before[0] == after[0]
                    and all(v is None or v == u for u, v in zip(before, after)),
                    "Altered measurement",
                )
            known = {r[0]: r for r in rows if r[1] is not None}
            times = list(known)
            expected = {
                (a, b) for a, b in itertools.pairwise(times) if b - a > LIMIT[channel]
            }
            actual = [
                e for e in events if e["driver"] == int(n) and e["channel"] == channel
            ]
            require(
                len(expected) == len(actual)
                and expected == {(e["start"], e["end"]) for e in actual},
                "Missing or repeated gap",
            )
            for e in actual:
                checks += 1
                t, v = e["time"], e["estimate"]
                if e["reason"] != "interpolated":
                    require(t is None and v is None, "Rejected interval has data")
                    continue
                a, b = e["start"], e["end"]
                require(
                    a < t < b and b - a <= MAX_SPAN and not blocked(a, b),
                    "Unsafe timing",
                )
                require(len(v) == (2 if channel == "xy" else 1), "Bad dimensions")
                for i, x in enumerate(v, 1):
                    y = (known[a][i] * (b - t) + known[b][i] * (t - a)) / (b - a)
                    require(isclose(x, y, abs_tol=1e-9), "Interpolation mismatch")
    require(checks == len(events), "Unknown channel or driver")
    print(key, checks, "intervals verified")


if __name__ == "__main__":
    with (OUT / "manifest.csv").open(encoding="utf8") as f:
        manifests = list(csv.DictReader(f))
    require(
        len(manifests) == len(PILOTS)
        and {int(r["session"]) for r in manifests} == set(PILOTS),
        "Missing pilot",
    )
    for row in manifests:
        verify(int(row["session"]), row)

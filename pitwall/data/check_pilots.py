"""Validate local pilot artifacts and compare Austrian sensor data by exact UTC."""
import csv
import gzip
import hashlib
import json

from pitwall.data.pilots import CACHE, REPORT, PILOTS, ROOT, millis, windows


def require(condition, message):
    if not condition:
        raise ValueError(message)


def control(data):
    old = json.loads(gzip.decompress((ROOT/"data/telemetry/9550.json.gz").read_bytes()))
    offset = millis(old["origin"])
    total = matched = agree = 0
    for driver, trace in old["cars"].items():
        lookup = {r[0]:r[1:6] for r in data["samples"][driver]["car_data"]}
        for t, *values in trace["sensors"]:
            total += 1
            if offset+t in lookup:
                matched += 1
                agree += lookup[offset+t] == values
    require(matched > 0, "No timestamp overlap with Austria control")
    print("Austria archived, matched, identical", total, matched, agree)
    return total, matched, agree


def check(key, summary):
    raw = (CACHE/f"pilot-{key}.json.gz").read_bytes()
    d = json.loads(gzip.decompress(raw))
    require(d["metadata"]["session"] == key and d["schema"] == 1, "Session/schema mismatch")
    paths = {p.name:p for _,_,_,p in windows(key)}
    paths.update(timing=CACHE/f"timing-{key}.json", archive=ROOT/f"data/weekends/{key}.json.gz")
    require(set(paths) == set(d["inputs"]), "Wrong set of inputs")
    for name,path in paths.items():
        require(d["inputs"][name] == hashlib.sha256(path.read_bytes()).hexdigest(), f"Changed {name}")
    require(len(d["samples"]) == int(summary["drivers"]), "Driver count mismatch")
    for n, car in d["samples"].items():
        for ch in ("location", "car_data"):
            rows = car[ch]
            require(rows and all(len(r) == len(d["fields"][ch]) for r in rows), f"Bad {key}/{n}/{ch}")
            require(all(a[0] < b[0] for a,b in zip(rows, rows[1:])), "Non-monotonic timestamps")
    require(sum(row["difference_ms"] is not None for row in d["laps"]) == int(summary["matched"]),
            "Incorrect lap count")
    if key == 9550:
        control(d)
    if key == 9173:
        garage = next(v for v in d["visits"] if v["driver"] == 11 and v["lap"] == 13)
        require(garage["lane_ms"] == 2485900 and garage["inferred_ms"] is None, "Garage counted as service")
    print(key, len(d["samples"]), "drivers verified", hashlib.sha256(raw).hexdigest()[:16])


if __name__ == "__main__":
    with (REPORT/"sessions.csv").open(encoding="utf8") as file:
        rows = list(csv.DictReader(file))
    require(len(rows) == len(PILOTS) and {int(r["session"]) for r in rows} == set(PILOTS), "Incomplete pilots")
    for row in rows:
        check(int(row["session"]),row)

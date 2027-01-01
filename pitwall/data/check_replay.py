"""Check installed local packs against the actual replay clock and archive references."""

import csv
from collections import Counter

from fastapi.testclient import TestClient

from pitwall.api.main import app
from pitwall.api.sensors import pack
from pitwall.data.phase5 import save
from pitwall.data.phase7 import REPORT


def audit(key, cars):
    loaded = pack(key)
    if not loaded:
        raise ValueError(f"{key} has no verified local replay")
    _, supported = loaded
    counts = Counter()
    for car in cars:
        first = car["laps"][0]["start_ms"]
        last = car["laps"][-1]["end_ms"]
        for v in car["visits"]:
            if (
                not first <= v["entry"] < v["end"] <= last
                or not 0 <= v["hold"] < v["end"] - v["entry"]
            ):
                raise ValueError(f"Impossible visit for {key}/{car['number']}")
            first = v["end"]
            if "arrival" in v:
                ref = supported[car["number"], v["lap"]]
                if not (
                    v["entry"] < v["arrival"] < v["arrival"] + v["hold"] < v["end"]
                    and v["arrival"] + v["hold"] // 2 == ref["centre"]
                    and ref["hold"] == v["hold"]
                ):
                    raise ValueError(f"Hold mismatch in {key}")
                counts["estimated" if v["estimated_hold"] else "recorded"] += 1
                counts["shifted"] += int(v["clock_source"] == "realigned")
                counts["restored"] += int(v["clock_source"] == "recovered")
            elif v["kind"] != "IN PIT":
                counts["extended"] += 1
            elif v["hold"]:
                counts["generic" if v["estimated_hold"] else "timing_only"] += 1
            else:
                counts["transit"] += 1
    return dict(
        session=key,
        cars=len(cars),
        laps=sum(len(c["laps"]) for c in cars),
        visits=sum(len(c["visits"]) for c in cars),
        **{
            name: counts[name]
            for name in (
                "recorded",
                "estimated",
                "extended",
                "generic",
                "timing_only",
                "transit",
                "shifted",
                "restored",
            )
        },
    )


def main():
    with (REPORT / "sessions.csv").open(encoding="utf8") as stream:
        published = {int(r["session"]): r for r in csv.DictReader(stream)}
    results = []
    with TestClient(app) as client:
        races = client.get("/races?all_seasons=true").raise_for_status().json()
        if len(races) != 70 or sum(r["strategy_model"] for r in races) != 5:
            raise ValueError("Unexpected race or model inventory")
        for race in races:
            key = race["session_key"]
            cars = (
                client.get("/replay", params={"session_key": key})
                .raise_for_status()
                .json()
            )
            row = audit(key, cars)
            if not race["sensors"] or row["estimated"] + row["recorded"] > int(
                published[key]["supported"]
            ):
                raise ValueError(f"Check replay manifest for {key}")
            results.append(row)
    save(REPORT / "motion.csv", results)
    print(
        {
            col: sum(row[col] for row in results)
            for col in results[0]
            if col != "session"
        }
    )


if __name__ == "__main__":
    main()

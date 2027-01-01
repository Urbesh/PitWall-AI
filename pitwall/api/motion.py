"""Add motion cues to completed laps without moving the timing boundaries."""
from math import dist
from statistics import median

from pitwall.api.sensors import pack
from pitwall.api.archive import outlines, recording


def enrich(key, cars, stamp):
    data = recording(key)
    bundle = pack(key)
    cues = bundle[1] if bundle else {}
    rows = {(r["driver_number"], r["lap_number"]): r for r in data["laps"]}
    results = {r["driver_number"]: r for r in data["session_result"]}
    changes = {(r["driver_number"], r["lap_start"]) for r in data["stints"]}
    pits = {(r["driver_number"], r["lap_number"]): r for r in data["pit"]}
    reference = outlines()[str(key)]
    points = reference["points"]
    # The flying lap was sampled at approximately regular time intervals.
    # Convert its sector time ratios to distances along the rendered polyline.
    lengths = [dist(a, b) for a, b in zip(points, points[1:] + points[:1])]
    ref = rows[reference["driver"], reference["lap"]]
    distances = []
    for i in range(1, 4):
        values = [r[f"duration_sector_{i}"] for r in rows.values()
                  if r[f"duration_sector_{i}"] and not r["is_pit_out_lap"]]
        distances.append(ref[f"duration_sector_{i}"] or (median(values) if values else 30))
    splits = [sum(lengths[:round(len(points)*sum(distances[:i])/sum(distances))])
              / sum(lengths) for i in (1, 2)]
    reds = [stamp(r["date"]) for r in data["race_control"]
            if r["flag"] == "RED" and r["scope"] == "Track" and r["date"]]
    for car in cars:
        n = car["number"]
        car["retired"] = bool(results.get(n, {}).get("dnf"))
        car["splits"] = splits
        visits = car["visits"] = []
        laps = car["laps"]
        for i, lap in enumerate(laps):
            num = lap["lap"]
            row = rows.get((n, num))
            if not row or not row["date_start"]:
                continue
            start = stamp(row["date_start"])
            a, b = lap["start_ms"], lap["end_ms"]
            sectors = [round((row[f"duration_sector_{j}"] or 0)*1000) for j in (1, 2, 3)]
            if min(sectors) > 0 and abs(sum(sectors)-(b-a)) < 1000:
                lap["sectors"] = sectors
            lap["out"] = bool(row["is_pit_out_lap"])
            # A suspension can span two long laps (Melbourne 2023).
            if b-a > 300000 and any(-600 < t-start < (b-a)/1000 for t in reds):
                # Some suspended laps have no preceding lap or no pit feed.
                if not visits or visits[-1]["end"] < a+180000:
                    before = not sectors[2] and any(0 <= t-start < (b-a)/1000 for t in reds)
                    entry, end = (a+120000, b) if before else (a, b-120000)
                    if visits and visits[-1]["end"] > entry:
                        visits.pop()
                    visits.append(dict(lap=num if before else num-1, entry=entry, end=end,
                                       hold=end-entry-20000, kind="RED FLAG", estimated=True))
            following = laps[i+1] if i+1 < len(laps) and laps[i+1]["lap"] == num+1 else None
            pit = pits.get((n, num))
            inferred = following and rows.get((n, num+1), {}).get("is_pit_out_lap")
            cue = cues.get((n, num))
            if not pit and not inferred and not lap["pit"] and not cue:
                continue
            measured = bool(pit and pit["date"] and (pit["pit_duration"] or 0) > 0)
            if measured:
                end = a + round((stamp(pit["date"])-start)*1000)
                entry = end - round(pit["pit_duration"]*1000)
            else:
                entry, end = b-6000, b+16000
            # Keep timing-line crossings and the original lane window whenever possible.
            if cue and cue["source"] in ("realigned", "recovered"):
                if (following and a <= cue["entry"] < b <= cue["end"] <= following["end_ms"]
                        and (not visits or visits[-1]["end"] <= cue["entry"])):
                    entry, end = cue["entry"], cue["end"]
                    measured = False
                else:
                    cue = None
            # Ignore mismatched timestamps rather than replay a stop on a distant lap.
            if end < b-10000 or entry > b+10000:
                continue
            entry = max(a, min(entry, b-1))
            end = min(following["end_ms"] if following else b, max(end, b))
            if end-entry < 5000 or (visits and entry < visits[-1]["end"]):
                continue
            duration = end-entry
            red = duration > 180000 and any(-240 < t-start < (end-a)/1000 for t in reds)
            hold = round(((pit or {}).get("stop_duration") or 0)*1000)
            kind = "RED FLAG" if red else "IN GARAGE" if duration > 180000 else "IN PIT"
            if kind != "IN PIT":
                hold = duration-20000
            elif hold < 0 or hold >= duration:
                hold = 0
            estimate_hold = (kind == "IN PIT" and not hold and following is not None
                             and (n, num+1) in changes and duration >= 15000)
            if estimate_hold:
                hold = 2500
            evidence = {}
            if cue and kind == "IN PIT":
                recorded = hold if not estimate_hold else 0
                candidate = recorded or cue["hold"]
                arrival = cue["centre"] - candidate // 2
                if entry < arrival and arrival + candidate < end:
                    hold = candidate
                    estimate_hold = not recorded
                    evidence = dict(arrival=arrival, clock_source=cue["source"],
                                    sampling=cue["quality"])
            visits.append(dict(lap=num, entry=entry, end=end, hold=hold, kind=kind,
                               estimated=not measured, estimated_hold=estimate_hold, **evidence))
    return cars

"""Freeze race-level replay metrics from the same snapshots used in Race Weekend."""
import json
from statistics import mean, median
from types import SimpleNamespace

import pandas as pd

from pitwall.api.archive import catalog, recording, replay, DIRECTORY
from pitwall.api.weekend import snapshot, stamp, numeric
from pitwall.evaluation.backtest import inputs
from pitwall.paths import DATA
from pitwall.strategy.live import predict, control_periods, advise


def report(key, state):
    data = recording(key)
    laps = {(r["driver_number"], r["lap_number"]): r for r in data["laps"]
            if r["date_start"] and r["lap_duration"] and r["lap_duration"] > 0}
    finish = max(l for _, l in laps)
    stops = {(r["driver_number"], r["lap_number"]) for r in data["pit"]}
    changes = {(r["driver_number"], r["lap_start"]) for r in data["stints"]}
    events = [r for r in data["race_control"] if r.get("date") and r.get("flag") not in
              ("CHEQUERED","CHECKERED") and (r.get("message") or "").strip().upper()!="SESSION FINISHED"]
    end = max(stamp(r["date_start"])+r["lap_duration"] for r in laps.values())
    periods, flag = control_periods(events, end, stamp)
    # Independent descriptive benchmark for every race, including wet sessions.
    rolling = []
    for n, i in laps:
        window = [(n, j) for j in range(i-2, i+6)]
        if any(k not in laps or k in stops or k in changes or laps[k]["is_pit_out_lap"] for k in window):
            continue
        recent = [laps[k]["lap_duration"] for k in window[:3]]
        rolling.append(abs(median(recent) - laps[window[-1]]["lap_duration"]))
    samples, calls = [], []
    for point in range(8, finish-4, 4):
        board = replay(key, point, snapshot, stamp, numeric)
        if board["rain"] != 0 or board["control"] != "CLEAR" or flag == "UNKNOWN":
            continue
        now = board["clock"]
        valid = {n:r for n,r in board["_inputs"].items() if "field_pace" in r}
        if not valid:
            continue
        deltas = predict(list(valid.values()), finish, state)
        for (n, row), delta in zip(valid.items(), deltas):
            lap = row["lap_number"]
            future = [(n,i) for i in range(lap+1,lap+6)]
            if any(k not in laps or k in stops or k in changes or laps[k]["is_pit_out_lap"] for k in future):
                continue
            target = laps[future[-1]]
            until = stamp(target["date_start"])+target["lap_duration"]
            if until <= now or any(w.start < until and w.end > now for w in periods):
                continue
            if any(r["rainfall"] and now < stamp(r["date"]) <= until for r in data["weather"]):
                continue
            baseline = target["lap_duration"]-row["lap_duration"]
            samples.append((abs(baseline), abs(baseline-float(delta))))
        # One representative call per checkpoint, selected in running order.
        if not stops:
            continue
        for car in board["cars"]:
            n = car["number"]
            if n not in valid:
                continue
            decision = advise(board,n,finish,22,state)
            if decision.get("plan"):
                lap = car["lap"]
                box = decision["plan"]["box"]
                actual = any((n,i) in stops for i in range(lap+1,lap+4))
                if actual or (n,lap+3) in laps:
                    calls.append(dict(checkpoint=point,driver=n,lap=lap,box=box,
                                      predicted=bool(box and box<=lap+3),actual=actual))
            break
    return dict(laps=finish,n=len(samples),calls=calls,stops=len(stops) or None,
                rolling_n=len(rolling),rolling=round(mean(rolling),4) if rolling else None,
                repeat=round(mean(x for x,y in samples),4) if samples else None,
                model=round(mean(y for x,y in samples),4) if samples else None)


def main():
    typical, _, model = inputs()
    state = SimpleNamespace(typical=typical,model=model,residuals={
        name:block.error_s.to_numpy() for name,block in pd.read_csv(DATA/"hybrid_errors.csv").groupby("compound")})
    reports = {}
    for k,s in catalog().items():
        if s["session_name"] == "Race" and not s["is_cancelled"]:
            r = reports[k] = report(k,state)
            print(len(reports),k,r["n"],len(r["calls"]),flush=True)
    assert len(reports)==70
    (DIRECTORY/"scores.json").write_text(json.dumps(reports,allow_nan=False,separators=(",",":")),encoding="utf8")


if __name__=="__main__":
    main()

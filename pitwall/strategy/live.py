"""Race-weekend decisions from a single time-bounded timing snapshot."""
from statistics import median, stdev
from types import SimpleNamespace

import numpy as np
import pandas as pd

from pitwall.data.race_control import intervals
from pitwall.evaluation.backtest import costs
from pitwall.models.conditions import design
from pitwall.strategy.hybrid import HORIZON, Settings, plans

DRY = {"SOFT", "MEDIUM", "HARD"}
# Explicit scenarios, not estimates of the duration of a neutralisation.
DISCOUNT = {"CLEAR": 1.0, "SC": 0.60, "VSC": 0.70}


def control_periods(events, now, stamp):
    if not events:
        return [], "UNKNOWN"
    rows = []
    for event in events:
        flag = event.get("flag")
        message = (event.get("message") or "").strip().upper()
        sector = event.get("sector")
        if flag == "RED":
            message = "RED FLAG"
        elif flag in ("CHEQUERED", "CHECKERED") or message == "SESSION FINISHED":
            return [], "FINISHED"
        if event.get("scope") == "Sector" and sector is None:
            if flag in ("YELLOW", "DOUBLE YELLOW"):
                return [], "UNKNOWN"
            continue
        rows.append(dict(date=stamp(event["date"]), message=message, scope=event.get("scope"),
                         sector=sector, flag=flag, session_key=event.get("session_key", 0)))
    if not rows:
        return [], "UNKNOWN"
    windows = list(intervals(pd.DataFrame(rows), now + 1).itertuples())
    active = {w.kind for w in windows if w.end > now}
    return windows, next((f for f in ("RED", "SC", "VSC", "YELLOW") if f in active), "CLEAR")


def context(data, now, times, stops, events, stamp, numeric):
    """Match the training clock. Ignore every reading after a driver's crossing."""
    windows, flag = control_periods(events, now, stamp)
    green = {}
    field = []
    for driver, laps in times.items():
        green[driver] = {}
        for number, (end, duration, out) in laps.items():
            if end < now-600 or any(end-duration < w.end and end > w.start for w in windows):
                continue
            field.append((end, duration))
            if not out and number not in stops[driver]:
                green[driver][number] = duration

    traffic = {}
    for item in data["intervals"]:
        n = item.get("driver_number")
        if not item.get("date") or not times.get(n):
            continue
        decision = times[n][max(times[n])][0]
        at = stamp(item["date"])
        if decision-15 <= at <= decision and at >= traffic.get(n, (0,))[0]:
            traffic[n] = at, item.get("interval")

    inputs = {}
    for n, laps in times.items():
        if not laps:
            continue
        lap = max(laps)
        end, duration, out = laps[lap]
        past = [s for s in data["stints"] if s["driver_number"] == n
                and s.get("lap_start") and s["lap_start"] <= lap]
        if not past or out or any(stop >= lap for stop in stops[n]) or now-end > 150:
            continue
        stint = max(past, key=lambda s: s["lap_start"])
        start, prior = stint["lap_start"], stint.get("tyre_age_at_start")
        if stint.get("compound") not in DRY or not numeric(prior) or prior < 0:
            continue
        if any(s.get("compound") not in DRY for s in past):
            continue
        row = dict(lap_number=lap, lap_duration=duration, compound=stint["compound"],
                   age=int(prior + lap - start), distinct=len({s["compound"] for s in past}))
        inputs[n] = row
        if lap-2 <= start or not all(i in green[n] for i in range(lap-2, lap+1)):
            continue
        recent = [value for t, value in field if end-300 < t <= end]
        if len(recent) < 3:
            continue
        a, b = green[n][lap-2], green[n][lap-1]
        pace = median(recent)
        gap = traffic.get(n, (None, None))[1]
        if not numeric(gap) or gap <= 0:
            gap = None
        row.update(last_change=duration-b, vs_recent=duration-(a+b)/2,
                   spread_3=stdev((a,b,duration)), field_pace=pace, driver_delta=(a+b)/2-pace,
                   gap_s=gap, close_ahead=float(gap <= 1) if gap is not None else None)
    return flag, inputs


def predict(rows, finish, state):
    frame = pd.DataFrame(rows)
    frame["progress"] = frame.lap_number / finish
    frame["relative_age"] = frame.age / frame.compound.map(state.typical)
    for column in ("gap_s", "close_ahead"):
        frame[column] = frame[column].astype(float)
    matrix = design(frame, "Traffic")
    if list(matrix.columns) != list(state.model.feature_names_in_):
        raise ValueError("Model schema mismatch")
    return state.model.predict(matrix)


def compare_rival(board, driver, inputs, deltas, cfg):
    """Two cars each stop once, one lap apart, with equal green pit losses."""
    car = next(c for c in board["cars"] if c["number"] == driver)
    if not car["position"] or car["position"] <= 1:
        return None
    ahead = next((c for c in board["cars"] if c["position"] == car["position"]-1), None)
    if not ahead or ahead["number"] not in deltas or ahead["lap"] != car["lap"]:
        return None
    front = ahead["number"]
    g1 = 0 if ahead["position"] == 1 else ahead["gap"]
    g2 = car["gap"]
    if not all(type(g) in (float, int) and g >= 0 for g in (g1,g2)) or g2 <= g1:
        return None
    tyres = {t.name:t for t in cfg.tyres}

    def elapsed(n, early):
        row = inputs[n]
        pace = row["lap_duration"]
        current = tyres[row["compound"]]
        fresh = pace + (tyres["MEDIUM"].fresh_ms-current.fresh_ms-row["age"]*current.wear_ms)/1000
        second = fresh if early else pace + 2*deltas[n]/HORIZON
        return pace + deltas[n]/HORIZON + second

    return dict(rival=ahead["name"], gap=round(g2-g1, 3),
                undercut=round(g2-g1 + elapsed(driver, True)-elapsed(front, False), 3),
                overcut=round(g2-g1 + elapsed(driver, False)-elapsed(front, True), 3))


def rank(row, delta, errors, cfg, mode):
    """Rank feasible stints, then measure stability against paired scenarios."""
    lap = row["lap_number"]
    point = SimpleNamespace(**row)
    state = pd.DataFrame([row])
    options = []
    for plan in plans(state, cfg):
        if row["distinct"] < 2 and len({t for t,_ in plan}) < 2:
            continue
        base, mean = costs(point, plan, delta or 0., float(errors.mean()), cfg)
        stops = len(plan)-1
        length = plan[0][1]-lap
        if stops and length == 1:
            mean -= cfg.pit_s*(1-DISCOUNT[mode])
            base -= cfg.pit_s*(1-DISCOUNT[mode])
        k = min(length, HORIZON)
        exposure = k*(k+1)/(2*HORIZON) + length-k
        options.append((base if delta is None else mean, plan, stops, exposure, cfg.finish-lap-length))
    if not options:
        return None
    options.sort(key=lambda o:o[0])
    best, plan = options[0][:2]
    box = plan[0][1] if len(plan)>1 else None
    window = {p[0][1] for score,p,*_ in options if len(p)>1 and score-best <= 0.5}
    lo = hi = box
    if box:
        while lo-1 in window:
            lo -= 1
        while hi+1 in window:
            hi += 1
    result = dict(box=box, window=[lo,hi] if box else None, stints=plan, feasible=len(options))
    if delta is None:
        return result

    # Replay common errors across every plan. Group by the timing of the first stop.
    rng = np.random.default_rng(42)
    samples = 256
    drift = rng.choice(errors, samples) - errors.mean()
    pit = np.column_stack([np.zeros(samples), rng.normal(0,0.8,(samples,2)).cumsum(axis=1)])
    fresh = rng.normal(0,0.15,samples)
    scores, _, stops, weights, lengths = zip(*options)
    trials = (np.asarray(scores) + np.outer(drift, weights) + pit[:,stops] +
              np.outer(fresh, lengths))
    winners = np.argmin(trials, axis=1)
    agree = sum((len(options[i][1]) == 1 if box is None else
                 len(options[i][1]) > 1 and lo <= options[i][1][0][1] <= hi) for i in winners)
    result.update(stability=round(100*agree/samples), trials=samples)
    return result


def advise(board, driver, finish, loss, state, scenario="AUTO"):
    def pause(reason):
        return {"reason": reason}

    if board.get("state") not in ("demo", "live", "archive"):
        return pause("Waiting for fresh timing.")
    if not board.get("race"):
        return pause("Predictions are available during a Grand Prix race only.")
    if board.get("rain") != 0:
        return pause("Dry track conditions are unconfirmed.")
    flag = board.get("control")
    if flag not in DISCOUNT:
        return pause(f"Race control · {flag}. Waiting for clear running.")
    if not finish:
        return pause("Enter the scheduled race distance in laps.")
    if max((c["lap"] for c in board["cars"]), default=0) >= finish:
        return pause("Race distance reached. Check scheduled laps.")
    inputs = board["_inputs"]
    row = inputs.get(driver)
    if not row:
        return pause("Waiting for fresh dry-tyre laps outside the pits.")
    lap = row["lap_number"]
    if lap + HORIZON > finish:
        return pause("Fewer than five laps remaining.")
    mode = flag if scenario == "AUTO" else scenario
    cfg = Settings(finish=finish, pit_s=loss)
    errors = state.residuals[row["compound"]]
    result = dict(lap=lap, mode=mode, flag=flag, next_loss=round(loss*DISCOUNT[mode],2))
    delta = None
    if flag == "CLEAR":
        if "field_pace" not in row:
            return pause("Waiting for three clean laps after the first lap of the stint.")
        valid = {n:r for n,r in inputs.items() if "field_pace" in r}
        deltas = dict(zip(valid, map(float, predict(list(valid.values()), finish, state))))
        delta = deltas[driver]
        if not np.isfinite(delta):
            return pause("Pace model unavailable.")
        result.update(target=lap+HORIZON, change=round(delta,3),
                      pace=round(row["lap_duration"]+delta,3),
                      band=np.round(row["lap_duration"]+delta+np.quantile(errors,[.1,.9]),3).tolist())
        if mode == "CLEAR":
            result["duel"] = compare_rival(board, driver, inputs, deltas, cfg)
    result["plan"] = rank(row, delta, errors, cfg, mode)
    return result

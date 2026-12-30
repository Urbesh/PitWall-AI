"""Lesson 16. Austrian GP replay, using only information available at lap end."""
from dataclasses import dataclass
from itertools import combinations, permutations

import numpy as np
import pandas as pd
from xgboost import XGBRegressor

from pitwall.paths import DATA, REPORTS, MODEL
from pitwall.models.conditions import DISTANCE, attach, add_history, design, build
from pitwall.strategy.multi_stop import Tyre
from pitwall.data.race_control import intervals, label_windows
from pitwall.data.race_data import timing
from pitwall.models.walk_forward import AUSTRIA, DEVELOPMENT, folds, fit_tree

HORIZON = 5


def snapshot(driver=1, lap=43):
    """Rebuild Lesson 10 inputs without requiring any future qualifying window."""
    laps = timing(AUSTRIA, "laps").copy()
    laps["start"] = pd.to_datetime(laps.date_start, utc=True, format="mixed")
    laps["end"] = laps.start + pd.to_timedelta(laps.lap_duration, unit="s")
    pick = (laps.driver_number == driver) & (laps.lap_number == lap)
    now = laps.loc[pick, "end"].item()
    past = laps[laps.end <= now].copy()
    events = timing(AUSTRIA, "race_control")
    periods = intervals(events[events.date <= now], now)
    past = label_windows(past, periods)
    row = past.loc[pick.reindex(past.index)].copy()
    stints = timing(AUSTRIA, "stints")
    active = stints[(stints.driver_number == driver) & (stints.lap_start <= lap)].sort_values("lap_start").iloc[-1]
    if (row.status.item() != "CLEAR" or row.is_pit_out_lap.item()
            or lap <= active.lap_start + 1 or active.compound not in ("SOFT","MEDIUM","HARD")):
        raise ValueError("Choose a clean mid-stint lap")
    row["decision"] = now
    row["lap_start"] = active.lap_start
    row["compound"] = active.compound
    row["age"] = int(active.tyre_age_at_start + lap - active.lap_start)
    row = add_history(row, past)
    row["progress"] = lap / DISTANCE[AUSTRIA]
    history = pd.concat([timing(s, "stints") for s in DEVELOPMENT])
    lengths = (history.lap_end - history.lap_start + 1).groupby(history.compound).median()
    row["relative_age"] = row.age / lengths[active.compound]
    row = attach(row, timing(AUSTRIA,"intervals"), ["interval"], "gap_at", 15, "driver_number")
    gap = pd.to_numeric(row.interval, errors="coerce")
    row["gap_s"] = gap.where(gap > 0)
    row["close_ahead"] = row.gap_s.le(1).astype(float).where(row.gap_s.notna())
    return row


def predict_delta(row):
    model = XGBRegressor()
    model.load_model(bytearray((MODEL).read_bytes()))
    x = design(row, "Traffic")
    if list(x.columns) != list(model.feature_names_in_):
        raise ValueError("Model input schema changed")
    return float(model.predict(x)[0])


@dataclass(frozen=True)
class Settings:
    finish: int = 71
    pit_s: float = 21.0
    minimum: int = 5
    # Relative fresh pace and wear follow Lesson 13. One spare of each compound.
    tyres: tuple = (Tyre("SOFT",96150,145,21,1), Tyre("MEDIUM",96550,100,29,1),
                    Tyre("HARD",97000,65,36,1))


def plans(row, cfg):
    """Enumerate zero, one or two remaining stops. The example already used two compounds."""
    current = row.compound.item()
    lap, age = int(row.lap_number.item()), int(row.age.item())
    tyres = {t.name:t for t in cfg.tyres}
    if cfg.minimum < 1 or cfg.finish <= lap or cfg.pit_s < 0:
        raise ValueError("Invalid race settings")
    for count in range(3):
        for boxes in combinations(range(lap+1, cfg.finish), count):
            ends = (*boxes, cfg.finish)
            if age + 1 + ends[0] - lap > tyres[current].max_laps:
                continue
            for new in permutations([t.name for t in cfg.tyres if t.sets > 0],count):
                if all(cfg.minimum <= b-a <= tyres[name].max_laps
                       for a,b,name in zip(ends, ends[1:], new)):
                    yield tuple(zip((current,*new),ends))


def trace(row, delta, plan, cfg):
    """Use only the same-set endpoint forecast. Explicit assumptions fill the rest."""
    lap, last = int(row.lap_number.item()), row.lap_duration.item()
    tyres = {t.name:t for t in cfg.tyres}
    current = tyres[row.compound.item()]
    old_age = int(row.age.item())
    # Shift the illustrative compound pace table onto this driver's circuit pace.
    anchor = last - (current.fresh_ms + old_age*current.wear_ms)/1000
    start, records = lap, []
    for i,(name,end) in enumerate(plan):
        t = tyres[name]
        for n in range(start+1,end+1):
            age = old_age + n-lap if i == 0 else n-start-1
            base = anchor + (t.fresh_ms + age*t.wear_ms)/1000
            k = n-lap
            weight = min(k/HORIZON,1) if i == 0 else 0
            # Replace, rather than add to, the first five laps of assumed drift.
            driving = base + weight * (delta - HORIZON*current.wear_ms/1000)
            source = ("fresh-set assumption" if i else "interpolation" if k < HORIZON
                      else "XGBoost endpoint" if k == HORIZON else "assumed wear after endpoint")
            pit = cfg.pit_s if n == end and end < cfg.finish else 0.0
            records.append(dict(lap=n, compound=name, age=age, source=source, weight=weight,
                                baseline_s=base, driving_s=driving, pit_s=pit))
        start = end
    return pd.DataFrame(records)


def catalogue(row, delta, cfg=Settings()):
    records = []
    for plan in plans(row,cfg):
        laps = trace(row,delta,plan,cfg)
        cost = laps.pit_s.sum()
        records.append(dict(plan=plan, stops=len(plan)-1, first_box=plan[0][1] if len(plan)>1 else None,
            baseline_s=laps.baseline_s.sum()+cost, hybrid_s=laps.driving_s.sum()+cost,
            exposure=laps.weight.sum(), fresh_laps=cfg.finish-plan[0][1]))
    if not records:
        raise ValueError("No feasible strategy")
    return pd.DataFrame(records).sort_values("hybrid_s").reset_index(drop=True)


def errors():
    """Out-of-fold five-lap residuals. Austria is excluded."""
    dev = build(DEVELOPMENT)
    blocks = []
    for name,train,valid in folds(dev):
        model = fit_tree(design(train,"Traffic"),train.change,"d4_t60")
        residual = valid.change - model.predict(design(valid,"Traffic"))
        blocks.append(pd.DataFrame(dict(race=name,compound=valid.compound,error_s=residual)))
    return pd.concat(blocks,ignore_index=True)


def risk(table, residual, trials=10000, seed=42):
    """Paired trials. One endpoint error per trial persists until the first stop."""
    rng = np.random.default_rng(seed)
    error = rng.choice(residual,trials)
    pit_noise = rng.normal(0,0.8,(trials,2))
    fresh_noise = rng.normal(0,0.15,trials)
    pit = np.column_stack([np.zeros(trials),pit_noise.cumsum(axis=1)])
    # Process a few plans at a time so larger experiments fit in memory.
    def batches():
        for start in range(0,len(table),64):
            block = table.iloc[start:start+64]
            yield (block.hybrid_s.to_numpy() + np.outer(error, block.exposure)
                   + np.outer(fresh_noise,block.fresh_laps) + pit[:,block.stops])
    fastest = np.full(trials,np.inf)
    for times in batches():
        fastest = np.minimum(fastest,times.min(axis=1))
    winners = np.zeros(trials)
    metrics = []
    for times in batches():
        regret = times-fastest[:,None]
        winners += (regret < 1e-8).sum(axis=1)
        metrics.append(pd.DataFrame(dict(expected_s=times.mean(axis=0),
            mean_regret_s=regret.mean(axis=0), p90_regret_s=np.quantile(regret,.90,axis=0))))
    result = pd.concat([table.reset_index(drop=True),pd.concat(metrics,ignore_index=True)],axis=1)
    result["best_share_pct"] = np.concatenate([
        100*((times-fastest[:,None] < 1e-8)/winners[:,None]).mean(axis=0) for times in batches()])
    return result


def plot_results(ranked, laps):
    import matplotlib.pyplot as plt
    fig,(ax,prices) = plt.subplots(1,2,figsize=(11,4.4),layout="constrained")
    sub = laps[laps.lap <= 55]
    ax.plot(sub.lap,sub.baseline_s,"--",color="#7f8790",label="Tyre assumptions")
    ax.plot(sub.lap,sub.driving_s,"o-",color="#037b72",label="Hybrid pace")
    ax.axvline(48,color="#a65526",ls=":",label="Forecast at 48")
    ax.axvline(50.5,color="#344961",ls=":",label="New set")
    ax.set(title="Lap 50 plan   /   Driving time only",xlabel="Lap",ylabel="Seconds")
    ax.legend(fontsize=8)
    medium = ranked[(ranked.stops==1) & ranked.plan.map(lambda p:p[-1][0]=="MEDIUM")]
    medium = medium[medium.first_box.between(46,55)].sort_values("first_box")
    for name,label,color in [("baseline_s","Tyres","#798597"),("hybrid_s","Hybrid","#037b72"),
                             ("expected_s","Monte Carlo","#b85327")]:
        y = medium[name]-ranked[name].min()
        prices.plot(medium.first_box,y,"o-",color=color,label=label)
    prices.set(title="One stop for mediums",xlabel="Pit at end of lap",ylabel="Seconds behind each method’s best plan")
    prices.legend(fontsize=8)
    for a in (ax,prices):
        a.spines[["top","right"]].set_visible(False)
        a.grid(axis="y",alpha=.2)
    fig.savefig(REPORTS / "charts" / "hybrid.png",dpi=140)
    return fig


def run():
    row = snapshot()
    delta = predict_delta(row)
    table = catalogue(row,delta)
    residuals = errors()
    ranked = risk(table,residuals.loc[residuals.compound==row.compound.item(),"error_s"])
    ranked = ranked.sort_values("expected_s").reset_index(drop=True)
    laps = trace(row,delta,ranked.plan.iloc[0],Settings())
    print(ranked.head(3).round(4).to_string(index=False))
    ranked.to_csv(DATA/"hybrid_plans.csv",index=False)
    residuals.to_csv(DATA/"hybrid_errors.csv",index=False)
    laps.to_csv(DATA/"hybrid_trace.csv",index=False)
    plot_results(ranked, laps)


if __name__ == "__main__":
    run()


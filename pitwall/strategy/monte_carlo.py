"""Lesson 15. Paired Monte Carlo replay of the Lesson 14 Bahrain duel."""
from functools import lru_cache
from statistics import median
from math import isfinite
from numbers import Real
from dataclasses import dataclass, replace
import numpy as np
import pandas as pd

from pitwall.paths import DATA, REPORTS
from pitwall.strategy.duel import VER, NOR
from pitwall.strategy.multi_stop import bahrain, Race, Tyre
from pitwall.strategy.hybrid import Settings

BOX = (26, 27, 28, 29)
LAPS = np.arange(26, 31)


@dataclass(frozen=True)
class Assumptions:
    trials: int = 50000
    seed: int = 42
    gap_ms: int = 1800
    ver_prob: tuple = (.15, .30, .40, .15)
    traffic_prob: tuple = (.25, .25, .25, .25)
    pace_sd_ms: float = 100
    wear_sd: float = .10
    warmup_max_ms: int = 800
    lane_scale: float = 1.0

    def __post_init__(self):
        if type(self.trials) is not int or self.trials < 1:
            raise ValueError("Use a positive integer trial count")
        if type(self.seed) is not int or self.seed < 0 or type(self.gap_ms) is not int:
            raise ValueError("Use a nonnegative integer seed and integer gap")
        for p in (self.ver_prob, self.traffic_prob):
            if len(p) != len(BOX) or not all(isinstance(x, Real) and not isinstance(x, bool) and 0 <= x <= 1 for x in p):
                raise ValueError("Need four probabilities between 0 and 1")
        if abs(sum(self.ver_prob) - 1) > 1e-9:
            raise ValueError("Opponent probabilities must sum to one")
        scales = (self.pace_sd_ms, self.wear_sd, self.warmup_max_ms, self.lane_scale)
        if any(not isfinite(x) or x < 0 for x in scales):
            raise ValueError("Noise scales cannot be negative")


def lane_residuals():
    stops = pd.read_csv(DATA / "pit_control_stops.csv")
    lane = stops.loc[(stops.race == "Bahrain") & (stops.reason == "used"), "lane_s"].dropna()
    if lane.empty:
        raise ValueError("No eligible Bahrain lane timings")
    return np.rint(1000 * (lane - lane.median())).to_numpy(dtype=int)


# A fully wet race uses a like-for-like hypothetical intermediate stop.
INTER = Tyre("INTERMEDIATE",97000,90,60,1)


def elapsed(race, age, cfg, rng, residuals, compound="HARD"):
    """Rows are scenarios. Columns are alternative choices for one car."""
    n = cfg.trials
    tyres = {t.name: t for t in race.tyres}
    hard, medium = tyres[compound], tyres["INTERMEDIATE" if compound=="INTERMEDIATE" else "MEDIUM"]
    # Each car draws one set of shocks per trial, reused across its pit choices.
    pace = rng.normal(0, cfg.pace_sd_ms, (n, len(LAPS))).sum(axis=1)
    wear = rng.normal(1, cfg.wear_sd, (n, 2)).clip(min=0)
    lane = rng.choice(residuals, n) * cfg.lane_scale
    warm = rng.uniform(0, cfg.warmup_max_ms, n)
    traffic_draw = rng.random(n)
    delay = rng.uniform(1000, 4000, n)
    columns = []
    for j, box in enumerate(BOX):
        hard_ages = age + np.arange(box - 25)
        medium_ages = np.arange(30 - box)
        driving = (len(hard_ages)*hard.fresh_ms + len(medium_ages)*medium.fresh_ms
                   + hard_ages.sum()*hard.wear_ms*wear[:, 0]
                   + medium_ages.sum()*medium.wear_ms*wear[:, 1])
        traffic = (traffic_draw < cfg.traffic_prob[j]) * delay
        total = driving + pace + race.pit_cost(box) + lane + warm + traffic
        columns.append(np.rint(total).astype(np.int64))
    return np.column_stack(columns)


@lru_cache(maxsize=70)
def profiles(session=9472):
    """Pick a shared four-lap window with broad dry-tyre coverage around midrace."""
    from pitwall.api.archive import recording, grand_prix
    data = recording(session)
    finish = grand_prix(session)["laps"]
    tyres = {t.name:t for t in Settings().tyres}
    if not any(s["compound"] in tyres for s in data["stints"]):
        tyres[INTER.name] = INTER
    stops = {(r["driver_number"],r["lap_number"]) for r in data["pit"]}
    times = {(r["driver_number"],r["lap_number"]):r["lap_duration"] for r in data["laps"]
             if r["lap_duration"] and r["lap_duration"]>0 and not r["is_pit_out_lap"]}
    roster = {d["driver_number"]:d for d in data["drivers"]}
    best, drivers = (-1,0), {}
    target = 25 if session==9472 else finish//2
    for lap in sorted(range(6,finish-4), key=lambda x:abs(x-target)):
        candidates = {}
        for s in data["stints"]:
            n = s["driver_number"]
            if n not in roster or not s["lap_start"] or not s["lap_start"]<=lap-3 or (s["lap_end"] or finish)<lap:
                continue
            compound = s["compound"]
            if compound not in tyres or s["tyre_age_at_start"] is None:
                continue
            keys = [(n,i) for i in range(lap-3,lap+1)]
            if any(k not in times or k in stops for k in keys):
                continue
            driver = roster[n]
            age = lap+1-s["lap_start"]+s["tyre_age_at_start"]
            tyre = tyres[compound]
            # Remove the assumed compound and age effects before applying the next stint.
            pace = median(1000*times[k]-tyre.fresh_ms-(age+k[1]-lap-1)*tyre.wear_ms for k in keys)
            candidates[n] = dict(number=n,code=driver["name_acronym"],name=driver["full_name"].title(),
                                 team=driver["team_name"],compound=compound,age=age,lap=lap,pace_ms=round(pace))
        score = (len(candidates),-abs(lap-target))
        if score>best:
            drivers,best = candidates,score
        if len(drivers)==len(roster):
            break
    return dict(sorted(drivers.items()))


@lru_cache(maxsize=70)
def pit_noise(session):
    from pitwall.api.archive import recording
    values = [r["pit_duration"] for r in recording(session)["pit"] if r.get("pit_duration")
              and 10 <= r["pit_duration"] <= 50]
    if len(values)<4:
        return np.array([-500,0,500])
    return np.rint(1000*(np.asarray(values)-median(values))).clip(-3000,3000)


def simulate(cfg=Assumptions(), *, focus=None, opponent=None, session=9472):
    rng = np.random.default_rng(cfg.seed)
    if focus is None and opponent is None and session == 9472:
        race, residuals = bahrain(), lane_residuals()
        a = dict(age=NOR.age,compound="HARD",lap=25,pace_ms=0)
        b = dict(age=VER.age,compound="HARD",lap=25,pace_ms=0)
    else:
        roster = profiles(session)
        if focus == opponent or focus not in roster or opponent not in roster:
            raise ValueError("Choose two different eligible drivers")
        a,b = roster[focus],roster[opponent]
        # The same fixed pit cost cancels in this one-stop comparison.
        race, residuals = Race(31, (*Settings().tyres, INTER), 0), pit_noise(session)
    delta = (a["pace_ms"] - b["pace_ms"]) * len(LAPS)
    rival = elapsed(race,b["age"],cfg,rng,residuals,b["compound"])
    selected = elapsed(race,a["age"],cfg,rng,residuals,a["compound"])
    choice = rng.choice(len(BOX),size=cfg.trials,p=cfg.ver_prob)
    sampled = rival[np.arange(cfg.trials),choice]
    gaps = cfg.gap_ms + delta + selected - sampled[:,None]
    boxes = np.array(BOX)+a["lap"]-25
    return pd.DataFrame(gaps/1000,columns=boxes),boxes[choice]


def summary(gaps):
    p = (gaps < 0).mean()
    return pd.DataFrame({
        "ahead_pct": 100*p, "tie_pct": 100*(gaps == 0).mean(),
        "behind_pct": 100*(gaps > 0).mean(),
        "mean_gap_s": gaps.mean(), "p10_s": gaps.quantile(.10),
        "median_s": gaps.median(), "p90_s": gaps.quantile(.90),
        "mc_se_pp": 100*np.sqrt(p*(1-p)/len(gaps))
    }).rename_axis("NOR_box")


def by_opponent(gaps, opponent):
    return (100*(gaps < 0).groupby(opponent).mean()).reindex(BOX).rename_axis(
        index="VER_box", columns="NOR_box")


def sensitivity(cfg):
    cases = {"Base": cfg, "VER pits early": replace(cfg, ver_prob=(.65,.25,.05,.05)),
             "Lap 26 traffic": replace(cfg, traffic_prob=(.95,.25,.25,.25)),
             "Fixed pit time": replace(cfg, lane_scale=0)}
    return pd.DataFrame({name: summary(simulate(case)[0]).ahead_pct
                         for name, case in cases.items()}).T


def plot_results(gaps, checks):
    import matplotlib.pyplot as plt
    fig, (ax, right) = plt.subplots(1, 2, figsize=(11,4.4), layout="constrained")
    colors = ["#007969","#305da0","#cf6923","#81528c"]
    for box, color in zip(BOX, colors):
        x = np.sort(gaps[box])
        ax.plot(x, 100*np.arange(1,len(x)+1)/len(x), label=f"Box {box}", color=color, lw=2)
    ax.axvline(0, color="#555", ls="--")
    ax.set(xlim=(-7,9), ylim=(0,100), xlabel="Norris gap at lap 30 (seconds)",
           ylabel="Cumulative probability (%)")
    ax.legend(fontsize=8)
    ax.set_title("Left of zero means Norris leads", loc="left", weight="bold")
    right.imshow(checks, cmap="Blues", vmin=0, vmax=85, aspect="auto")
    for i,row in enumerate(checks.to_numpy()):
        for j,p in enumerate(row):
            right.text(j,i,f"{p:.1f}%",ha="center", va="center",
                       color="white" if p > 48 else "#172940")
    right.set_xticks(range(len(BOX)),BOX)
    right.set_yticks(range(len(checks)),checks.index)
    right.set_xlabel("Norris pit lap")
    right.set_title("Chance of leading under each assumption", loc="left",weight="bold")
    fig.savefig(REPORTS / "charts" / "monte_carlo.png",dpi=140)
    return fig


def tactics(gaps, opponent):
    records = []
    for lap in BOX:
        for strategy, mask in [("Undercut", lap < opponent), ("Same lap", lap == opponent),
                               ("Overcut", lap > opponent)]:
            subset = gaps.loc[mask, lap]
            if len(subset):
                records.append(dict(nor_box=lap, tactic=strategy, trials=len(subset),
                                    ahead_pct=100*(subset < 0).mean(), mean_gap_s=subset.mean()))
    return pd.DataFrame(records)



def main():
    cfg = Assumptions()
    gaps, opponent = simulate(cfg)
    table = summary(gaps)
    tactics(gaps, opponent).to_csv(DATA / "mc_tactics.csv", index=False)
    conditional = by_opponent(gaps, opponent)
    checks = sensitivity(cfg)
    for name, frame in [("mc_summary",table), ("mc_opponent",conditional), ("mc_sensitivity",checks)]:
        print(frame.round(3).to_string())
        frame.to_csv(DATA / f"{name}.csv")
    plot_results(gaps, checks)


if __name__ == "__main__":
    main()


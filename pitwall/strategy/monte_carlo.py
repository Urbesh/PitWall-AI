"""Lesson 15. Paired Monte Carlo replay of the Lesson 14 Bahrain duel."""
from math import isfinite
from numbers import Real
from dataclasses import dataclass, replace
import numpy as np
import pandas as pd

from pitwall.paths import DATA, REPORTS
from pitwall.strategy.duel import VER, NOR
from pitwall.strategy.multi_stop import bahrain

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


def elapsed(race, age, cfg, rng, residuals):
    """Rows are scenarios. Columns are alternative choices for one car."""
    n = cfg.trials
    tyres = {t.name: t for t in race.tyres}
    hard, medium = tyres["HARD"], tyres["MEDIUM"]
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


def simulate(cfg=Assumptions()):
    race = bahrain()
    rng = np.random.default_rng(cfg.seed)
    residuals = lane_residuals()
    ver = elapsed(race, VER.age, cfg, rng, residuals)
    nor = elapsed(race, NOR.age, cfg, rng, residuals)
    choice = rng.choice(len(BOX), size=cfg.trials, p=cfg.ver_prob)
    opponent = ver[np.arange(cfg.trials), choice]
    gaps = cfg.gap_ms + nor - opponent[:, None]
    return pd.DataFrame(gaps / 1000, columns=BOX), np.array(BOX)[choice]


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


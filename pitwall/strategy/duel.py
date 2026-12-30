"""Lesson 14. Two-car pit timing with explicit, hypothetical rejoin delays."""
from dataclasses import dataclass, replace
from itertools import product

import pandas as pd

from pitwall.paths import DATA, REPORTS
from pitwall.strategy.multi_stop import bahrain


@dataclass(frozen=True)
class Car:
    age: int                 # completed laps on the starting hard set
    box: int                 # pit at the END of this lap
    pace_ms: int = 0         # positive means slower on every lap
    warmup_ms: int = 0       # extra cost on first lap of the new set
    traffic_ms: tuple = ()   # extra delays on successive laps after the stop
    service_ms: int = 0      # extra pit loss above the circuit estimate


VER = Car(18, 28)
NOR = Car(16, 26)


def car_trace(race, car, completed, finish):
    tyres = {t.name: t for t in race.tyres}
    hard, medium = tyres["HARD"], tyres["MEDIUM"]
    if not 0 <= completed < car.box < finish <= race.laps:
        raise ValueError("Allow at least one lap after the stop")
    if (car.age < 0 or car.age + car.box - completed > hard.max_laps
            or finish - car.box > medium.max_laps):
        raise ValueError("Tyre age outside the scenario limits")
    if min(car.warmup_ms, car.service_ms, *car.traffic_ms) < 0:
        raise ValueError("Extra delays must be nonnegative")
    rows = []
    for lap in range(completed + 1, finish + 1):
        offset = lap - car.box - 1
        tyre = medium if offset >= 0 else hard
        age = offset if offset >= 0 else car.age + lap - completed - 1
        drive = tyre.fresh_ms + age * tyre.wear_ms + car.pace_ms
        pit = race.pit_cost(lap) + car.service_ms if lap == car.box else 0
        warmup = car.warmup_ms if offset == 0 else 0
        traffic = car.traffic_ms[offset] if 0 <= offset < len(car.traffic_ms) else 0
        rows.append(dict(lap=lap, tyre=tyre.name, age=age, drive_ms=drive,
                         pit_ms=pit, warmup_ms=warmup, traffic_ms=traffic,
                         total_ms=drive + pit + warmup + traffic))
    return pd.DataFrame(rows).set_index("lap")


def duel(race, ver=VER, nor=NOR, gap_ms=1800, completed=25, finish=30):
    """Positive gap means Norris trails. Stop cost is booked once on entry."""
    a = car_trace(race, ver, completed, finish).add_prefix("ver_")
    b = car_trace(race, nor, completed, finish).add_prefix("nor_")
    trace = a.join(b)
    trace["change_ms"] = trace.nor_total_ms - trace.ver_total_ms
    trace["gap_ms"] = gap_ms + trace.change_ms.cumsum()
    trace["gap_s"] = trace.gap_ms / 1000
    return trace


def strategy(ver, nor):
    if nor.box == ver.box:
        return "Same lap"
    return "Undercut" if nor.box < ver.box else "Overcut"


def scenarios():
    return {
        "Undercut": (VER, NOR),
        "Cover next lap": (replace(VER, box=27), NOR),
        "Same lap": (replace(VER, box=26), NOR),
        "Undercut in traffic": (VER, replace(NOR, traffic_ms=(1200, 800))),
        "Overcut": (replace(VER, box=26), replace(NOR, box=28)),
        "Overcut with VER delayed": (replace(VER, box=26, traffic_ms=(3000, 2000)),
                                     replace(NOR, box=28)),
    }


def compare(race):
    records, logs = [], []
    for name, (ver, nor) in scenarios().items():
        trace = duel(race, ver, nor)
        settled = max(ver.box, nor.box) + 1
        gap = trace.gap_ms.iloc[-1]
        records.append(dict(scenario=name, ver_box=ver.box, nor_box=nor.box,
                            after_out_laps=settled, gap_after_out_s=trace.loc[settled,"gap_s"],
                            gap_lap30_s=gap/1000, ahead="NOR" if gap < 0 else "VER" if gap > 0 else "Tie"))
        logs.append(trace.reset_index().assign(scenario=name))
    return pd.DataFrame(records), pd.concat(logs, ignore_index=True)


def response_grid(race):
    gaps = {}
    for v, n in product(range(26,30), repeat=2):
        trace = duel(race, replace(VER, box=v), replace(NOR, box=n))
        gaps[v, n] = trace.gap_s.iloc[-1]
    return pd.Series(gaps).unstack().rename_axis(index="VER box", columns="NOR box")


def plot_duel(logs, grid):
    import matplotlib.pyplot as plt
    from matplotlib.colors import TwoSlopeNorm
    fig, (ax, matrix) = plt.subplots(1, 2, figsize=(11,4.6), layout="constrained")
    for label, color in [("Undercut","#087869"),("Cover next lap","#475677"),
                         ("Undercut in traffic","#c55b20"),("Overcut","#973e78"),
                         ("Overcut with VER delayed","#385dad")]:
        sub = logs[(logs.scenario == label) & (logs.lap >= 29)]
        ax.plot(sub.lap, sub.gap_s, marker="o", color=color, lw=2, label=label)
    ax.axhline(0, ls="--", color="#666")
    ax.set_xticks([29,30])
    ax.set(xlabel="Lap", ylabel="Norris gap (s)   /   Negative means ahead", xlim=(28.9,30.15), ylim=(-2,6))
    ax.legend(fontsize=8, loc="center left", framealpha=.94)
    ax.set_title("After both out-laps", loc="left", weight="bold")
    matrix.imshow(grid, cmap="RdBu_r", norm=TwoSlopeNorm(0), alpha=.58)
    for i,j in product(range(4),repeat=2):
        matrix.text(j,i,f"{grid.iloc[i,j]:+.3f}",ha="center",va="center",fontsize=10)
    matrix.set_xticks(range(4),grid.columns)
    matrix.set_yticks(range(4),grid.index)
    matrix.set(xlabel="Norris pit lap",ylabel="Verstappen pit lap")
    matrix.set_title("Lap 30 gap (s)   /   No extra traffic", loc="left",weight="bold")
    fig.savefig(REPORTS / "charts" / "duel.png",dpi=140)
    return fig


if __name__ == "__main__":
    race = bahrain()
    results, logs = compare(race)
    grid = response_grid(race)
    print(results.to_string(index=False))
    print(grid)
    results.to_csv(DATA / "duel_results.csv",index=False)
    logs.to_csv(DATA / "duel_laps.csv",index=False)
    grid.to_csv(DATA / "duel_grid.csv")
    plot_duel(logs,grid)

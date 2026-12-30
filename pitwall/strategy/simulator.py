"""Lesson 5. Compare one remaining stop with staying out, in seconds."""
from dataclasses import dataclass
from statistics import median
from math import isfinite

import pandas as pd

from pitwall.data.collect import fetch
from pitwall.paths import DATA, REPORTS
from pitwall.analysis.pit_loss import estimate_losses


@dataclass(frozen=True)
class State:
    completed: int
    hard_age: int          # completed laps on the current set
    next_hard_s: float     # expected pace on the next lap without stopping
    pit_loss_s: float


@dataclass(frozen=True)
class Pace:
    # Lesson 5 defaults. Lesson 6 supplies fitted coefficients.
    hard_wear: float = 0.05
    soft_wear: float = 0.12
    fresh_soft_advantage: float = 0.60  # relative to fresh hard
    race_trend: float = 0.0  # common seconds per race lap from the first forecast


def bahrain_state():
    # Freeze the snapshot after lap 32. No later timing enters the simulation.
    completed = 32
    laps = fetch("laps").query("lap_number <= @completed")
    pits = fetch("pit").query("lap_number <= @completed")
    losses = estimate_losses(laps, pits)
    # estimate_losses needs four laps after entry to complete its window.
    cost = losses.loc[losses.status == "used", "loss_s"].median()
    car = laps.query("driver_number == 1").set_index("lap_number")
    recent = car.loc[[30, 31, 32], "lap_duration"]
    stint = fetch("stints").query("driver_number == 1 and lap_start <= @completed")
    current = stint.sort_values("lap_start").iloc[-1]
    if current.compound != "HARD" or current.lap_start >= 30:
        raise ValueError("Expected three normal laps on hard tyres")
    age = int(current.tyre_age_at_start + completed - current.lap_start + 1)
    return State(completed, age, median(recent), float(cost))


def simulate(state, pit_lap=None, pace=Pace(), finish=57):
    """Pit at the END of pit_lap. None keeps the hard tyres to the finish."""
    if any(type(n) is not int or n < 0 for n in (finish, state.completed, state.hard_age)):
        raise ValueError("Use nonnegative integer lap counts")
    if not all(isfinite(v) for v in (state.next_hard_s, state.pit_loss_s, *vars(pace).values())) \
            or state.next_hard_s <= 0 or state.pit_loss_s < 0:
        raise ValueError("Invalid pace or pit loss")
    if finish <= state.completed:
        raise ValueError("Finish must be after the decision")
    if pit_lap is not None and (type(pit_lap) is not int
                                or not state.completed < pit_lap < finish):
        raise ValueError("Choose a future pit lap before the finish")
    age = state.hard_age
    fresh_hard = state.next_hard_s - age * pace.hard_wear
    compound = "HARD"
    elapsed = 0.0
    rows = []
    for lap in range(state.completed + 1, finish + 1):
        if compound == "HARD":
            driving = fresh_hard + age * pace.hard_wear
        else:
            driving = fresh_hard - pace.fresh_soft_advantage + age * pace.soft_wear

        driving += (lap - state.completed - 1) * pace.race_trend

        if driving <= 0 or not isfinite(driving):
            raise ValueError("Invalid lap time")
        # Book the whole pit loss once, even though it spans entry and exit.
        cost = state.pit_loss_s if lap == pit_lap else 0.0
        elapsed += driving + cost
        rows.append(dict(lap=lap, compound=compound, age=age, driving_s=driving,
                         pit_s=cost, elapsed_s=elapsed))
        if lap == pit_lap:
            compound, age = "SOFT", 0
        else:
            age += 1
    return pd.DataFrame(rows)


def compare(state, pace=Pace(), finish=57):
    plans = [None, *range(state.completed + 1, finish)]
    rows = []
    for lap in plans:
        run = simulate(state, lap, pace, finish)
        rows.append(dict(plan="Stay out" if lap is None else f"Box {lap}",
                         remaining_s=run.elapsed_s.iloc[-1]))
    ranking = pd.DataFrame(rows).set_index("plan")
    ranking["gap_s"] = ranking.remaining_s - ranking.remaining_s.min()
    return ranking.sort_values("remaining_s")


def main():
    import matplotlib.pyplot as plt

    state = bahrain_state()
    ranking = compare(state)
    print(state)
    print(ranking.head(3).round(3))
    print(ranking.loc[["Stay out", "Box 33", "Box 38"]].round(3))
    ranking.to_csv(DATA / "strategy_ranking.csv", float_format="%.4f")
    fig, ax = plt.subplots(figsize=(10, 5), layout="constrained")
    baseline = simulate(state)
    runs = []
    for lap, color in [(33, "#086b81"), (38, "#cd511d")]:
        run = simulate(state, lap)
        run["gap_to_stay_s"] = run.elapsed_s - baseline.elapsed_s
        runs.append(run.assign(pit_lap=lap))
        ax.plot(run.lap, run.gap_to_stay_s, "o-", color=color, label=f"Box on lap {lap}")
    pd.concat(runs).to_csv(DATA / "strategy_laps.csv", index=False, float_format="%.4f")
    ax.axhline(0, color="#444", linestyle="--", label="Stay out")
    ax.set(xlabel="Race lap", ylabel="Seconds behind staying out (negative = ahead)")
    ax.set_title("Bahrain 2024   /   Can fresh softs recover the stop cost?",
                 loc="left", weight="bold", pad=12)
    ax.legend()
    ax.grid(axis="y", alpha=.18)
    fig.savefig(REPORTS / "charts" / "strategy.png", dpi=140)
    plt.close(fig)


if __name__ == "__main__":
    main()


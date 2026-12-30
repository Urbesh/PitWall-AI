# %% [markdown]
# PitWall AI · Bahrain 2024
# Lesson 2 | How to read a race
# Start with car 1, Max Verstappen. Run each block in order. Then change CAR to 16 and repeat. The worked answers describe car 1.
# Question to keep in mind — if a car slows down, what evidence would convince you the tyres were responsible?
# %% [markdown]
# 1. Check the data before plotting
# Use raw laps here. The examples.csv file from the prediction lesson deliberately drops pit laps, which would hide the very events we want to see.
# Each lap is identified by both driver_number and lap_number. Each stint is a continuous run on one tyre set. The pit table records visits to the pit lane.
# %%
from pitwall.data.collect import fetch
from pitwall.paths import REPORTS
import matplotlib.pyplot as plt
from matplotlib.patches import Patch
import numpy as np
import pandas as pd

CAR = 1
laps = fetch("laps")
stints = fetch("stints")
pits = fetch("pit")
print(len(laps), "laps |", len(stints), "stints |", len(pits), "pit visits")
print("Missing times:", laps.lap_duration.isna().sum())
assert not laps.duplicated(["driver_number", "lap_number"]).any()

def select_car(table, order):
    return table.loc[table.driver_number == CAR].sort_values(order).copy()

race = select_car(laps, "lap_number")
runs = select_car(stints, "lap_start")
stops = select_car(pits, "lap_number")
print(runs[["lap_start", "lap_end", "compound", "tyre_age_at_start"]].to_string(index=False))
print(stops[["lap_number", "lane_duration", "stop_duration"]].to_string(index=False))

# %% [markdown]
# 2. Plot every lap before filtering
# Put race lap on the horizontal axis and elapsed seconds on the vertical axis. Lower means faster. Draw the line first, then use scatter to highlight two different events.
# %%
colours = {"SOFT": "#cc374e", "HARD": "#2871b9", "MEDIUM": "#cc8c00"}
teal = "#007c78"
plt.rcParams.update({"axes.spines.top": False, "axes.spines.right": False,
                     "axes.spines.left": False, "axes.edgecolor": "#c9d3df",
                     "text.color": "#182a40", "axes.titleweight": "bold",
                     "axes.labelcolor": "#334c64", "ytick.color": "#334c64",
                     "xtick.color": "#334c64", "font.size": 11})
charts = REPORTS / "charts"
charts.mkdir(exist_ok=True)

def show(fig, name):
    fig.savefig(charts / (name + ".png"), dpi=145, bbox_inches="tight")
    plt.show()
    plt.close(fig)

entry = race.lap_number.isin(stops.lap_number)
exit_lap = race.is_pit_out_lap.eq(True)
fig, ax = plt.subplots(figsize=(10, 4), layout="constrained")
ax.plot(race.lap_number, race.lap_duration, ".-", color=teal, label="Lap time")
for mask, label, colour in [(entry, "Pit entry", "#b86200"), (exit_lap, "Pit exit", "#7241ae")]:
    events = race[mask]
    ax.scatter(events.lap_number, events.lap_duration, color=colour, s=55, label=label, zorder=4)
    for lap in events.itertuples():
        ax.annotate(str(lap.lap_number), (lap.lap_number, lap.lap_duration),
                    xytext=(8, 4), textcoords="offset points", color=colour)
ax.set(xlabel="Race lap", ylabel="Lap time (seconds)", title=f"Car {CAR}  /  Full race pace")
ax.grid(axis="y", alpha=.2)
ax.margins(y=.16)
ax.legend(frameon=False, loc="upper left", bbox_to_anchor=(1, 1))
show(fig, "01-pace")
print(race.nsmallest(1, "lap_duration")[["lap_number","lap_duration"]].to_string(index=False))

# %% [markdown]
# Read the peaks
# For car 1, lap 17 took 99.896 s and lap 18 took 117.854 s. The pit event spans a timing line. A spike on the exit lap is a poor measure of tyre wear. Find the second pair of peaks yourself.
# %% [markdown]
# 3. Calculate tyre age and separate the stints
# Count completed laps on the tyres at the start of each lap. A used set may already have several laps on it. On lap 3 the first set has age 3 + (3 − 1) = 5.
# Drop the standing start, pit entries and pit exits. Keep the final lap when it is an ordinary timed lap. Never connect the trend across a tyre change.
# %%
eligible = race[(race.lap_number > 1) & ~entry & ~exit_lap & (race.lap_duration > 0)]
parts = []
for run in runs.itertuples():
    part = eligible[eligible.lap_number.between(run.lap_start, run.lap_end)].copy()
    part["age"] = run.tyre_age_at_start + part.lap_number - run.lap_start
    part["stint"] = run.stint_number
    part["compound"] = run.compound
    parts.append(part)
pace = pd.concat(parts)
assert len(pace) == len(eligible) and pace.lap_number.is_unique
print(pace[["lap_number", "stint", "compound", "age", "lap_duration"]].head().to_string(index=False))

# %% [markdown]
# 4. Fit one straight line per stint
# Each dot is an observed lap. np.polyfit with degree 1 returns a slope and an intercept. A positive slope means the car took longer as the tyres aged. Multiply by 1,000 to express the change in milliseconds per lap of tyre age.
# %%
fig, axes = plt.subplots(1, len(parts), figsize=(11, 4), sharey=True,
                         squeeze=False, layout="constrained")
for ax, run, part in zip(axes[0], runs.itertuples(), parts):
    x, y = part.age, part.lap_duration
    c = colours[run.compound]
    ax.scatter(x, y, color=c, alpha=.75)
    ax.set_title(f"Stint {run.stint_number} · {run.compound.title()}", color=c)
    ax.grid(axis="y", alpha=.2)
    if len(part) >= 2:
        slope, intercept = np.polyfit(x, y, 1)
        ax.plot(x, intercept + slope*x, color=c, lw=2)
        ax.set_xlabel(f"{slope*1000:+.1f} ms per lap")
        print(f"Stint {run.stint_number}: {len(part)} laps, slope {slope:+.4f} s/lap")
axes[0, 0].set_ylabel("Lap time (seconds)")
fig.supxlabel("Tyre age at lap start (completed laps)", fontsize=11)
show(fig, "02-tyres")

# %% [markdown]
# Interpret with care
# Fuel burns off as tyres age. Traffic, driver pace management and track conditions can change too. Call this the observed pace trend. We cannot isolate physical tyre degradation with this plot alone.
# Compare the first and third soft stints. Both use the same compound, yet their overall times differ. Try removing lap 39 from the last stint and refitting. How sensitive is the slope to one fast lap?
# %%
last = parts[-1]
if len(last) >= 3:
    for sample in [last, last.iloc[1:]]:
        slope = np.polyfit(sample.age, sample.lap_duration, 1)[0]
        print(f"From lap {sample.lap_number.min()}: {1000*slope:+.1f} ms/lap")

# %% [markdown]
# 5. Compare pit timing across the field
# Each horizontal bar spans one stint. The first lap is centred on 1, so its left edge is 0.5. Add 1 to the width because both ends count. A diamond sits just after the recorded pit lap. Rows are sorted by first stop, not finishing position.
# %%
order = pits.groupby("driver_number").lap_number.min().sort_values().index
fig, ax = plt.subplots(figsize=(11, 8), layout="constrained")
for row, number in enumerate(order):
    for run in stints[stints.driver_number == number].itertuples():
        ax.barh(row, run.lap_end - run.lap_start + 1, left=run.lap_start - .5,
                height=.68, color=colours[run.compound])
    visits = pits.loc[pits.driver_number == number, "lap_number"]
    ax.scatter(visits + .5, [row]*len(visits), marker="D", s=38, color="#13263b",
               edgecolor="white", zorder=3)
ax.set_yticks(range(len(order)), [f"#{n}" for n in order])
ax.invert_yaxis()
ax.set_xticks([1, 5, 10, 15, 20, 25, 30, 35, 40, 45, 50, 55, 57])
ax.set(xlim=(.5, 57.5), xlabel="Race lap", title="Bahrain 2024  /  Tyre strategy by car")
ax.set_axisbelow(True)
ax.grid(axis="x", alpha=.18)
keys = [Patch(color=colours[c], label=c.title()) for c in sorted(stints.compound.unique())]
keys.append(plt.Line2D([], [], color="#13263b", marker="D", ls="", label="Pit visit"))
ax.legend(handles=keys, loc="upper center", bbox_to_anchor=(.5, -.09), ncol=3, frameon=False)
show(fig, "03-strategy")

# %% [markdown]
# Your turn
# Car 1 switched from soft to hard after lap 17, then back to soft after lap 37. Its pit-lane durations were 25.0 and 24.2 seconds. The stationary times are missing. To estimate time lost we must also estimate how long staying on track would have taken.
# Change CAR to 16 and rerun. Which car pitted first? Which had the steeper second-stint slope? Write one plausible explanation and one thing the data cannot prove.
# Source · OpenF1 historical API, session 9472, laps, stints and pit endpoints. Independent educational analysis.


"""Lesson 4. Estimate the time cost of a pit stop from historical laps."""
from statistics import median

import pandas as pd

from pitwall.data.collect import fetch
from pitwall.paths import DATA, REPORTS


def estimate_losses(laps, pits):
    """Compare each in/out pair with nearby pace on each tyre set."""
    index = laps.set_index(["driver_number", "lap_number"], verify_integrity=True)
    pit_keys = set(zip(pits.driver_number, pits.lap_number))
    rows = []
    for stop in pits.itertuples():
        driver, lap = stop.driver_number, stop.lap_number
        row = dict(driver=driver, lap=lap, lane_s=stop.lane_duration)
        rows.append(row)
        # Require three uninterrupted timed laps on each side of the pair.
        keys = [(driver, n) for n in range(lap - 3, lap + 5)]
        window = index.reindex(keys)
        times = window.lap_duration
        if not times.gt(0).all() or times.isna().any():
            row["status"] = "missing timing"
            continue
        if any(k in pit_keys and k != (driver, lap) for k in keys):
            row["status"] = "another pit stop"
            continue
        if window.is_pit_out_lap.tolist() != [False]*4 + [True] + [False]*3:
            row["status"] = "unexpected out-lap"
            continue
        before, after = times.iloc[:3].median(), times.iloc[-3:].median()
        pair = times.iloc[3] + times.iloc[4]
        row.update(status="used", before_s=before, after_s=after, pair_s=pair,
                   loss_s=pair - before - after)
    return pd.DataFrame(rows)


def main():
    import matplotlib.pyplot as plt

    results = estimate_losses(fetch("laps"), fetch("pit"))
    results.to_csv(DATA / "pit_losses.csv", index=False, float_format="%.3f")
    valid = results[results.status == "used"]
    if valid.empty:
        raise ValueError("No stops with complete timing windows")
    cost = median(valid.loss_s)
    print(results.status.value_counts().to_string())
    print(f"Estimated median loss: {cost:.2f} s")
    print(valid[valid.driver == 1].round(3).to_string(index=False))
    fig, ax = plt.subplots(figsize=(10, 5), layout="constrained")
    ax.scatter(valid.lap, valid.loss_s, color="#007974", alpha=.75, s=48)
    ax.axhline(cost, color="#c33b18", linestyle="--", label=f"Median {cost:.2f} s")
    ax.set(xlabel="Pit entry lap", ylabel="Estimated loss (seconds)")
    ax.set_title(f"Bahrain 2024   /   {len(valid)} of {len(results)} stops with usable timing",
                 loc="left", weight="bold", pad=15)
    ax.grid(axis="y", alpha=.2)
    ax.legend()
    fig.savefig(REPORTS / "charts" / "pit_losses.png", dpi=150)
    plt.close(fig)


if __name__ == "__main__":
    main()

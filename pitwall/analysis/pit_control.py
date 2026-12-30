"""Lesson 12. Compare pit-route time with nearby cars that stayed out."""
from dataclasses import replace

import pandas as pd

from pitwall.paths import DATA, REPORTS
from pitwall.data.race_data import timing, RACE_NAMES
from pitwall.data.race_control import session_data
from pitwall.strategy.simulator import simulate

MODES = ["GREEN", "VSC", "SC"]


def route_windows(laps, pits):
    """Sector 3 of lap n through sector 1 of n+1. Exact driver/lap join."""
    keys = ["driver_number", "lap_number"]
    a = laps[keys + ["date_start", "lap_duration", "duration_sector_3", "is_pit_out_lap"]].copy()
    b = laps[keys + ["duration_sector_1", "is_pit_out_lap"]].copy()
    b["lap_number"] -= 1
    b = b.rename(columns={"is_pit_out_lap":"out_next"})
    w = a.merge(b, on=keys, how="left", validate="one_to_one")
    w = w.merge(pits[keys + ["lane_duration"]], on=keys, how="outer",
                indicator=True, validate="one_to_one")
    w["pit"] = w.pop("_merge").ne("left_only")
    w["route_s"] = w.duration_sector_3 + w.duration_sector_1
    line = pd.to_datetime(w.date_start, format="mixed", utc=True) + pd.to_timedelta(w.lap_duration, unit="s")
    w["start"] = line - pd.to_timedelta(w.duration_sector_3, unit="s")
    w["end"] = line + pd.to_timedelta(w.duration_sector_1, unit="s")
    return w


def classify(w, periods):
    """Keep a mode only when it spans the entire route. Exclude isolated yellows."""
    w = w.copy()
    w["mode"] = "GREEN"
    for p in periods.sort_values("start").itertuples():
        overlap = (w.start < p.end) & (w.end > p.start)
        full = (w.start >= p.start) & (w.end <= p.end)
        if p.kind == "YELLOW":
            w.loc[overlap & w["mode"].eq("GREEN"), "mode"] = "YELLOW"
        elif p.kind == "RED":
            w.loc[overlap, "mode"] = "RED"
        else:
            w.loc[overlap & ~full, "mode"] = "TRANSITION"
            w.loc[full, "mode"] = p.kind
    invalid = (w.start.isna() | w.end.isna() | ~w.duration_sector_3.gt(0)
               | ~w.duration_sector_1.gt(0))
    w.loc[invalid, "mode"] = "UNKNOWN"
    return w


def match_stops(w, radius=45, minimum=3):
    """One race at a time. Use the closest five eligible cars by sector start."""
    peers = w[~w.pit & w.is_pit_out_lap.eq(False) & w.out_next.eq(False)]
    records = []
    for r in w[w.pit].itertuples():
        row = dict(driver=r.driver_number, lap=r.lap_number, mode=r.mode, lane_s=r.lane_duration,
                   route_s=r.route_s, start=r.start, end=r.end, peers=0)
        records.append(row)
        if r.mode not in MODES:
            row["reason"] = r.mode
            continue
        if pd.isna(r.out_next) or not r.out_next:
            row["reason"] = "unconfirmed exit"
            continue
        pool = peers[(peers["mode"] == r.mode) & (peers.driver_number != r.driver_number)].copy()
        pool["distance"] = (pool.start - r.start).dt.total_seconds().abs()
        near = pool[pool.distance <= radius].sort_values("distance").drop_duplicates("driver_number").head(5)
        row["peers"] = len(near)
        if len(near) < minimum:
            row["reason"] = "too few peers"
            continue
        reference = near.route_s.median()
        row.update(reason="used", reference_s=reference, loss_s=r.route_s-reference,
                   peer_ids=" ".join(near.driver_number.astype(str)))
    return pd.DataFrame(records)


def collect_stops(radius=45):
    frames = []
    for session, race in RACE_NAMES.items():
        periods, _, _ = session_data(session)
        routes = route_windows(timing(session, "laps"), timing(session, "pit"))
        estimates = match_stops(classify(routes, periods), radius)
        frames.append(estimates.assign(race=race, session_key=session))
    return pd.concat(frames, ignore_index=True)


def summarize(stops):
    used = stops[stops.reason == "used"].copy()
    green = used[used["mode"] == "GREEN"].groupby("race").loss_s.median()
    used["saving_s"] = used.race.map(green) - used.loss_s
    return used.groupby("mode").agg(stops=("loss_s","size"), races=("race","nunique"),
        median_loss_s=("loss_s","median"), q25=("loss_s",lambda x: x.quantile(.25)),
        q75=("loss_s",lambda x: x.quantile(.75)), matched_savings=("saving_s","count"),
        median_saving_s=("saving_s","median")).reindex(MODES)


def scenario(state, pit_lap, stops, race, mode, **kwargs):
    """What-if only. Change the one-time cost and keep driving pace fixed."""
    subset = stops[(stops.race == race) & (stops["mode"] == mode) & (stops.reason == "used")]
    if mode not in MODES or subset.empty:
        raise ValueError("No eligible stops for this circuit and mode")
    cost = float(subset.loss_s.median())
    if cost < 0:
        raise ValueError("Negative median is unsuitable for simulation")
    return simulate(replace(state, pit_loss_s=cost), pit_lap, **kwargs)


def plot_costs(stops):
    import matplotlib.pyplot as plt
    used = stops[stops.reason == "used"]
    races = ["Saudi Arabia", "China", "Miami"]
    fig, ax = plt.subplots(figsize=(9, 4.6), layout="constrained")
    for offset, mode, color in [(-.21,"GREEN","#08746c"),(0,"VSC","#cd6616"),(.21,"SC","#315c9e")]:
        for i, race in enumerate(races):
            group = used[(used.race == race) & (used["mode"] == mode)]
            if group.empty:
                continue
            x = i + offset
            ax.scatter([x]*len(group), group.loss_s, s=20, alpha=.5, color=color)
            y = group.loss_s.median()
            ax.hlines(y, x-.08, x+.08, colors=color, lw=3)
            ax.text(x, group.loss_s.max()+1.4, f"{y:.1f}s", ha="center", color=color)
        ax.plot([], [], color=color, label=mode, lw=3)
    ax.set_xticks(range(3), races)
    ax.set_ylabel("Estimated loss (seconds)")
    ax.set_title("Pit-stop loss by circuit   /   Dots are stops, bars are medians", loc="left", weight="bold")
    ax.axhline(0, color="#999", linestyle="--", linewidth=.8)
    ax.legend(ncol=3, loc="lower left")
    ax.set_ylim(-9, used[used.race.isin(races)].loss_s.max()+5)
    fig.savefig(REPORTS / "charts" / "pit_control.png", dpi=145)
    return fig


def main():
    stops = collect_stops()
    report = summarize(stops)
    checks = pd.concat({r: summarize(stops if r == 45 else collect_stops(r))
                        for r in [30, 45, 60]}, names=["radius_s"])
    by_race = stops[stops.reason == "used"].groupby(["race","mode"]).loss_s.agg(["size","median"])
    print(report.round(3))
    print(checks[["stops","median_loss_s","median_saving_s"]].round(3))
    stops.to_csv(DATA / "pit_control_stops.csv", index=False)
    report.to_csv(DATA / "pit_control_summary.csv")
    checks.to_csv(DATA / "pit_control_sensitivity.csv")
    by_race.to_csv(DATA / "pit_control_circuits.csv")
    plot_costs(stops)


if __name__ == "__main__":
    main()


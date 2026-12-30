"""Lesson 8. Attribute historical lap and forecast errors to control periods."""
import pandas as pd

from pitwall.paths import DATA, REPORTS
from pitwall.models.multi_race import TRAIN, VALIDATION, TEST, HORIZON, make_pairs, fit, select, evaluate
from pitwall.data.race_data import RACES, timing, race

KEYS = ["session_key", "driver_number", "lap_number"]
FLAGS = ["SC", "VSC", "RED", "YELLOW"]
DEPLOY = {"SAFETY CAR DEPLOYED": "SC", "VIRTUAL SAFETY CAR DEPLOYED": "VSC",
          "RED FLAG": "RED", "SESSION ABORTED": "RED"}


def intervals(events, finish):
    """Build half-open UTC intervals for one session. Track sector yellows separately."""
    if events.session_key.nunique() != 1:
        raise ValueError("Expected events from one race")
    rows, active = [], {}

    def close(key, when, reason):
        if key in active:
            kind, start = active.pop(key)
            if start < when:
                rows.append(dict(kind=kind, start=start, end=when, sector=key, ended_by=reason))

    for e in events.sort_values("date", kind="stable").itertuples():
        msg, at = e.message, e.date
        if at > finish:
            break
        current = active.get("track", (None,))[0]
        if msg in DEPLOY:
            kind = DEPLOY[msg]
            if kind != current:
                close("track", at, msg)
                active["track"] = (kind, at)
        elif msg == "TRACK CLEAR" and current in ("SC", "VSC"):
            close("track", at, msg)
        elif msg == "SESSION STARTED" and current == "RED":
            close("track", at, msg)
        elif e.scope == "Sector":
            key = str(int(e.sector))
            if e.flag in ("YELLOW", "DOUBLE YELLOW"):
                active.setdefault(key, ("YELLOW", at))
            elif e.flag == "CLEAR":
                close(key, at, msg)
    for key in list(active):
        close(key, finish, "end of timing")
    return pd.DataFrame(rows, columns=["kind", "start", "end", "sector", "ended_by"])


def label_windows(frame, periods):
    """Conservative overlap anywhere in [start, end), including partial laps."""
    out = frame.copy()
    for kind in FLAGS:
        out[kind] = False
    for p in periods.itertuples():
        overlap = (out.start < p.end) & (out.end > p.start)
        out.loc[overlap, p.kind] = True
    unknown = out.start.isna() | out.end.isna() | (out.end <= out.start)
    out["status"] = "CLEAR"
    for kind in ["YELLOW", "VSC", "SC", "RED"]:
        out.loc[out[kind], "status"] = kind
    out.loc[unknown, "status"] = "UNKNOWN"
    return out


def session_data(session):
    laps = timing(session, "laps")[KEYS + ["date_start", "lap_duration"]].copy()
    laps["start"] = pd.to_datetime(laps.date_start, utc=True, format="mixed")
    laps["end"] = laps.start + pd.to_timedelta(laps.lap_duration, unit="s")
    events = timing(session, "race_control")
    events["date"] = pd.to_datetime(events.date, utc=True, format="mixed")
    periods = intervals(events, laps.end.max())
    tagged = label_windows(laps, periods)
    # Cover the entire forecast, including the starting lap and any intervening pit lap.
    pairs = make_pairs(race(session))
    ends = laps[KEYS + ["end"]].copy()
    ends["lap_number"] -= HORIZON
    pairs = pairs.merge(laps[KEYS + ["start"]], on=KEYS, validate="one_to_one")
    pairs = pairs.merge(ends, on=KEYS, validate="one_to_one")
    return periods.assign(session_key=session), tagged, label_windows(pairs, periods)


def diagnose(pairs):
    # Repeat Lesson 7 unchanged. Future flags are diagnostic labels only.
    train = pairs[pairs.session_key.isin(TRAIN)]
    valid = pairs[pairs.session_key == VALIDATION]
    winner = select(train, valid).index[0]
    model = fit(pd.concat([train, valid]), winner)
    results = evaluate(model, pairs[pairs.session_key == TEST])
    return results


def plot_miami(laps, periods):
    import matplotlib.pyplot as plt
    import matplotlib.dates as mdates
    car = laps.query("session_key == 9507 and driver_number == 4 and 21 <= lap_number <= 35")
    fig, ax = plt.subplots(figsize=(10, 4.5), layout="constrained")
    for p in periods.query("session_key == 9507 and kind in ['SC','VSC']").itertuples():
        ax.axvspan(p.start, p.end, color="#f3bd47" if p.kind == "SC" else "#8acbc4",
                   alpha=.46, label=p.kind)
    for lap in car.itertuples():
        ax.hlines(lap.lap_duration, lap.start, lap.end, color="#183b59", linewidth=4)
        ax.text(lap.start + (lap.end-lap.start)/2, lap.lap_duration+3, str(lap.lap_number),
                ha="center", fontsize=9)
    ax.set(xlabel="UTC   /   Numbers above bars are lap numbers", ylabel="Lap time (s)", ylim=(85,170))
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%H:%M", tz="UTC"))
    ax.set_title("Miami 2024   /   Driver 4 and race control", loc="left", weight="bold")
    ax.legend(loc="upper left")
    fig.savefig(REPORTS / "charts" / "miami_control.png", dpi=145)
    return fig


def main():
    blocks = [session_data(s) for s in RACES]
    periods, laps, pairs = [pd.concat(items, ignore_index=True) for items in zip(*blocks)]
    results = diagnose(pairs)
    for name, frame in [("control_periods", periods), ("control_laps", laps),
                        ("control_windows", pairs), ("miami_control_errors", results)]:
        frame.to_csv(DATA / f"{name}.csv", index=False)
    print(pd.crosstab(pairs.session_key.map(RACES), pairs.status))
    print(results.groupby("status").model_error.agg(["size","mean","sum"]))
    print(results.groupby(results.status.eq("CLEAR"))[["baseline_error","model_error"]].mean())
    print(results.nlargest(40,"model_error").status.value_counts())
    plot_miami(laps, periods)


if __name__ == "__main__":
    main()

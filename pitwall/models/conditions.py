"""Lesson 10. End-of-lap features for conditional five-lap forecasts."""
from datetime import timedelta
import pandas as pd
from sklearn.impute import SimpleImputer
from sklearn.linear_model import HuberRegressor
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from pitwall.paths import DATA, REPORTS
from pitwall.models.green_flag import green_only, features, TRAIN, VALIDATION, IMOLA
from pitwall.models.multi_race import TEST as MIAMI
from pitwall.data.race_control import session_data
from pitwall.data.race_data import timing, RACE_NAMES

BARCELONA = 9539
# Scheduled distances, fixed before the race. Never infer from the final lap.
DISTANCE = {9472:57, 9480:50, 9488:58, 9496:53, 9673:56, 9507:57, 9515:63, 9539:66, 9550:71}
WEATHER = ["track_temperature", "air_temperature", "humidity"]
FORM = ["last_change", "vs_recent", "spread_3"]
CONTEXT = ["progress", "relative_age", "field_pace", "driver_delta"]
TRAFFIC = ["gap_s", "close_ahead"]
GROUPS = {"Tyres": [], "Recent pace": FORM, "Race context": FORM + CONTEXT,
          "Traffic": FORM + CONTEXT + TRAFFIC, "Weather": FORM + CONTEXT + TRAFFIC + WEATHER}


def attach(rows, readings, fields, stamp, seconds, by=None):
    """One session per call. Ignore readings later than the forecast or too old."""
    keys = [by] if by else []
    right = readings[["date", *keys, *fields]].rename(columns={"date": stamp})
    right[stamp] = pd.to_datetime(right[stamp], utc=True, format="mixed")
    return pd.merge_asof(rows.sort_values("decision"), right.dropna(subset=[stamp]).sort_values(stamp),
                         left_on="decision", right_on=stamp, by=by, direction="backward",
                         tolerance=timedelta(seconds=seconds))


def add_history(rows, laps):
    # Use original completed laps, never a list filtered by future eligibility.
    rows = rows.copy()
    recent = laps[(laps.status == "CLEAR") & (laps.lap_duration > 0)].copy()
    for lag in [1, 2]:
        previous = recent[["driver_number", "lap_number", "lap_duration"]].copy()
        previous["lap_number"] += lag
        previous = previous.rename(columns={"lap_duration": f"prev{lag}"})
        rows = rows.merge(previous, on=["driver_number", "lap_number"], how="left", validate="one_to_one")
        # The first lap on this set may be a pit exit. Exclude it from history.
        rows.loc[rows.lap_number - lag <= rows.lap_start, f"prev{lag}"] = float("nan")
    rows["last_change"] = rows.lap_duration - rows.prev1
    rows["vs_recent"] = rows.lap_duration - (rows.prev1 + rows.prev2) / 2
    rows["spread_3"] = rows[["prev2","prev1","lap_duration"]].std(axis=1, skipna=False)
    # A trailing field median is a circuit pace proxy. It includes completed laps only.
    field = recent.sort_values("end").set_index("end").lap_duration.rolling("300s").median()
    samples = field.rename("field_pace").rename_axis("date").reset_index()
    rows = attach(rows, samples, ["field_pace"], "field_at", 300)
    rows["driver_delta"] = (rows.prev1 + rows.prev2) / 2 - rows.field_pace
    return rows


def build_session(session, typical):
    _, laps, windows = session_data(session)
    rows = green_only(windows)
    rows["decision"] = rows.start + pd.to_timedelta(rows.lap_duration, unit="s")
    starts = timing(session, "stints")[["driver_number","stint_number","lap_start"]]
    rows = rows.merge(starts, on=["driver_number","stint_number"], validate="many_to_one")
    rows = add_history(rows, laps)
    rows["progress"] = rows.lap_number / DISTANCE[session]
    rows["relative_age"] = rows.age / rows.compound.map(typical).astype(float)
    rows = attach(rows, timing(session, "weather"), WEATHER, "weather_at", 120)
    rows = attach(rows, timing(session, "intervals"), ["interval"], "gap_at", 15, "driver_number")
    gap = pd.to_numeric(rows.interval, errors="coerce")
    rows["gap_s"] = gap.where(gap > 0)
    rows["close_ahead"] = rows.gap_s.le(1).astype(float).where(rows.gap_s.notna())
    return rows


def build(sessions):
    history, blocks = [], []
    sessions = list(sessions)
    if not sessions or sessions != [s for s in DISTANCE if s in sessions]:
        raise ValueError("Use each race once in calendar order")
    for s in sessions:
        typical = pd.concat(history).groupby("compound").length.median() if history else {}
        blocks.append(build_session(s, typical))
        stints = timing(s, "stints")
        history.append(stints.assign(length=stints.lap_end-stints.lap_start+1))
    return pd.concat(blocks, ignore_index=True)


def design(rows, group):
    return pd.concat([features(rows, True), rows[GROUPS[group]]], axis=1)


def train_model(train, group):
    pipeline = make_pipeline(SimpleImputer(strategy="median"), StandardScaler(),
                             HuberRegressor(max_iter=2000))
    return pipeline.fit(design(train, group), train.change)


def compare(train, valid):
    if set(train.session_key) & set(valid.session_key):
        raise ValueError("Race overlap")
    scores = {}
    for group in GROUPS:
        model = train_model(train, group)
        pred = model.predict(design(valid, group))
        scores[group] = (valid.change - pred).abs().mean()
    return pd.Series(scores, name="MAE_s")


def test_scores(train, test, group):
    out = test.copy()
    out["Repeat"] = out.lap_duration
    for label, bundle in [("Tyres", "Tyres"), ("Selected", group), ("All", "Weather")]:
        model = train_model(train, bundle)
        out[label] = out.lap_duration + model.predict(design(test, bundle))
    errors = out[["Repeat","Tyres","Selected","All"]].sub(out.lap_duration_end, axis=0).abs()
    table = errors.groupby(out.compound).mean()
    table.loc["Overall"] = errors.mean()
    return out, table


def plot_results(scores, table):
    import matplotlib.pyplot as plt
    fig, axes = plt.subplots(1, 2, figsize=(11, 4.2), layout="constrained")
    for ax, title, values, labels in [
        (axes[0], "China  /  Add one group at a time", scores,
         ["Tyres", "+ Recent pace", "+ Race context", "+ Traffic", "+ Weather"]),
        (axes[1], "Barcelona  /  Held-out race", table.loc["Overall"],
         ["Repeat lap", "Tyres", "Selected", "All features"])]:
        colors = ["#0b796d" if k in ("Traffic", "Selected") else "#8199ab" for k in values.index]
        bars = ax.barh(labels, values, color=colors, height=.65)
        ax.bar_label(bars, fmt="%.3f", padding=4)
        ax.set_xlim(0,.68)
        ax.invert_yaxis()
        ax.set_title(title, weight="bold", loc="left")
        ax.set_xlabel("Mean absolute error (seconds)   ·   lower is better")
        ax.spines[["top","right","left"]].set_visible(False)
    fig.savefig(REPORTS / "charts" / "conditions.png", dpi=140)
    return fig



def main():
    dev = build([*TRAIN, VALIDATION, MIAMI, IMOLA])
    scores = compare(dev[dev.session_key.isin(TRAIN)], dev[dev.session_key == VALIDATION])
    winner = scores.idxmin()
    print(scores, winner, flush=True)
    # Keep Barcelona separate until selection. Refit on all seven previous races.
    history = pd.concat([timing(s, "stints") for s in [*TRAIN, VALIDATION, MIAMI, IMOLA]])
    typical = (history.lap_end-history.lap_start+1).groupby(history.compound).median()
    test = build_session(BARCELONA, typical)
    out, table = test_scores(dev, test, winner)
    print(len(dev), len(test), table)
    print(test[WEATHER+TRAFFIC+CONTEXT+FORM].count())
    dev.to_csv(DATA / "condition_features.csv", index=False)
    scores.to_csv(DATA / "conditions_china.csv")
    out.to_csv(DATA / "conditions_barcelona.csv", index=False)
    table.to_csv(DATA / "conditions_scores.csv")
    plot_results(scores, table)
    return scores, table


if __name__ == "__main__":
    main()



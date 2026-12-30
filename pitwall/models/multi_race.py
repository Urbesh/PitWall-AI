"""Lesson 7. Five-lap conditional pace forecasts across race weekends."""
import pandas as pd
from sklearn.linear_model import HuberRegressor, Ridge
from sklearn.metrics import mean_absolute_error

from pitwall.paths import DATA, REPORTS
from pitwall.data.race_data import RACES, race

TRAIN = (9472, 9480, 9488, 9496)
VALIDATION = 9673
TEST = 9507
HORIZON = 5
TYRES = ("HARD", "MEDIUM", "SOFT")
FEATURES = ["hard_age", "medium_age", "soft_age", "medium", "soft"]


def tyre_terms(rows):
    # Hard is the reference compound for fresh-tyre offsets.
    x = pd.DataFrame(index=rows.index)
    for tyre in TYRES:
        flag = rows.compound.eq(tyre).astype(float)
        x[tyre.lower() + "_age"] = rows.age * flag
        if tyre != "HARD":
            x[tyre.lower()] = flag
    return x[FEATURES]


def make_pairs(rows):
    """Match exact lap numbers, even when the intervening laps include a stop."""
    keys = ["session_key", "driver_number", "lap_number"]
    cols = keys + ["compound", "age", "lap_duration", "stint_number"]
    start = rows.loc[rows.compound.isin(TYRES), cols].copy()
    end = start.copy()
    end["lap_number"] -= HORIZON
    pairs = start.merge(end, on=keys, suffixes=("", "_end"), validate="one_to_one")
    future = pairs[["compound_end", "age_end"]].rename(
        columns={"compound_end": "compound", "age_end": "age"})
    pairs[FEATURES] = tyre_terms(future) - tyre_terms(pairs)
    pairs["change"] = pairs.lap_duration_end - pairs.lap_duration
    pairs["stop"] = pairs.stint_number != pairs.stint_number_end
    return pairs


def load_sessions(sessions):
    return pd.concat([make_pairs(race(s)) for s in sessions], ignore_index=True)


def fit(rows, name):
    if name == "Ridge":
        model = Ridge(alpha=1.0)
    elif name == "Huber":
        model = HuberRegressor(epsilon=1.35, max_iter=1000)
    else:
        raise ValueError("Unknown model")
    return model.fit(rows[FEATURES], rows.change)


def select(train, valid):
    if set(train.session_key) & set(valid.session_key):
        raise ValueError("Training and validation races overlap")
    scores = {}
    for name in ("Ridge", "Huber"):
        model = fit(train, name)
        scores[name] = mean_absolute_error(valid.change, model.predict(valid[FEATURES]))
    return pd.Series(scores, name="validation_mae_s").sort_values()


def evaluate(model, test):
    out = test.copy()
    out["forecast"] = out.lap_duration + model.predict(out[FEATURES])
    out["baseline_error"] = out.change.abs()
    out["model_error"] = (out.forecast - out.lap_duration_end).abs()
    return out


def summarize(out):
    groups = {"All": out, "Same stint": out[~out.stop], "Across stop": out[out.stop]}
    groups.update({t: out[out.compound_end == t] for t in TYRES})
    return pd.DataFrame({name: dict(pairs=len(g), baseline=g.baseline_error.mean(),
                                    model=g.model_error.mean(),
                                    median_error=g.model_error.median())
                         for name, g in groups.items()}).T


def plot_scores(scores, winner):
    import matplotlib.pyplot as plt
    fig, ax = plt.subplots(figsize=(8, 4), layout="constrained")
    scores.loc[["All", "Same stint", "Across stop"], ["baseline", "model"]].rename(
        columns={"baseline": "Repeat current lap", "model": winner}
    ).plot.barh(ax=ax, color=["#9aabb8", "#08796e"], width=.72)
    ax.set_title("Miami 2024   /   Five-lap forecast error", loc="left", weight="bold")
    ax.set_xlabel("Mean absolute error (seconds)   ·   lower is better")
    for bars in ax.containers:
        ax.bar_label(bars, fmt="%.3f", padding=4)
    ax.margins(x=.2)
    ax.legend(loc="lower right", framealpha=1)
    fig.savefig(REPORTS / "charts" / "multi_race.png", dpi=150)
    return fig


def plot_errors(results):
    import matplotlib.pyplot as plt
    fig, ax = plt.subplots(figsize=(9, 4), layout="constrained")
    by_lap = results.groupby("lap_number").model_error.mean()
    ax.bar(by_lap.index, by_lap, color="#126883")
    ax.set(xlabel="Starting lap of each five-lap forecast", ylabel="Mean absolute error (s)")
    ax.set_title("Miami 2024   /   Where forecasts went wrong", loc="left", weight="bold")
    fig.savefig(REPORTS / "charts" / "miami_errors.png", dpi=145)
    return fig


def main():
    train, valid = load_sessions(TRAIN), load_sessions([VALIDATION])
    scores = select(train, valid)
    winner = scores.index[0]
    print(scores, flush=True)
    final = fit(pd.concat([train, valid], ignore_index=True), winner)
    test = load_sessions([TEST])
    results = evaluate(final, test)
    report = summarize(results)
    print(pd.concat([train, valid, test]).session_key.map(RACES).value_counts(sort=False))
    print(report.round(4))
    print(dict(zip(FEATURES, final.coef_)), final.intercept_)
    scores.to_csv(DATA / "validation_mae.csv")
    results.to_csv(DATA / "miami_predictions.csv", index=False)
    report.to_csv(DATA / "miami_summary.csv")
    plot_scores(report, winner)
    plot_errors(results)


if __name__ == "__main__":
    main()


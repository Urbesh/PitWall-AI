"""Lesson 11. Expanding race folds with a separate Austrian test."""
import pandas as pd
from xgboost import XGBRegressor

from pitwall.paths import DATA, REPORTS, MODEL
from pitwall.models.conditions import (TRAIN, VALIDATION, MIAMI, IMOLA, BARCELONA, build,
                        build_session, design, train_model)
from pitwall.data.race_data import RACE_NAMES, timing

DEVELOPMENT = (*TRAIN, VALIDATION, MIAMI, IMOLA, BARCELONA)
AUSTRIA = 9550
GRID = {f"d{d}_t{n}": (d, n) for d in (2, 4, 6) for n in (60, 150)}


def folds(rows):
    """Expand by one full race. Session IDs are not chronological."""
    if set(rows.session_key) != set(DEVELOPMENT):
        raise ValueError("Expected exactly eight development races")
    for i in range(len(TRAIN), len(DEVELOPMENT)):
        train = rows[rows.session_key.isin(DEVELOPMENT[:i])]
        valid = rows[rows.session_key == DEVELOPMENT[i]]
        if train.decision.max() >= valid.decision.min():
            raise ValueError("Training must precede validation")
        yield RACE_NAMES[DEVELOPMENT[i]], train, valid


def fit_tree(x, y, config):
    depth, trees = GRID[config]
    model = XGBRegressor(objective="reg:absoluteerror", tree_method="hist",
                         max_depth=depth, n_estimators=trees, learning_rate=0.05,
                         min_child_weight=10, random_state=42, n_jobs=2)
    return model.fit(x, y)


def walk_forward(rows):
    scores = []
    for race, train, valid in folds(rows):
        x, future = design(train, "Traffic"), design(valid, "Traffic")
        record = {"race": race, "train_n": len(train), "valid_n": len(valid),
                  "Repeat": valid.change.abs().mean()}
        huber = train_model(train, "Traffic")
        record["Huber"] = (valid.change - huber.predict(future)).abs().mean()
        for config in GRID:
            tree = fit_tree(x, train.change, config)
            record[config] = (valid.change - tree.predict(future)).abs().mean()
        scores.append(record)
    return pd.DataFrame(scores).set_index("race")


def select_tree(scores):
    return scores[list(GRID)].mean().idxmin()


def holdout():
    history = pd.concat([timing(s, "stints") for s in DEVELOPMENT])
    typical = (history.lap_end - history.lap_start + 1).groupby(history.compound).median()
    return build_session(AUSTRIA, typical)


def final_test(dev, test, config):
    if set(dev.session_key) != set(DEVELOPMENT) or set(test.session_key) != {AUSTRIA}:
        raise ValueError("Use only development races for fitting and Austria for testing")
    x, future = design(dev, "Traffic"), design(test, "Traffic")
    tree = fit_tree(x, dev.change, config)
    huber = train_model(dev, "Traffic")
    out = test[["driver_number","lap_number","compound","lap_duration","lap_duration_end"]].copy()
    out["Repeat"] = test.lap_duration
    out["Huber"] = test.lap_duration + huber.predict(future)
    out["XGBoost"] = test.lap_duration + tree.predict(future)
    errors = out[["Repeat","Huber","XGBoost"]].sub(test.lap_duration_end, axis=0).abs()
    summary = errors.groupby(test.compound).mean()
    summary.loc["Overall"] = errors.mean()
    importance = pd.Series(tree.feature_importances_, index=x.columns, name="gain").sort_values(ascending=False)
    return out, summary, importance, tree


def plot_scores(scores, config, report):
    import matplotlib.pyplot as plt
    fig, axes = plt.subplots(1, 2, figsize=(11, 4), layout="constrained",
                             gridspec_kw={"width_ratios":[2.2, 1]})
    colors = ["#9baaba", "#da7b32", "#08746c"]
    data = scores[["Repeat","Huber",config]].rename(columns={config:"XGBoost"})
    data.plot.bar(ax=axes[0], rot=0, color=colors, width=.75)
    axes[0].set(title="Expanding validation   /   Lower is better", xlabel="",
                ylabel="Mean absolute error (seconds)", ylim=(0,.72))
    axes[0].legend(ncol=3, loc="upper center", frameon=False)
    bars = axes[1].bar(report.columns, report.loc["Overall"], color=colors)
    axes[1].bar_label(bars, fmt="%.3f", padding=4)
    axes[1].set(title="Austria   /   Final test", ylim=(0,.72))
    for ax in axes:
        ax.spines[["top","right"]].set_visible(False)
    fig.savefig(REPORTS / "charts" / "walk_forward.png", dpi=150)
    return fig



def main():
    dev = build(DEVELOPMENT)
    scores = walk_forward(dev)
    config = select_tree(scores)
    print(scores.round(4).to_string(), flush=True)
    print(scores[list(GRID)].mean().round(5), config, flush=True)
    out, report, gain, tree = final_test(dev, holdout(), config)
    print(len(out), report, gain.head(), sep="\n")
    scores.to_csv(DATA / "race_folds.csv")
    out.to_csv(DATA / "austria_predictions.csv", index=False)
    report.to_csv(DATA / "austria_scores.csv")
    gain.to_csv(DATA / "xgb_gain.csv")
    tree.save_model(MODEL)
    plot_scores(scores, config, report)


if __name__ == "__main__":
    main()


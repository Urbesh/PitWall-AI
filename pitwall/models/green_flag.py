"""Lesson 9. Conditional five-lap pace drift on a single dry tyre set."""
import pandas as pd
from sklearn.linear_model import HuberRegressor, Ridge
from sklearn.metrics import mean_absolute_error

from pitwall.paths import DATA, REPORTS
from pitwall.models.multi_race import TRAIN, VALIDATION, TYRES, HORIZON
from pitwall.data.race_control import session_data

IMOLA = 9515
CANDIDATES = ("Ridge linear", "Huber linear", "Ridge quadratic", "Huber quadratic")


def green_only(rows):
    # These are historical inclusion rules. They are never model inputs.
    keep = (rows.status.eq("CLEAR") & rows.stop.eq(False)
            & rows.compound.isin(TYRES) & rows.compound.eq(rows.compound_end)
            & rows.age_end.eq(rows.age + HORIZON))
    return rows.loc[keep].reset_index(drop=True)


def load_green(sessions):
    windows = pd.concat([session_data(s)[2] for s in sessions], ignore_index=True)
    return green_only(windows)


def features(rows, quadratic):
    """One intercept and one age curve per compound. Age is in tens of laps."""
    if not rows.compound.isin(TYRES).all():
        raise ValueError("Expected a dry tyre compound")
    x = pd.DataFrame(index=rows.index)
    age = rows.age / 10
    for tyre in TYRES:
        flag = rows.compound.eq(tyre).astype(float)
        x[tyre] = flag
        x[tyre + "_age"] = flag * age
        if quadratic:
            x[tyre + "_age2"] = flag * age ** 2
    return x


def train_model(train, name):
    if name not in CANDIDATES:
        raise ValueError("Unknown model")
    if set(train.compound) != set(TYRES):
        raise ValueError("Training needs examples of each compound")
    if name.startswith("Ridge"):
        model = Ridge(alpha=1.0, fit_intercept=False)
    else:
        model = HuberRegressor(epsilon=1.35, fit_intercept=False, max_iter=2000)
    x = features(train, name.endswith("quadratic"))
    return model.fit(x, train.change)


def forecast(model, rows):
    quadratic = "HARD_age2" in model.feature_names_in_
    return rows.lap_duration + model.predict(features(rows, quadratic))


def validate(train, valid):
    if set(train.session_key) & set(valid.session_key):
        raise ValueError("Race overlap")
    scores = {"Repeat current lap": mean_absolute_error(valid.lap_duration_end, valid.lap_duration)}
    for name in CANDIDATES:
        model = train_model(train, name)
        scores[name] = mean_absolute_error(valid.lap_duration_end, forecast(model, valid))
    return pd.Series(scores, name="MAE_s").sort_values()


def evaluate_green(model, rows):
    out = rows.copy()
    out["forecast"] = forecast(model, rows)
    out["baseline_error"] = out.change.abs()
    out["model_error"] = (out.forecast - out.lap_duration_end).abs()
    groups = {"ALL": out, **{t: out[out.compound == t] for t in TYRES}}
    summary = pd.DataFrame([dict(compound=t, windows=len(g),
                                baseline_s=g.baseline_error.mean(), model_s=g.model_error.mean())
                            for t, g in groups.items()]).set_index("compound")
    return out, summary


def filter_comparison(valid, name):
    """Change only the training filter. Keep the same China evaluation rows."""
    raw = pd.concat([session_data(s)[2] for s in TRAIN], ignore_index=True)
    same_set = raw[~raw.stop & raw.compound.eq(raw.compound_end)
                   & raw.age_end.eq(raw.age + HORIZON)]
    rows = []
    for label, data in [("All conditions", same_set), ("Clear only", green_only(same_set))]:
        pred = forecast(train_model(data, name), valid)
        rows.append(dict(training=label, windows=len(data),
                         china_mae_s=mean_absolute_error(valid.lap_duration_end, pred)))
    return pd.DataFrame(rows).set_index("training")


def plot_curves(development, model):
    import matplotlib.pyplot as plt
    fig, axes = plt.subplots(1, 3, figsize=(11, 4), layout="constrained")
    for ax, tyre, color in zip(axes, TYRES, ["#206588", "#ab6200", "#c64237"]):
        subset = development[development.compound == tyre]
        stats = subset.groupby("age").change.agg(["median", "size"])
        ages = pd.Series(range(int(stats.index.min()), int(stats.index.max()) + 1))
        grid = pd.DataFrame(dict(age=ages, compound=tyre, lap_duration=0.0))
        ax.axhline(0, color="#8a969f", linestyle="--", linewidth=1)
        ax.scatter(stats.index, stats["median"], s=stats["size"]*1.6, color=color, alpha=.4)
        ax.plot(ages, forecast(model, grid), color=color, linewidth=2.5)
        ax.set(title=f"{tyre}   /   {len(subset)} windows", xlabel="Starting age (laps)")
    axes[0].set_ylabel("Predicted five-lap change (seconds)")
    fig.suptitle("Pace change by tyre age   /   Dots show observed medians, sized by sample count", fontsize=12)
    fig.savefig(REPORTS / "charts" / "green_curves.png", dpi=140)
    return fig



def main():
    train = load_green(TRAIN)
    valid = load_green([VALIDATION])
    scores = validate(train, valid)
    winner = scores.drop("Repeat current lap").idxmin()
    print(scores, flush=True)
    print("Selected regression:", winner, flush=True)
    development = pd.concat([train, valid], ignore_index=True)
    model = train_model(development, winner)
    comparison = filter_comparison(valid, winner)
    print(comparison)
    comparison.to_csv(DATA / "green_filter_check.csv")
    plot_curves(development, model)
    test = load_green([IMOLA])
    results, summary = evaluate_green(model, test)
    print(summary)
    scores.to_csv(DATA / "green_validation.csv")
    results.to_csv(DATA / "imola_green_predictions.csv", index=False)
    summary.to_csv(DATA / "imola_green_summary.csv")
    pd.Series(model.coef_, index=model.feature_names_in_, name=winner).to_csv(DATA / "green_weights.csv")
    return development, model, scores, summary


if __name__ == "__main__":
    main()


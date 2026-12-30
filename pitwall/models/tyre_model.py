"""Lesson 6. Learn compound-specific pace changes from Bahrain 2024."""
from dataclasses import asdict

import pandas as pd
from sklearn.linear_model import Ridge

from pitwall.data.collect import fetch
from pitwall.paths import DATA, REPORTS
from pitwall.data.collect import prepare
from pitwall.strategy.simulator import Pace, bahrain_state, compare


def split_laps(rows, cutoff=32):
    # Keep only the fields we need. Never use the future end of a stint.
    cols = ["driver_number", "lap_number", "compound", "age", "lap_duration"]
    data = rows[cols].copy()
    train = data[data.lap_number <= cutoff]
    test = data[data.lap_number > cutoff]
    if set(train.compound) != {"HARD", "SOFT"} or test.empty:
        raise ValueError("Need both compounds in training and later laps to score")
    return train, test


def design(rows):
    """Keep seconds and laps in natural units for readable coefficients."""
    if not rows.compound.isin(["SOFT", "HARD"]).all():
        raise ValueError("Only soft and hard compounds are supported")
    soft = rows.compound.eq("SOFT").astype(float)
    x = pd.get_dummies(rows.driver_number, prefix="driver", dtype=float)
    x["race_lap"] = rows.lap_number
    x["hard_age"] = rows.age * (1 - soft)
    x["soft_age"] = rows.age * soft
    x["is_soft"] = soft
    return x


def fit_pace(train):
    x = design(train)
    model = Ridge(alpha=1.0).fit(x, train.lap_duration)
    weights = pd.Series(model.coef_, index=x.columns)
    pace = Pace(hard_wear=weights.hard_age, soft_wear=weights.soft_age,
                fresh_soft_advantage=-weights.is_soft, race_trend=weights.race_lap)
    return model, pace


def fixed_effect(x, pace):
    """Tyre contribution under Lesson 5's fixed assumptions."""
    return (x.hard_age * pace.hard_wear + x.soft_age * pace.soft_wear
            - x.is_soft * pace.fresh_soft_advantage)


def evaluate(train, test, model):
    # Both methods learn driver offsets and race trend on identical training rows.
    x = design(train)
    future = design(test).reindex(columns=x.columns, fill_value=0)
    controls = [c for c in x if c.startswith("driver_") or c == "race_lap"]
    fixed = Pace()
    baseline = Ridge(alpha=1.0).fit(x[controls], train.lap_duration - fixed_effect(x, fixed))
    result = test.copy()
    result["fixed"] = baseline.predict(future[controls]) + fixed_effect(future, fixed)
    result["learned"] = model.predict(future)
    errors = result[["fixed", "learned"]].sub(result.lap_duration, axis=0).abs()
    scores = errors.groupby(test.compound).mean()
    scores.loc["ALL"] = errors.mean()
    return result, scores


def plot_effects(train, pace):
    import matplotlib.pyplot as plt

    fig, axes = plt.subplots(1, 2, figsize=(10, 4), sharey=True, layout="constrained")
    for ax, tyre, color in zip(axes, ["HARD", "SOFT"], ["#126883", "#bd412b"]):
        age = train.loc[train.compound == tyre, "age"]
        ax.axvspan(age.min(), age.max(), color=color, alpha=.09, label="Training age range")
        ages = pd.Series(range(26))
        for p, style, label in [(Pace(), "--", "Lesson 5"), (pace, "-", "Learned")]:
            effect = ages*p.hard_wear if tyre == "HARD" else ages*p.soft_wear-p.fresh_soft_advantage
            ax.plot(ages, effect, style, color=color, lw=2, label=label)
        ax.set(title=tyre, xlabel="Completed laps on this set", xlim=(0, 25))
        ax.grid(axis="y", alpha=.2)
    axes[0].set_ylabel("Seconds relative to fresh hard at equal race lap")
    axes[1].legend(loc="upper left", frameon=False)
    fig.savefig(REPORTS / "charts" / "tyre_model.png", dpi=145)
    return fig


def main():
    train, test = split_laps(prepare(fetch("laps"), fetch("stints")))
    model, pace = fit_pace(train)
    predictions, scores = evaluate(train, test, model)
    state = bahrain_state()
    ranking = compare(state, pace)
    print(len(train), len(test), asdict(pace))
    print(scores.round(4))
    print(ranking.loc[["Box 37", "Box 38", "Box 39", "Stay out"]].round(3))
    predictions.to_csv(DATA / "tyre_predictions.csv", index=False)
    ranking.to_csv(DATA / "learned_strategy.csv")
    pd.DataFrame([asdict(pace)]).to_csv(DATA / "learned_pace.csv", index=False)
    plot_effects(train, pace)


if __name__ == "__main__":
    main()

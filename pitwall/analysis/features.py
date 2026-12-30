"""Bahrain 2024 | One lap ahead, given an uninterrupted stint."""
import pandas as pd
from sklearn.linear_model import Ridge
from sklearn.metrics import mean_absolute_error
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from pitwall.data.collect import fetch, prepare
from pitwall.paths import DATA

KEYS = ["driver_number", "stint_number"]
BASE = ["previous", "lap_number", "age", "compound"]
HISTORY = ["mean_3", "trend_3", "spread_3"]


def make_features(rows):
    """Input comes from collect.prepare, where previous is already shifted one lap."""
    df = rows.sort_values(KEYS + ["lap_number"]).copy()
    if df.duplicated(["driver_number", "lap_number"]).any():
        raise ValueError("Expected one row per driver and lap")

    # Start a fresh window whenever the car, tyre set or sequence changes.
    gap = df.groupby(KEYS).lap_number.diff().ne(1)
    history = df.groupby(gap.cumsum())["previous"]
    df["mean_3"] = history.transform(lambda s: s.rolling(3).mean())
    df["trend_3"] = (df.previous - history.shift(2)) / 2
    df["spread_3"] = history.transform(lambda s: s.rolling(3).std(ddof=0))
    # Exclude warm-up rows from ALL methods so the comparison stays fair.
    return df.dropna(subset=HISTORY)[KEYS + BASE + HISTORY + ["lap_duration"]].reset_index(drop=True)


def compare(df, cutoff=40):
    """Each test lap can use previous observed times, never future times."""
    train = df[df.lap_number <= cutoff]
    test = df[df.lap_number > cutoff]
    if train.empty or test.empty:
        raise ValueError("Need laps on both sides of the cutoff")
    predictions = test[["driver_number", "lap_number", "lap_duration"]].copy()
    predictions["Last lap"] = test.previous
    predictions["Three-lap mean"] = test.mean_3
    for name, inputs in [
        ("Original Ridge", BASE),
        ("Ridge + mean", BASE + ["mean_3"]),
        ("Ridge + all three", BASE + HISTORY),
    ]:
        x = pd.get_dummies(train[inputs], dtype=float)
        future = pd.get_dummies(test[inputs], dtype=float).reindex(columns=x.columns, fill_value=0)
        model = make_pipeline(StandardScaler(), Ridge(alpha=1.0))
        model.fit(x, train.lap_duration)
        predictions[name] = model.predict(future)
    errors = {name: mean_absolute_error(test.lap_duration, predictions[name])
              for name in predictions.columns[3:]}
    return predictions, pd.Series(errors, name="MAE (seconds)")


if __name__ == "__main__":
    rows = prepare(fetch("laps"), fetch("stints"))
    data = make_features(rows)
    predictions, scores = compare(data)
    print(f"{len(rows)} eligible, {len(data)} with history, {len(predictions)} evaluated")
    print(data.head(2).to_string(index=False))
    print(scores)
    print((predictions.iloc[:, 3:].sub(predictions.lap_duration, axis=0).abs()
           .groupby(predictions.driver_number).mean().idxmin(axis=1).value_counts()))
    data.to_csv(DATA / "features.csv", index=False)
    predictions.to_csv(DATA / "feature_predictions.csv", index=False)

"""Lesson 1. Can tyre data improve a one-lap-ahead prediction?"""
import pandas as pd
from sklearn.linear_model import Ridge
from sklearn.metrics import mean_absolute_error
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from pitwall.data.collect import fetch, prepare
from pitwall.paths import DATA


def evaluate(df, cutoff=40):
    train = df[df.lap_number <= cutoff]
    test = df[df.lap_number > cutoff].copy()
    results = {"Last lap": test.previous}
    for label, columns in [
        ("Pace", ["previous", "lap_number"]),
        ("Pace + tyres", ["previous", "lap_number", "age", "compound"]),
    ]:
        x = pd.get_dummies(train[columns], dtype=float)
        future = pd.get_dummies(test[columns], dtype=float).reindex(columns=x.columns, fill_value=0)
        model = make_pipeline(StandardScaler(), Ridge(alpha=1.0))
        model.fit(x, train.lap_duration)
        results[label] = model.predict(future)

    print(f"Training rows {len(train)} | Evaluation rows {len(test)}")
    for name, predictions in results.items():
        test[name] = predictions
        error = mean_absolute_error(test.lap_duration, predictions)
        print(f"{name:16} MAE {error:.3f} seconds")
    return test[["driver_number", "lap_number", "compound", "age", "lap_duration", *results]]


if __name__ == "__main__":
    rows = prepare(fetch("laps"), fetch("stints"))
    evaluate(rows).to_csv(DATA / "predictions.csv", index=False)

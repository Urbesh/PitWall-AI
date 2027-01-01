"""Phase 8. Compare five-lap pace forecasts, then refit independent research models."""

import json
from hashlib import sha256

import numpy as np
import pandas as pd
import xgboost as xgb

from pitwall.data.lap_sensors import LOCAL
from pitwall.data.phase7 import atomic_save, encode
from pitwall.data.pilot_fetch import ROOT, calendar
from pitwall.models.sensor_features import HORIZON, SENSOR, TIMING, TYRES, dataset

REPORT = ROOT / "reports" / "pace8"
ART = ROOT / "models" / "phase8"
GRID = ((3, 100), (5, 160))
FEATURES = {"timing": TIMING, "telemetry": TIMING + SENSOR}
KEYS = tuple(calendar())
DEV = KEYS[:46]
TEST = KEYS[46:]


def split(frame, train_keys, test_keys):
    if not train_keys or not test_keys or set(train_keys) & set(test_keys):
        raise ValueError("Empty or overlapping split")
    if (
        not np.isfinite(frame[["target_at", "decision"]]).all().all()
        or (frame.target_at <= frame.decision).any()
        or len(set(train_keys)) != len(train_keys)
        or len(set(test_keys)) != len(test_keys)
    ):
        raise ValueError("Invalid split clocks or duplicated sessions")
    train = frame[frame.session.isin(train_keys)]
    test = frame[frame.session.isin(test_keys)]
    if (
        set(train.session) != set(train_keys)
        or set(test.session) != set(test_keys)
        or train.target_at.max() >= test.decision.min()
    ):
        raise ValueError("Missing races or time leakage")
    return train, test


def folds(frame):
    for end in range(22, 46, 6):
        yield split(frame, DEV[:end], DEV[end : end + 6])


def matrix(frame, kind):
    cols = list(FEATURES[kind])
    if (
        frame.empty
        or not frame.columns.is_unique
        or not set(cols) <= set(frame.columns)
    ):
        raise ValueError("Bad feature schema")
    x = frame.loc[:, cols].astype(float)
    if (
        not np.isfinite(x.to_numpy()[~x.isna().to_numpy()]).all()
        or (x.abs() > 1e6).any().any()
        or x[
            [
                "lap",
                "pace",
                "age",
                "last_change",
                "spread",
                "recent_delta",
                "field_delta",
            ]
        ]
        .isna()
        .any()
        .any()
        or not x.pace.between(40, 240).all()
        or not x.age.between(0, 500).all()
        or not x.lap.between(2, 200).all()
        or not (x.lap % 1 == 0).all()
        or not x[list(TYRES)].isin([0, 1]).all().all()
        or not (x[list(TYRES)].sum(axis=1) == 1).all()
    ):
        raise ValueError("Unsafe timing inputs")
    if kind == "telemetry":
        for column, limit in [
            ("mean_speed", 450),
            ("speed_sd", 450),
            ("braking", 1),
            ("coasting", 1),
            ("full_throttle", 1),
            ("shifts_min", 60000),
        ]:
            if (
                not x[column].dropna().between(0, limit).all()
                or (x["delta_" + column].abs() > limit).any()
            ):
                raise ValueError("Unsafe telemetry")
    return x


def fit(train, kind, config):
    x = matrix(train, kind)
    y = train.change
    if not np.isfinite(y).all() or (train.target_at <= train.decision).any():
        raise ValueError("Bad labels")
    depth, trees = config
    return xgb.XGBRegressor(
        objective="reg:absoluteerror",
        tree_method="hist",
        learning_rate=0.05,
        random_state=42,
        n_jobs=2,
        min_child_weight=20,
        max_depth=depth,
        n_estimators=trees,
    ).fit(x, y)


def infer(models, frame):
    timing = models["timing"].predict(matrix(frame, "timing")).astype(float)
    enhanced = timing.copy()
    usable = frame.reindex(columns=SENSOR).notna().all(axis=1)
    if usable.any():
        enhanced[usable] = models["telemetry"].predict(
            matrix(frame.loc[usable], "telemetry")
        )
    if not np.isfinite([timing, enhanced]).all():
        raise ValueError("Invalid forecast")
    return timing, enhanced, usable


def tune(dev):
    if set(dev.session) != set(DEV):
        raise ValueError("Tuning requires only 2023 and 2024")
    trials = []
    for i, (train, val) in enumerate(folds(dev), 1):
        for depth, trees in GRID:
            models = {k: fit(train, k, (depth, trees)) for k in FEATURES}
            timing, enhanced, _ = infer(models, val)
            for kind, pred in (("timing", timing), ("telemetry", enhanced)):
                error = (val.change - pred).abs()
                trials.append(
                    {
                        "fold": i,
                        "model": kind,
                        "depth": depth,
                        "trees": trees,
                        "train_n": len(train),
                        "valid_n": len(val),
                        "first_valid": int(val.session.iloc[0]),
                        "last_valid": int(val.session.iloc[-1]),
                        "macro_mae": error.groupby(val.session).mean().mean(),
                    }
                )
        print("Validated fold", i, flush=True)
    table = pd.DataFrame(trials)
    # Use one shared configuration chosen on timing alone to isolate the change of features.
    best = (
        table[table.model == "timing"]
        .groupby(["depth", "trees"])
        .macro_mae.mean()
        .idxmin()
    )
    return tuple(map(int, best)), table


def metrics(rows, segment):
    record = {
        "segment": segment,
        "n": len(rows),
        "races": rows.session.nunique(),
        "fallback": int((~rows.usable).sum()),
    }
    for key in ("repeat", "timing", "telemetry"):
        err = rows[key]
        record.update(
            {
                key + "_mae": err.mean(),
                key + "_macro": err.groupby(rows.session).mean().mean(),
                key + "_p95": err.quantile(0.95),
                key + "_max": err.max(),
            }
        )
    return record


def paired(rows):
    delta = (rows.timing - rows.telemetry).groupby(rows.session).mean()
    rng = np.random.default_rng(42)
    draws = rng.choice(delta.to_numpy(), size=(10000, len(delta)), replace=True).mean(
        axis=1
    )
    return {
        "wins": int((delta > 0).sum()),
        "gain_s": float(delta.mean()),
        "low_s": float(np.quantile(draws, 0.025)),
        "high_s": float(np.quantile(draws, 0.975)),
    }


def artifact(models, config, frame):
    ART.mkdir(parents=True, exist_ok=True)
    meta = {
        "horizon": HORIZON,
        "target": "lap_time_change_seconds",
        "xgboost": xgb.__version__,
        "config": config,
        "sessions": KEYS,
        "examples": len(frame),
        "features": FEATURES,
        "hashes": {},
    }
    for name, model in models.items():
        payload = model.get_booster().save_raw(raw_format="json")
        meta["hashes"][name] = sha256(payload).hexdigest()
        atomic_save(ART / f"{name}.json", payload)
    atomic_save(ART / "manifest.json", encode(meta))
    restored = load_models()
    for kind in FEATURES:
        x = matrix(frame, kind)
        np.testing.assert_array_equal(
            models[kind].predict(x), restored[kind].predict(x)
        )


def load_models(folder=ART):
    meta = json.loads((folder / "manifest.json").read_bytes())
    if (
        meta["target"] != "lap_time_change_seconds"
        or meta["horizon"] != HORIZON
        or meta["sessions"] != list(KEYS)
        or meta["features"] != {k: list(v) for k, v in FEATURES.items()}
    ):
        raise ValueError("Incompatible model manifest")
    models = {}
    for name, columns in FEATURES.items():
        raw = (folder / f"{name}.json").read_bytes()
        if sha256(raw).hexdigest() != meta["hashes"][name]:
            raise ValueError("Model checksum mismatch")
        model = xgb.XGBRegressor(n_jobs=2)
        model.load_model(bytearray(raw))
        if list(model.feature_names_in_) != list(columns):
            raise ValueError("Schema mismatch")
        models[name] = model
    return models


def forecast(frame, models=None):
    """Predict from completed-lap features. Excludes labels and all future fields."""
    if models is None:
        models = load_models()
    _, delta, used = infer(models, frame)
    seconds = frame.pace.to_numpy(dtype=float) + delta
    if not np.isfinite(seconds).all() or (seconds <= 0).any():
        raise ValueError("Invalid forecast duration")
    return pd.DataFrame(
        {
            "target_lap": frame.lap + HORIZON,
            "change_s": delta,
            "pace_s": seconds,
            "source": np.where(used, "telemetry", "timing"),
        },
        index=frame.index,
    )


def main():
    data = dataset()
    dev, test = split(data, DEV, TEST)
    config, trials = tune(dev)
    models = {k: fit(dev, k, config) for k in FEATURES}
    timing, enhanced, usable = infer(models, test)
    scored = test[["session", "driver", "lap", "dry_green", "change"]].copy()
    scored["usable"] = usable
    scored["repeat"] = test.change.abs()
    scored["timing"] = (test.change - timing).abs()
    scored["telemetry"] = (test.change - enhanced).abs()
    segments = [
        metrics(rows, name)
        for name, rows in (
            ("all", scored),
            ("dry_green", scored[scored.dry_green]),
            ("other", scored[~scored.dry_green]),
            ("complete", scored[usable]),
        )
    ]
    paired_stats = paired(scored)
    a = segments[0]
    paired_stats["passes_screen"] = bool(
        paired_stats["low_s"] > 0
        and a["telemetry_mae"] < 0.99 * a["timing_mae"]
        and a["telemetry_p95"] <= a["timing_p95"]
    )
    print(config, a, paired_stats, flush=True)
    coverage = []
    for key, g in data.groupby("session", sort=False):
        coverage.append(
            {
                "session": key,
                "year": calendar()[key][0],
                "round": calendar()[key][1],
                "examples": len(g),
                "drivers": g.driver.nunique(),
                "complete": g[list(SENSOR)].notna().all(axis=1).sum(),
                "dry_green": g.dry_green.sum(),
            }
        )
    final = {k: fit(data, k, config) for k in FEATURES}
    artifact(final, config, data)
    REPORT.mkdir(exist_ok=True, parents=True)
    for name, table in {
        "coverage": pd.DataFrame(coverage),
        "validation": trials,
        "metrics": pd.DataFrame(segments),
        "races": pd.DataFrame(
            [metrics(g, k) for k, g in scored.groupby("session", sort=False)]
        ),
    }.items():
        atomic_save(
            REPORT / f"{name}.csv",
            table.to_csv(
                index=False, float_format="%.9f", lineterminator="\n"
            ).encode(),
        )
    atomic_save(REPORT / "paired.json", encode(paired_stats))
    atomic_save(LOCAL / "holdout.csv", scored.to_csv(index=False).encode())
    print("Refit and verified", len(data), len(KEYS))


if __name__ == "__main__":
    main()

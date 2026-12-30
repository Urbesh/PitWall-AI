"""Lesson 1. Combine lap timing and tyre records for Bahrain 2024."""
import json
from pitwall.paths import RAW, DATA
from pitwall.data.fetch_telemetry import atomic_save

import pandas as pd
import requests

SESSION = 9472


def fetch(endpoint):
    RAW.mkdir(parents=True, exist_ok=True)
    path = RAW / f"{endpoint}.json"
    if not path.exists():
        response = requests.get(f"https://api.openf1.org/v1/{endpoint}",
                                params={"session_key": SESSION}, timeout=40)
        response.raise_for_status()
        rows = response.json()
        if not isinstance(rows, list) or not rows or any(r.get("session_key") != SESSION for r in rows):
            raise ValueError(f"No {endpoint} returned by OpenF1")
        atomic_save(path,json.dumps(rows).encode())
    frame = pd.read_json(path)
    if not frame.session_key.eq(SESSION).all():
        raise ValueError("Unexpected session in cache")
    return frame


def prepare(laps, stints):
    # A stint is a continuous run on one set of tyres.
    keys = ["driver_number", "lap_number"]
    tyres = stints.copy()
    tyres["lap_number"] = [range(a, b + 1) for a, b in zip(tyres.lap_start, tyres.lap_end)]
    tyres = tyres.explode("lap_number").astype({"lap_number": int})
    laps = laps[keys + ["lap_duration", "is_pit_out_lap"]]
    df = laps.merge(tyres, on=keys, how="left", validate="one_to_one").sort_values(keys)
    # Count completed laps on this set before the predicted lap begins.
    df["age"] = df.tyre_age_at_start + df.lap_number - df.lap_start
    # Score only interior laps. Never feed the future stint ending to the model.
    clean = df[(df.lap_number > df.lap_start) & (df.lap_number < df.lap_end)
               & ~df.is_pit_out_lap & (df.lap_duration > 0)].copy()
    group = clean.groupby(["driver_number", "stint_number"])
    clean["previous"] = group.lap_duration.shift(1)
    # Require the immediately preceding lap within the same stint.
    return clean[group.lap_number.diff() == 1].dropna(subset=["age", "compound", "previous"])


if __name__ == "__main__":
    laps, stints = fetch("laps"), fetch("stints")
    examples = prepare(laps, stints)
    examples.to_csv(DATA / "examples.csv", index=False)
    print(f"{len(laps)} laps, {len(stints)} stints, {len(examples)} usable examples")
    print(stints.loc[stints.driver_number == 1, ["lap_start","lap_end","compound","tyre_age_at_start"]])

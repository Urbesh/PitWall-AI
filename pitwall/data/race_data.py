"""Cache one OpenF1 timing snapshot per race. No downloads on repeat runs."""
import json
import time

import pandas as pd
import requests

from pitwall.data.collect import fetch, prepare
from pitwall.paths import RAW
from pitwall.data.fetch_telemetry import atomic_save

RACES = {9472: "Bahrain", 9480: "Saudi Arabia", 9488: "Australia",
         9496: "Japan", 9673: "China", 9507: "Miami"}


RACE_NAMES = {**RACES, 9515: "Imola", 9539: "Barcelona", 9550: "Austria"}


def timing(session, endpoint):
    if session == 9472:
        return fetch(endpoint)
    path = RAW / "races" / str(session) / f"{endpoint}.json"
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        for delay in (1, 3, 10):
            time.sleep(delay)
            r = requests.get(f"https://api.openf1.org/v1/{endpoint}",
                             params={"session_key": session}, timeout=40)
            if r.status_code != 429 and r.status_code < 500:
                break
        r.raise_for_status()
        rows = r.json()
        if not rows or any(row["session_key"] != session for row in rows):
            raise ValueError("Invalid timing response")
        atomic_save(path,json.dumps(rows).encode())
    frame = pd.read_json(path)
    if frame.empty or not frame.session_key.eq(session).all():
        raise ValueError(f"Wrong session in {path}")
    return frame


def race(session):
    laps, stints = timing(session, "laps"), timing(session, "stints")
    return prepare(laps, stints).assign(race=RACE_NAMES[session])


if __name__ == "__main__":
    for session, name in RACES.items():
        print(name, race(session).compound.value_counts().to_dict(), flush=True)




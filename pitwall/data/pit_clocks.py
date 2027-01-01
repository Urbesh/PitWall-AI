"""Cache historical pit entry clocks and race number mappings from Jolpica."""

import json
import time
from datetime import datetime

import requests

from pitwall.data.pilot_fetch import CACHE, atomic_save, calendar
from pitwall.data.pilot_timing import event

DIR = CACHE / "clocks"


def check(k, race, field):
    year, round_no = calendar()[k]
    info = event(k)
    offset = info["gmt_offset"]
    zone = datetime.fromisoformat(
        "2000-01-01T00:00:00"
        + (offset if offset.startswith(("-", "+")) else "+" + offset)
    ).tzinfo
    local = (
        datetime.fromisoformat(info["date_start"]).astimezone(zone).date().isoformat()
    )
    date_ok = race["date"] == info["date_start"][:10] or (
        race["date"] == local and race.get("raceName") == info["meeting_name"]
    )
    if (
        (int(race["season"]), int(race["round"])) != (year, round_no)
        or not date_ok
        or not race[field]
    ):
        raise ValueError(f"Unexpected race or empty {field} for {k}")
    return race[field]


def download(http, k, field):
    year, round_no = calendar()[k]
    endpoint = "results" if field == "Results" else "pitstops"
    rows = []
    total = None
    while total is None or len(rows) < total:
        for retry in range(4):
            time.sleep(2.2)
            try:
                response = http.get(
                    f"https://api.jolpi.ca/ergast/f1/{year}/{round_no}/{endpoint}.json?limit=100&offset={len(rows)}",
                    timeout=(8, 30),
                )
                response.raise_for_status()
                page = response.json()["MRData"]
                break
            except (requests.RequestException, ValueError) as exc:
                if retry == 3:
                    raise
                time.sleep(
                    65
                    if getattr(getattr(exc, "response", None), "status_code", 0) == 429
                    else 3**retry
                )
        if int(page["offset"]) != len(rows) or total not in (None, int(page["total"])):
            raise ValueError("Page sequence changed")
        total = int(page["total"])
        (race,) = page["RaceTable"]["Races"]
        rows.extend(check(k, race, field))
        if len(rows) > total:
            raise ValueError("Excess rows")
    race[field] = rows
    return race


def load(k, http=None):
    result = []
    for field in ("PitStops", "Results"):
        path = DIR / f"{k}-{field}.json"
        try:
            race = json.loads(path.read_bytes())
            rows = check(k, race, field)
        except (FileNotFoundError, ValueError, KeyError, TypeError):
            if http is None:
                raise
            race = download(http, k, field)
            rows = check(k, race, field)
            path.parent.mkdir(parents=True, exist_ok=True)
            atomic_save(path, json.dumps(race, allow_nan=False).encode())
        result.append(rows)
    return result


if __name__ == "__main__":
    failed = []
    with requests.Session() as http:
        for k in dict.fromkeys([9971, 9955, 9928, 9920, *calendar()]):
            try:
                print(k, *map(len, load(k, http)), flush=True)
            except (
                requests.RequestException,
                OSError,
                KeyError,
                ValueError,
                TypeError,
            ) as exc:
                failed.append(k)
                print(k, str(exc)[:140], flush=True)
    if failed:
        raise RuntimeError(f"Retry missing clocks for {failed}")

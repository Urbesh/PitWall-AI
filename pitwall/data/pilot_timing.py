"""Collect comparison timing tables with FastF1's Jolpica client."""
import json
import time


from pitwall.data.pilot_fetch import CACHE, PILOTS, ROOT, atomic_save, calendar


def event(key):
    return next(r for r in json.loads((ROOT / "data/weekends/index.json").read_bytes())
                if r["session_key"] == key and r["session_name"] == "Race")


def verify_event(key, year, number, name, date):
    info = event(key)
    if ((year, number) != calendar()[key] or name != info["meeting_name"]
            or str(date)[:10] != info["date_start"][:10]):
        raise ValueError(f"Schedule mismatch for {key}: {year}, {number}, {name}, {date}")


def collect_pages(method, key):
    year, number = calendar()[key]
    rows = []
    total = None
    while total is None or len(rows) < total:
        for attempt in range(4):
            time.sleep(2.5)
            try:
                page = method(year, number, limit=100, offset=len(rows))
                break
            except Exception as error:
                if attempt == 3 or "Too Many Requests" not in str(error):
                    raise
                print("Rate limited, pausing", key, len(rows), flush=True)
                time.sleep(65*(attempt+1))
        if len(page.description) != 1 or len(page.content) != 1:
            raise ValueError("Expected one race in FastF1 response")
        desc = page.description.iloc[0]
        verify_event(key, desc.season, desc["round"], desc.raceName, desc.raceDate)
        if total is not None and total != page.total_results:
            raise ValueError("Result count changed during download")
        total = page.total_results
        batch = page.content[0].to_dict("records")
        if not batch or len(rows)+len(batch) > total:
            raise ValueError("Unexpected FastF1 page length")
        rows.extend(batch)
    return rows


def unique(rows, keys):
    if len({tuple(r[f] for f in keys) for r in rows}) != len(rows):
        raise ValueError(f"Duplicate keys: {keys}")
    return rows


def collect(key, api, version):
    results = collect_pages(api.get_race_results, key)
    drivers = {r["driverId"]: int(r["number"]) for r in results}
    if len(set(drivers.values())) != len(results):
        raise ValueError("Ambiguous race numbers")
    laps = unique([dict(driver=drivers[r["driverId"]], lap=int(r["number"]),
                        ms=round(r["time"].total_seconds()*1000))
                   for r in collect_pages(api.get_lap_times, key)], ("driver", "lap"))
    stops = unique([dict(driver=drivers[r["driverId"]], lap=int(r["lap"]), stop=int(r["stop"]),
                         lane_ms=round(r["duration"].total_seconds()*1000))
                    for r in collect_pages(api.get_pit_stops, key)], ("driver", "stop"))
    record = dict(session=key, fastf1=version, source="FastF1/Jolpica", laps=laps, stops=stops,
                  results=[dict(driver=drivers[r["driverId"]], position=int(r["position"]),
                                status=r["status"]) for r in results])
    atomic_save(CACHE / f"timing-{key}.json", json.dumps(record, allow_nan=False).encode())
    print(key, len(laps), len(stops), flush=True)


def configure():
    import fastf1
    folder = CACHE / "fastf1"
    folder.mkdir(exist_ok=True, parents=True)
    fastf1.Cache.configure(cache_dir=str(folder))
    return fastf1


if __name__ == "__main__":
    fastf1 = configure()
    from fastf1.ergast import Ergast
    for key in PILOTS:
        collect(key, Ergast(), fastf1.__version__)

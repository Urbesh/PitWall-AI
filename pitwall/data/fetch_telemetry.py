"""Download race-only OpenF1 streams in cached, non-overlapping windows."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from pathlib import Path
import json
import os
from tempfile import NamedTemporaryFile
import time
import requests

from pitwall.paths import ROOT, RAW
CACHE = ROOT / '.telemetry-cache'
SESSIONS = (9550, 9566, 9590, 9598, 9606)


def bounds(session):
    laps = json.loads((RAW / 'races' / str(session) / 'laps.json').read_bytes())
    times = [(datetime.fromisoformat(r['date_start']),r['lap_duration']) for r in laps
             if r['date_start'] and r['lap_duration']]
    return min(t for t,d in times), max(t+timedelta(seconds=d) for t,d in times)


def windows(session):
    start, end = bounds(session)
    start -= timedelta(seconds=2)
    i = 0
    while start < end:
        stop = min(start + timedelta(minutes=10), end + timedelta(seconds=2))
        for channel in ('location','car_data'):
            path = CACHE / f'{session}-{i:02}-{channel}.json'
            url = (f'https://api.openf1.org/v1/{channel}?session_key={session}'
                   f'&date>={start.isoformat()[:19]}&date<{stop.isoformat()[:19]}')
            yield path, url
        start = stop
        i += 1


def atomic_save(path, content):
    # Keep the last good cache if the transfer or compression is interrupted.
    with NamedTemporaryFile(dir=path.parent, delete=False, suffix=".part") as file:
        file.write(content)
    os.replace(file.name, path)


def valid_window(rows, path):
    fields = ('x','y') if path.name.endswith('location.json') else (
        'speed','throttle','brake','n_gear','rpm')
    session = int(path.name.split('-')[0])
    return isinstance(rows, list) and bool(rows) and all(
        isinstance(row, dict) and row.get("session_key")==session
        and row.get("date") and row.get("driver_number") and all(k in row for k in fields)
        for row in rows)


def fetch(job):
    path,url = job
    if path.exists():
        try:
            if valid_window(json.loads(path.read_bytes()), path):
                return
        except (ValueError, UnicodeDecodeError):
            pass
    for wait in (3,10,30):
        try:
            r=requests.get(url,timeout=50)
            r.raise_for_status()
            rows=r.json()
            if not valid_window(rows, path):
                raise ValueError('Unexpected data')
            atomic_save(path, r.content)
            print(path.name,len(rows),flush=True)
            time.sleep(2)
            return
        except (requests.RequestException,ValueError) as exc:
            print(path.name,exc,flush=True)
            time.sleep(wait)
    raise RuntimeError(f'Incomplete cache. Retry {path.name}')


if __name__=='__main__':
    CACHE.mkdir(exist_ok=True)
    with ThreadPoolExecutor(max_workers=2) as pool:
        list(pool.map(fetch,(job for s in SESSIONS for job in windows(s))))

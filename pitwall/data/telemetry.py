"""Lesson 22. Convert OpenF1 UTC streams into compact offline replay files."""
from bisect import bisect_left
from collections import defaultdict
from datetime import datetime
import gzip
import json
import sys
import numpy as np

from pitwall.data.fetch_telemetry import SESSIONS, windows, atomic_save

from pitwall.paths import RAW, TELEMETRY


def read_streams(session, origin):
    # Each timestamp is a key, so retries and repeated samples cannot create duplicates.
    xy, sensors = defaultdict(dict), defaultdict(dict)
    for path, _ in windows(session):
        location = path.name.endswith('location.json')
        for row in json.loads(path.read_bytes()):
            if row['session_key'] != session:
                raise ValueError(f'Unexpected session in {path}')
            ms = round((datetime.fromisoformat(row['date']) - origin).total_seconds()*1000)
            number = row['driver_number']
            if location:
                x, y = row['x'], row['y']
                if None not in (x, y) and (x or y):
                    xy[number][ms] = (x, y)
            else:
                fields = [row[k] for k in ('speed','throttle','brake','n_gear','rpm')]
                if None not in fields:
                    # OpenF1 sometimes reports a throttle sentinel above 100.
                    if not 0 <= fields[1] <= 100:
                        fields[1] = None
                    fields[2] = int(fields[2] > 0)
                    sensors[number][ms] = fields
    return xy, sensors


def reference_lap(laps, xy, origin, pits):
    # Fastest non-pit lap with dense samples, small steps and a near-closed loop.
    candidates = [r for r in laps if r['date_start'] and r['lap_duration']
                  and r['lap_number'] > 1 and not r['is_pit_out_lap']
                  and (r['driver_number'], r['lap_number']) not in pits]
    for r in sorted(candidates, key=lambda r:r['lap_duration']):
        n = r['driver_number']
        start = round((datetime.fromisoformat(r['date_start'])-origin).total_seconds()*1000)
        end = start + round(r['lap_duration']*1000)
        times = sorted(xy[n])
        sub = times[bisect_left(times,start):bisect_left(times,end)]
        if len(sub)<100 or max(np.diff([start,*sub,end]))>1200:
            continue
        points = np.array([xy[n][t] for t in sub])
        steps = np.linalg.norm(np.diff(points,axis=0,append=points[:1]),axis=1)
        if steps.sum() and steps.max()/steps.sum() < .025:
            return n,r['lap_number'],points,sub
    raise ValueError('No complete reference lap')


def project(points):
    # Rotate the trace to fit a wide map. Keep the same scale on both axes.
    points = np.asarray(points,dtype=float)
    if (points.ndim != 2 or points.shape[1] != 2 or len(points)<3
            or not np.isfinite(points).all() or np.linalg.matrix_rank(points-points[0])<2):
        raise ValueError("Expected a non-degenerate two-dimensional lap")
    best = 0
    for angle in np.linspace(0,np.pi,181):
        c,s = np.cos(angle),np.sin(angle)
        matrix = np.array([[c,s],[s,-c]])
        rotated = points @ matrix
        scale = min(np.array([530,285])/np.ptp(rotated,axis=0))
        if scale > best:
            best = scale
            transform = matrix * scale
            offset = [300,175] - (rotated.max(axis=0)+rotated.min(axis=0))*scale/2
    def convert(coords):
        return (np.asarray(coords) @ transform + offset).round(1).tolist()
    return convert


def build(session):
    folder = RAW / 'races' / str(session)
    laps = json.loads((folder/'laps.json').read_bytes())
    pits = {(r['driver_number'], r['lap_number']) for r in json.loads((folder/'pit.json').read_bytes())}
    origin = min(datetime.fromisoformat(r['date_start']) for r in laps if r['date_start'])
    xy,sensors = read_streams(session,origin)
    n,lap,points,times = reference_lap(laps,xy,origin,pits)
    convert = project(points)
    cars = {}
    for number in sorted({r['driver_number'] for r in laps}):
        pos = sorted(xy[number])
        coords = convert([xy[number][t] for t in pos]) if pos else []
        cars[number] = dict(
            xy=[[t,x,y] for t,(x,y) in zip(pos,coords) if 0<=x<=600 and 0<=y<=350],
            sensors=[[t,*values] for t,values in sorted(sensors[number].items())])
    result = dict(session=session,origin=origin.isoformat(),reference=dict(number=n,lap=lap),
                  track=convert(points),cars=cars)
    TELEMETRY.mkdir(parents=True,exist_ok=True)
    path = TELEMETRY / f"{session}.json.gz"
    raw = json.dumps(result,separators=(',',':'),allow_nan=False).encode()
    atomic_save(path,gzip.compress(raw,compresslevel=5,mtime=0))
    print(session,n,lap,len(times),path.stat().st_size,
          [sum(len(car[k]) for car in cars.values()) for k in ('xy','sensors')],flush=True)


if __name__ == '__main__':
    for session in list(map(int,sys.argv[1:])) or SESSIONS:
        build(session)

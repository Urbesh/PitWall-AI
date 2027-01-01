"""On-demand, single-worker OpenF1 timing. No feed data enters model training."""
from collections import defaultdict
from datetime import datetime, timezone
from functools import lru_cache
import json
import math
import os
import re
from pitwall.api.archive import catalog, replay
from statistics import median
from threading import Lock, Thread
import time

import requests
from typing import Annotated, Literal
from fastapi import APIRouter, HTTPException, Query, Request, Response
from pitwall.strategy.live import context, advise
from pitwall.paths import RAW, DATA

router = APIRouter()
BASE = "https://api.openf1.org"
POLL = 15


def stamp(value):
    dt = datetime.fromisoformat(value)
    if dt.tzinfo is None:
        raise ValueError("Missing timezone")
    return dt.timestamp()


def numeric(v):
    return type(v) in (int, float) and math.isfinite(v)


def latest(rows, now):
    return sorted((r for r in rows if r.get("date") and stamp(r["date"]) <= now),
                  key=lambda r: stamp(r["date"]))


def snapshot(data, now):
    """Only admit completed laps, observed pit events and current stint information."""
    times = defaultdict(dict)
    recent = 0
    for lap in data["laps"]:
        duration = lap.get("lap_duration")
        if not numeric(duration) or duration <= 0 or not lap.get("date_start"):
            continue
        end = stamp(lap["date_start"]) + duration
        if end <= now:
            times[lap["driver_number"]][lap["lap_number"]] = (end, duration, lap.get("is_pit_out_lap"))
            recent = max(recent, end)
    positions = {r["driver_number"]: r["position"] for r in latest(data["position"], now)}
    intervals = {r["driver_number"]: r for r in latest(data["intervals"], now)}
    stops = defaultdict(set)
    for r in latest(data["pit"], now):
        stops[r["driver_number"]].add(r["lap_number"])
    names = {r["driver_number"]: r.get("name_acronym") for r in data["drivers"]}
    control = latest(data["race_control"], now)
    weather = latest(data["weather"], now)
    mode, features = context(data, now, times, stops, control, stamp, numeric)
    if intervals:
        recent = max(recent, max(stamp(r["date"]) for r in intervals.values()))
    cars = []
    for n in set(times) | set(positions) | set(intervals) | set(names):
        laps = times[n]
        number = max(laps, default=0)
        end, last, _ = laps.get(number, (0, None, None))
        stint = max((s for s in data["stints"] if s["driver_number"] == n
                     and s.get("lap_start") and s["lap_start"] <= number),
                    key=lambda s: s["lap_start"], default={})
        first = stint.get("lap_start", number + 1)
        age = stint.get("tyre_age_at_start")
        clean = [laps[i][1] for i in range(number-5, number+1)
                 if i in laps and i >= first and not laps[i][2] and i not in stops[n]]
        delta = round(median(clean[3:]) - median(clean[:3]), 3) if len(clean) == 6 else None
        reading = intervals.get(n)
        gap = reading.get("gap_to_leader") if reading and now-stamp(reading["date"]) <= 45 else None
        cars.append(dict(number=n, name=names.get(n) or f"#{n}", position=positions.get(n),
                         lap=number, last=last, compound=stint.get("compound"),
                         age=age + number-first+1 if numeric(age) else None,
                         gap=gap if numeric(gap) or isinstance(gap, str) else None,
                         stops=len(stops[n]), delta=delta, end=end))
    cars.sort(key=lambda c: (c["position"] or 999, -c["lap"], c["end"], c["number"]))
    for car in cars:
        car.pop("end")
    w = weather[-1] if weather and now-stamp(weather[-1]["date"]) < 180 else {}
    return dict(cars=cars, events=[dict(time=r["date"], message=r.get("message") or "",
                flag=r.get("flag")) for r in reversed(control[-5:])],
                temperature=w.get("track_temperature"), rain=w.get("rainfall"),
                last_signal=recent or None, clock=now, control=mode, _inputs=features)


@lru_cache(maxsize=1)
def recording():
    folder = RAW / "races" / "9550"
    data = {k: json.loads((folder / (k+".json")).read_bytes())
            for k in ("laps", "race_control", "weather", "intervals", "pit", "stints")}
    data.update(json.loads((DATA / "austria_timing.json").read_bytes()))
    return data, time.monotonic()


class Source:
    def __init__(self, personal_token=None):
        self.http = requests.Session()
        if personal_token is not None:
            self.http.trust_env = False
            self.token = personal_token
            self.username = self.password = None
            self.expires = float("inf")
            return
        self.token = os.getenv("OPENF1_TOKEN")
        self.expires = float("inf") if self.token else 0
        self.username = os.getenv("OPENF1_USERNAME")
        self.password = os.getenv("OPENF1_PASSWORD")

    def configured(self):
        return bool(self.token or (self.username and self.password))

    def fetch(self, endpoint, **params):
        if time.monotonic() >= self.expires:
            auth = self.http.post(BASE+"/token", data={"username": self.username,
                                  "password": self.password}, timeout=(3, 6), allow_redirects=False)
            auth.raise_for_status()
            payload = auth.json()
            self.token = payload["access_token"]
            self.expires = time.monotonic() + max(1, int(payload["expires_in"])-90)
        r = self.http.get(BASE+"/v1/"+endpoint, params=params, timeout=(3, 6),
                          headers={"Authorization": "Bearer "+self.token}, allow_redirects=False)
        if r.status_code == 401 and self.username and self.password:
            self.expires = 0
        if r.status_code == 404 and endpoint != "sessions" and r.json().get("detail") == "No results found.":
            return []
        if r.is_redirect is True:
            raise ValueError("Unexpected redirect")
        r.raise_for_status()
        rows = r.json()
        if not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows):
            raise ValueError("Invalid feed")
        return rows

    def read(self):
        sessions = self.fetch("sessions", session_key="latest")
        now = time.time()
        if not sessions:
            return {"state": "waiting", "notice": "No current session."}
        session = max(sessions, key=lambda s: stamp(s["date_start"]))
        key = session["session_key"]
        title = f'{session["country_name"]} · {session["session_name"]}'
        if now < stamp(session["date_start"]) or now > stamp(session["date_end"]):
            return dict(state="waiting", title=title, notice="Outside the scheduled session window.")
        data = {}
        deadline = time.monotonic() + 24
        for endpoint in ("drivers", "position", "laps", "stints", "race_control", "weather",
                         "pit", "intervals"):
            if endpoint in ("pit", "intervals") and session["session_type"] != "Race":
                data[endpoint] = []
                continue
            if time.monotonic() > deadline:
                raise requests.Timeout()
            params = {"session_key": key}
            if endpoint == "intervals":
                params["date>"] = datetime.fromtimestamp(now-180, timezone.utc).isoformat()
            rows = self.fetch(endpoint, **params)
            if any(r.get("session_key") != key for r in rows):
                raise ValueError("Mixed sessions")
            data[endpoint] = rows
        result = snapshot(data, time.time())
        json.dumps(result, allow_nan=False)
        return dict(result, state="live", title=title, session=key, end=stamp(session["date_end"]),
                    race=session["session_name"] == "Race" and session["session_type"] == "Race")


class Feed:
    def __init__(self, source):
        self.source = source
        self.lock = Lock()
        self.busy = False
        self.next = 0
        self.failures = 0
        self.value = {"state": "connecting", "notice": "Connecting to OpenF1…"}

    def refresh(self):
        try:
            value = self.source.read()
            error = None
        except Exception as exc:
            # No upstream response body or credentials in the public API.
            code = getattr(getattr(exc, "response", None), "status_code", None)
            error = {401: "Check OpenF1 credentials or renew the access token.",
                     403: "Check your OpenF1 live access.",
                     429: "OpenF1 rate limit reached. Retrying later."}.get(code, "Timing unavailable. Retrying.")
        with self.lock:
            if error:
                self.failures += 1
                self.value = dict(self.value, state="stale", notice=error)
                delay = min(180, POLL * 2**min(4, self.failures))
                if code in (401, 403, 429):
                    delay = max(60, delay)
            else:
                self.failures = 0
                self.value = value
                delay = 60 if value["state"] == "waiting" else POLL
            self.next = time.monotonic() + delay
            self.busy = False

    def current(self):
        if not self.source.configured():
            return dict(state="offline", notice="OpenF1 sign-in required. Start with live access or try the recorded race.")
        with self.lock:
            if not self.busy and time.monotonic() >= self.next:
                self.busy = True
                Thread(target=self.refresh, daemon=True).start()
            result = self.value.copy()
        now = time.time()
        if result.get("end", now) < now:
            return dict(state="waiting", notice="Scheduled session ended.", title=result.get("title"))
        if result["state"] == "live" and (not result["last_signal"] or
                now-result["last_signal"] > 120 or now-result["clock"] > 45):
            result.update(state="stale", notice="Waiting for fresh timing. Values may be out of date.")
        return result


feed = Feed(Source())


@lru_cache(maxsize=1)
def demo_snapshot(tick):
    data, start = recording()
    elapsed = max(0, tick*2-start)*6 % 1800
    result = snapshot(data, stamp("2024-06-30T13:36:00Z")+elapsed)
    return dict(result, state="demo", title="Austria 2024 · Race", session=9550, race=True)


def weekend(response: Response, demo: bool = False):
    response.headers["Cache-Control"] = "no-store"
    if demo:
        return demo_snapshot(int(time.monotonic() // 2))
    return feed.current()


@router.get("/weekend/sessions")
def sessions():
    return list(catalog().values())


def personal(request):
    # Never attach a visitor's bearer to the process-wide feed, cache or background thread.
    header = request.headers.get("authorization", "")
    if not re.fullmatch(r"Bearer [a-zA-Z0-9._~+/=-]{1,4096}", header):
        raise HTTPException(401, "Enter a valid OpenF1 access token.")
    source = Source(header[7:])
    try:
        board = source.read()
        now = time.time()
        if board["state"] == "live":
            if now > board["end"]:
                return dict(state="waiting", notice="Scheduled session ended.")
            if not board["last_signal"] or now - board["last_signal"] > 120:
                board.update(state="stale", notice="Waiting for fresh OpenF1 timing.")
        return board
    except requests.HTTPError as exc:
        status = getattr(exc.response, "status_code", None)
        if status in (401, 403, 429):
            raise HTTPException(status, "OpenF1 access unavailable.") from None
        raise HTTPException(502, "OpenF1 unavailable.") from None
    except (requests.RequestException, ValueError, KeyError, TypeError, ArithmeticError):
        raise HTTPException(502, "OpenF1 timing unavailable.") from None
    finally:
        source.http.close()


@router.get("/weekend")
def monitor(request: Request, response: Response, demo: bool = False,
            archive: int | None = None,
            checkpoint: Annotated[int | None, Query(ge=1, le=100)] = None,
            driver: Annotated[int | None, Query(ge=1, le=999)] = None,
            finish: Annotated[int | None, Query(ge=5, le=100)] = None,
            session: int | None = None,
            loss: Annotated[int, Query(ge=5, le=40)] = 22,
            scenario: Literal["AUTO", "SC", "VSC"] = "AUTO"):
    response.headers["Cache-Control"] = "private, no-store"
    response.headers["Vary"] = "Authorization"
    authenticated = "authorization" in request.headers
    if sum((demo, archive is not None, authenticated)) > 1:
        raise HTTPException(400, "Select one timing source.")
    if archive is not None:
        board = replay(archive, checkpoint, snapshot, stamp, numeric)
    elif authenticated:
        board = personal(request)
    else:
        board = weekend(response, demo)
    public = {k:v for k,v in board.items() if k != "_inputs"}
    if board.get("cars") and board["state"] in ("live", "demo", "archive"):
        number = driver or board["cars"][0]["number"]
        distance = 71 if demo else finish if board["session"] == session else None
        if archive is not None:
            distance = board["finish"]
        try:
            call = advise(board, number, distance, loss, request.app.state, scenario)
        except (ValueError, KeyError, ArithmeticError):
            call = {"reason": "Model inputs unavailable. Timing remains active."}
        public["advice"] = dict(call, driver=number, finish=distance, loss=loss, scenario=scenario)
    return public

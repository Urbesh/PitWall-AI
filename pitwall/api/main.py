"""Lesson 19. Local HTTP interface for the frozen PitWall replay."""
from contextlib import asynccontextmanager
from typing import Annotated

import pandas as pd
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi import FastAPI, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, field_validator

from pitwall.evaluation import backtest
from pitwall.api import archive, motion, sensors
from pitwall.api.weekend import router as weekend_router, stamp
from pitwall.strategy import monte_carlo as mc
from pitwall.data.collect import SESSION
from pitwall.paths import DATA, RAW
from pitwall.models.conditions import DISTANCE, design
from pitwall.strategy.hybrid import HORIZON, Settings
from pitwall.evaluation.lifespan import HOLDOUT
from pitwall.data.race_data import RACE_NAMES, timing

REPLAYS = backtest.RACES | HOLDOUT
SCHEDULE = {s: (RACE_NAMES[s], DISTANCE[s]) for s in backtest.DEVELOPMENT} | REPLAYS


@asynccontextmanager
async def startup(app: FastAPI):
    # The lesson loaders download missing files. Check the cache before calling them.
    for session in SCHEDULE:
        folder = RAW if session == SESSION else RAW / "races" / str(session)
        files = ["laps", "stints"]
        if session in REPLAYS:
            files += ["intervals", "pit", "race_control"]
        for name in files:
            path = folder / f"{name}.json"
            if not path.is_file():
                raise RuntimeError(f"Restore the missing lesson cache file {path}")

    state = app.state
    typical, state.biases, state.model = backtest.inputs()
    state.typical = typical
    state.residuals = {name: block.error_s.to_numpy()
                       for name, block in pd.read_csv(DATA / "hybrid_errors.csv").groupby("compound")}
    state.rows, state.drivers, state.history = {}, {}, {}
    state.replays = {}
    for session in SCHEDULE:
        if session in REPLAYS:
            rows, laps, _ = backtest.observations(session, typical, REPLAYS)
            state.rows[session] = rows
            state.replays[session] = timeline(laps, rows, REPLAYS[session][1])
            state.history[session] = laps[["driver_number", "lap_number", "lap_duration"]]
        else:
            laps = timing(session, "laps")
        state.drivers[session] = sorted(laps.driver_number.unique().tolist())
    yield


app = FastAPI(title="PitWall AI", version="1.0", lifespan=startup,
              description="Grand Prix strategy and timing, 2023-2025.")


app.include_router(weekend_router)


@app.exception_handler(RequestValidationError)
async def invalid_request(request: Request, exc: RequestValidationError):
    # Echoing the raw input can itself fail JSON serialization, e.g. Infinity.
    details = [{key: e[key] for key in ("loc", "msg", "type")} for e in exc.errors()]
    return JSONResponse({"detail": details}, status_code=422)


@app.get("/health")
def health():
    return {"status": "ok", "replay_sessions": len(archive.reports()), "sensor_sessions": sum(sensors.sensor_file(int(k), REPLAYS) is not None for k in archive.reports())}


class Race(BaseModel):
    session_key: int
    name: str
    laps: int
    replay_available: bool
    year: int = 2024
    sensors: bool = False
    strategy_model: bool = False
    pit_data: bool = True


@app.get("/races")
def races(all_seasons: bool = False) -> list[Race]:
    if all_seasons:
        return [Race(session_key=k, year=s["year"], name=s["meeting_name"].removesuffix(" Grand Prix"),
                     laps=archive.grand_prix(k)["laps"], replay_available=True, sensors=sensors.sensor_file(k, REPLAYS) is not None, strategy_model=k in REPLAYS,
                     pit_data=bool(archive.grand_prix(k)["stops"]))
                for k,s in archive.catalog().items() if s["session_name"]=="Race" and not s["is_cancelled"]]
    return [Race(session_key=s, name=name, laps=n, replay_available=s in REPLAYS, sensors=sensors.sensor_file(s, REPLAYS) is not None, strategy_model=s in REPLAYS)
            for s, (name, n) in SCHEDULE.items()]


class Driver(BaseModel):
    driver_number: int
    eligible_laps: list[int]


@app.get("/drivers")
def drivers(request: Request, session_key: int = 9550) -> list[Driver]:
    """Training sessions have no eligible replay laps."""
    if session_key not in SCHEDULE:
        raise HTTPException(404, "Unknown session. See /races.")
    state = request.app.state
    rows = state.rows.get(session_key)
    return [Driver(driver_number=d, eligible_laps=[] if rows is None else
                   sorted(rows.loc[rows.driver_number == d, "lap_number"].tolist()))
            for d in state.drivers[session_key]]


class Checkpoint(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    session_key: int = Field(gt=0, examples=[9550])
    driver_number: int = Field(gt=0, examples=[1])
    lap_number: int = Field(gt=0, examples=[43])


def lookup(state, point):
    rows = state.rows.get(point.session_key)
    if rows is None:
        raise HTTPException(404, "Choose a replay session from /races.")
    match = rows[(rows.driver_number == point.driver_number) &
                 (rows.lap_number == point.lap_number)]
    if match.empty:
        raise HTTPException(404, f"Check eligible_laps in /drivers?session_key={point.session_key}")
    return match.copy()


class LapTime(BaseModel):
    lap: int
    seconds: float


class Forecast(BaseModel):
    history: list[LapTime]
    target_lap: int
    compound: str
    current_s: float
    delta_s: float
    predicted_s: float


@app.post("/predict")
def predict(point: Checkpoint, request: Request) -> Forecast:
    """Forecast lap time assuming five more clean laps on the same set."""
    state = request.app.state
    row = lookup(state, point)
    delta = float(state.model.predict(design(row, "Traffic"))[0])
    current = row.lap_duration.item()
    times = state.history[point.session_key]
    recent = times[(times.driver_number == point.driver_number) &
                   times.lap_number.between(point.lap_number - 9, point.lap_number) &
                   times.lap_duration.gt(0)].sort_values("lap_number")
    history = [LapTime(lap=r.lap_number, seconds=r.lap_duration) for r in recent.itertuples()]
    return Forecast(history=history, target_lap=point.lap_number + HORIZON, compound=row.compound.item(),
                    current_s=current, delta_s=delta, predicted_s=current + delta)


class Stint(BaseModel):
    compound: str
    end_lap: int


class Strategy(BaseModel):
    feasible_plans: int
    pit_cost_s: float
    next_stop_lap: int | None
    stints: list[Stint]


@app.post("/strategy")
def strategy(point: Checkpoint, request: Request) -> Strategy:
    """Hybrid ranking with fixed tyre limits. Null next stop means stay out to the finish."""
    state = request.app.state
    row = lookup(state, point)
    result = backtest.recommend(row, state.model, state.biases, structured=True).iloc[0]
    plan = result.hybrid_plan
    if not plan:
        raise HTTPException(409, "No feasible plan under the fixed tyre and stint limits.")
    return Strategy(feasible_plans=result.feasible, pit_cost_s=Settings().pit_s,
                    next_stop_lap=plan[0][1] if len(plan) > 1 else None,
                    stints=[Stint(compound=t, end_lap=end) for t, end in plan])


Probability = Annotated[float, Field(strict=True, ge=0, le=1)]


class Duel(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    trials: int = Field(10000, strict=True, ge=1, le=50000)
    seed: int = Field(42, strict=True, ge=0, le=2**32-1)
    session_key: int = Field(9472, strict=True, gt=0)
    focus: int | None = Field(None, strict=True, ge=1, le=999)
    opponent: int | None = Field(None, strict=True, ge=1, le=999)
    gap_ms: int = Field(1800, strict=True, ge=-60000, le=60000,
                        description="Positive means the focus driver starts behind the opponent.")
    ver_prob: list[Probability] = Field(list(mc.Assumptions().ver_prob), min_length=4,
                                        max_length=4, description="Pit probabilities for the next four laps.")

    @field_validator("ver_prob")
    @classmethod
    def unit_sum(cls, values):
        if abs(sum(values) - 1) > 1e-9:
            raise ValueError("Pit probabilities must sum to one")
        return values


class Outcome(BaseModel):
    box_lap: int
    ahead_pct: float
    tie_pct: float
    behind_pct: float
    mean_gap_s: float
    mc_se_pp: float


class Simulation(BaseModel):
    recommended_lap: int
    outcomes: list[Outcome]


@app.get("/simulate")
def duel_grid(session_key: int = 9472):
    archive.grand_prix(session_key)
    return list(mc.profiles(session_key).values())


@app.post("/simulate")
def simulate(body: Duel) -> Simulation:
    """Maximise the focus driver's chance of leading after five laps. Omit both IDs for the original lesson."""
    archive.grand_prix(body.session_key)
    if body.focus is not None or body.opponent is not None or body.session_key != 9472:
        roster = mc.profiles(body.session_key)
        if body.focus == body.opponent or body.focus not in roster or body.opponent not in roster:
            raise HTTPException(422, "Select two distinct drivers from the selected race.")
    try:
        gaps, _ = mc.simulate(mc.Assumptions(**body.model_dump(exclude={"focus", "opponent","session_key"})),
                              focus=body.focus, opponent=body.opponent, session=body.session_key)
    except (OSError, KeyError, ValueError) as exc:
        raise HTTPException(503, "Restore the race timing files and retry.") from exc
    table = mc.summary(gaps)
    return Simulation(recommended_lap=table.ahead_pct.idxmax(),
                      outcomes=[Outcome(box_lap=lap, **row.to_dict()) for lap, row in table.iterrows()])


@app.get("/backtest")
def scores(session_key: int | None = None):
    """Saved benchmarks. Accuracy and agreement are fractions. Pace MAE is in seconds."""
    if session_key is not None:
        return archive.grand_prix(session_key)
    try:
        pace = pd.read_csv(DATA / "backtest_summary.csv", index_col=0).rename_axis("race")
        calls = pd.read_csv(DATA / "lifespan_scores.csv")
        for frame, fields in ((pace, ["model_mae","repeat_mae","pace_n"]),
                              (calls, ["f1","agreement"])):
            if frame.empty or not frame[fields].map(pd.api.types.is_number).all().all():
                raise ValueError("Invalid report")
            if frame.isna().any().any() or frame.isin([float("inf"), -float("inf")]).any().any():
                raise ValueError("Missing or non-finite score")
        if not {"race","method"}.issubset(calls) or not calls.race.eq("Held out").any():
            raise ValueError("Incomplete scores")
    except (OSError, KeyError, ValueError) as exc:
        raise HTTPException(503, "Restore the backtest and lifespan score files and retry.") from exc
    return {"pace_and_strategy": pace.reset_index().to_dict("records"),
            "tyre_limits": calls.to_dict("records")}


class ReplayLap(BaseModel):
    lap: int
    start_ms: int
    end_ms: int
    compound: str
    pit: bool
    checkpoint: bool
    sectors: list[int] | None = None
    out: bool = False


class ReplayCar(BaseModel):
    code: str | None = None
    number: int
    laps: list[ReplayLap]
    retired: bool = False
    splits: list[float] = []
    visits: list[dict] = []


def timeline(laps, rows, finish):
    """Synchronise all cars to the earliest start. Keep completed laps only."""
    origin = laps.start.min()
    eligible = set(zip(rows.driver_number, rows.lap_number))
    valid = laps[laps.lap_number.between(1, finish) & laps.end.notna()
                 & laps.lap_duration.gt(0)].sort_values("lap_number")
    cars = []
    for number, group in valid.groupby("driver_number"):
        records = []
        for r in group.itertuples():
            start = round((r.start - origin).total_seconds() * 1000)
            end = round((r.end - origin).total_seconds() * 1000)
            # The next recorded start can differ slightly from the previous finish.
            if records and records[-1].lap + 1 == r.lap_number:
                start = records[-1].end_ms
            if end <= start or (records and (r.lap_number <= records[-1].lap or start < records[-1].end_ms)):
                raise ValueError(f"Invalid replay timing for car {number}, lap {r.lap_number}")
            records.append(ReplayLap(
                lap=r.lap_number, start_ms=start, end_ms=end,
                compound=r.compound if pd.notna(r.compound) else "UNKNOWN",
                pit=r.entering, checkpoint=(number, r.lap_number) in eligible))
        cars.append(ReplayCar(number=number, laps=records))
    return cars


@app.get("/replay")
def replay(request: Request, session_key: int = 9550) -> list[ReplayCar]:
    """Recorded lap boundaries in elapsed milliseconds for offline replay."""
    if session_key not in REPLAYS:
        cars = archive.timeline(session_key, stamp)
    else:
        cars = [c.model_dump() for c in request.app.state.replays[session_key]]
    return motion.enrich(session_key, cars, stamp)


@app.get("/outline")
def outline(session_key: int):
    archive.grand_prix(session_key)
    return archive.outlines()[str(session_key)]


@app.get("/telemetry", response_class=FileResponse)
def telemetry(session_key: int = 9550):
    """Offline map and time series. xy rows are [ms,x,y] in SVG units.
    Sensor rows are [ms,km/h,throttle %,brake on,gear,rpm].
    """
    path = sensors.sensor_file(session_key, REPLAYS) if session_key in archive.reports() else None
    if path is None:
        raise HTTPException(404, "No telemetry cache for this session.")
    return FileResponse(path, media_type="application/json",
                        headers={"Content-Encoding": "gzip"})

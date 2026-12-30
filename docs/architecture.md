# Architecture and data reference

[Home](../README.md) · [Methods](methodology.md) · [Reproduction](reproduction.md)

## Two paths through the system

~~~mermaid
flowchart TD
  A[OpenF1 snapshots] --> B[Timing and race control]
  B --> C[Training features]
  C --> D[Walk-forward validation]
  D --> E[Frozen XGBoost model]
  B --> F[Historical checkpoints]
  E --> G[Forecast and strategy search]
  F --> G
  G --> H[Backtest reports]
  A --> I[Position and sensor processing]
  I --> J[Compressed replay files]
  G --> K[FastAPI]
  J --> K
  H --> K
  K --> L[React dashboard]
~~~

Offline experiments create the model and reports. At startup the [API](../pitwall/api/main.py) loads the model, historical bias estimates, lap times and eligible checkpoints once per worker. A request selects an existing checkpoint and computes its forecast or plan. Model training is outside the request path.

## Where the files belong

| Location | Contents and ownership |
|---|---|
| [pitwall/paths.py](../pitwall/paths.py) | One source of filesystem paths. RAW is the timing cache. DATA is the processed CSV directory. MODEL is the trained JSON file. |
| [data/raw](../data/raw) | Original OpenF1 snapshots. Bahrain 9472 uses the top level for compatibility. The other twelve sessions use races/session_key/. |
| [data/processed](../data/processed) | 55 derived CSVs from the experiments. Treat them as reproducible outputs. |
| [models/pace_xgb.json](../models/pace_xgb.json) | Serialized XGBoost estimator. The code that trains it lives in [pitwall/models](../pitwall/models). Keep it paired with the traffic feature schema and hybrid_errors.csv. |
| [data/telemetry](../data/telemetry) | Five gzip-compressed JSON files keyed by session. Each contains a reference path and per-car time series. Raw ten-minute downloads are excluded from the archive. |
| [reports](../reports) | Interactive HTML reports, the baseline report template and 19 PNG charts. Open HTML locally for interactivity. |
| [notebooks](../notebooks/README.md) | Ordered teaching examples with saved outputs. Shared runtime logic belongs in the package. |
| [frontend/src](../frontend/src) | App entry, [views](../frontend/src/views), [services](../frontend/src/services), shared [components](../frontend/src/components) and [replay](../frontend/src/replay). |
| [tests](../tests) and [frontend/tests](../frontend/tests) | Python tests, browser checks and tests for data validation, time lookup and interpolation. |

## Session register

| Role in the final workflow | 2024 sessions |
|---|---|
| Initial training | Bahrain 9472, Saudi Arabia 9480, Australia 9488, Japan 9496 |
| Expanding validation, then final fitting | China 9673, Miami 9507, Imola 9515, Barcelona 9539 |
| Frozen pace test, then strategy development | Austria 9550 |
| Additional strategy backtest and calibration | Hungary 9566, Monza 9590 |
| Held-out lifespan policy comparison | Baku 9598, Singapore 9606 |

Only the final five sessions offer interactive replay. Earlier experiments used smaller subsets. Session IDs are identifiers. Calendar order comes from [the training code](../pitwall/models/walk_forward.py).

## Data contracts and units

- Timing records use session_key, driver_number and lap_number. lap_duration is seconds. date_start is a UTC timestamp. Stint lap_start and lap_end are inclusive. tyre_age_at_start records prior use. The age feature counts laps before the observed lap.
- A decision timestamp is the recorded start plus duration of the current lap. Completed lap n is the last input. The forecast label is the time on lap n+5 minus lap n, in seconds.
- Pit entry is charged on the final lap of the outgoing stint. The new compound starts on the following lap. next_stop_lap is null for a feasible plan running to the finish. HTTP 409 indicates that no plan satisfies the constraints.
- The optimiser uses integer milliseconds for illustrative tyre and stop costs. The API returns lap times and pit costs in seconds. The duel accepts a gap in milliseconds. A positive gap places Norris behind Verstappen.
- The replay clock uses milliseconds since the first recorded lap start. A lap is active from its start up to, but excluding, its end. The next lap begins at that crossing. Missing completed laps are omitted.
- Each telemetry file stores a track array and cars indexed by number. xy rows contain elapsed milliseconds and two SVG coordinates. sensors rows contain elapsed milliseconds, km/h, throttle percent, brake on/off, gear and RPM. A missing throttle is null. The dashboard interpolates positions across gaps up to 1.2 seconds. Sensor readings expire after one second. Track rotation and scaling preserve aspect ratio. Screen coordinates are unsuitable for measuring physical corner distances.

## API map

The [frontend client](../frontend/src/services/api.ts) prefixes requests with /api. [Vite](../frontend/vite.config.ts) strips that prefix and forwards to port 8000. Use the paths below when calling the API directly.

| Method and path | Request | Dashboard use |
|---|---|---|
| GET /health | None | Confirm startup |
| GET /races | None | Session menu and replay availability |
| GET /drivers | session_key query | Car numbers and eligible laps |
| POST /predict | Checkpoint JSON | Recent times and five-lap forecast |
| POST /strategy | Checkpoint JSON | Ranked plan, stop, pit cost and number of feasible options |
| POST /simulate | Duel assumptions | Pit-lap probabilities in the hypothetical Bahrain duel |
| GET /backtest | None | Saved accuracy and pace tables |
| GET /replay | session_key query | All timed car laps and checkpoint flags |
| GET /telemetry | session_key query | Compressed track and sensor payload |

For a complete request, send this JSON to POST /predict or POST /strategy.

~~~json
{"session_key":9550,"driver_number":1,"lap_number":43}
~~~

A malformed field returns 422. A missing or ineligible checkpoint returns 404. Missing report files can return 503. Check [Swagger UI](http://127.0.0.1:8000/docs) for request examples once the server starts.

## Frontend trace

[main.tsx](../frontend/src/main.tsx) chooses a screen. [Strategy.tsx](../frontend/src/views/Strategy.tsx) requests eligible laps and sends the checkpoint to both analytical endpoints. [Load.tsx](../frontend/src/components/Load.tsx) handles status, cancellation and retry. A keyed panel unmounts when the inputs change.

[RaceReplay.tsx](../frontend/src/replay/RaceReplay.tsx) owns one shared clock and the selected car. [engine.ts](../frontend/src/replay/engine.ts) finds the active lap. [Telemetry.tsx](../frontend/src/replay/Telemetry.tsx) looks up recorded samples. If telemetry is unavailable the interface identifies the schematic fallback. [Duel.tsx](../frontend/src/views/Duel.tsx) and [Backtests.tsx](../frontend/src/views/Backtests.tsx) use independent requests.

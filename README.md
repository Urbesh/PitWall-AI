# PitWall AI

[Telemetry model evaluation](docs/telemetry-model.md) · [Full sensor replay](docs/replay-integration.md) · [Clock alignment](docs/synchronization.md) · [Pit-stop reliability](docs/stops.md) · [Independent validation](docs/validation.md) · [Telemetry gap study](docs/gaps.md) · [Four-race data pilot](docs/pilots.md) · [Upgrade journal](docs/upgrades.md) · [Historical data audit](notebooks/23-Historical-Audit.ipynb)

[Three-season dashboard guide](docs/seasons.md) · 22 races in 2023, 24 in 2024 and 24 in 2025.

[Race weekend guide](docs/race-weekend.md) · Start the timing monitor with `uv run python -m pitwall.weekend` after building the dashboard. Choose recorded timing or sign in to OpenF1 for live access.

**When should a Formula 1 driver pit, and how much confidence should we put in that call?** PitWall AI explores that question with 2023–2025 Grand Prix timing, a five-lap XGBoost pace model, a constrained tyre strategy simulator and a replay dashboard. This is an independent educational project.

[Notebook index](notebooks/README.md) · [How the model works](docs/methodology.md) · [Development journal](docs/progress.md) · [Reproduce results](docs/reproduction.md) · [Architecture and data](docs/architecture.md)

![Austria lap 43 strategy call and tyre plan](docs/images/strategy.png)

## Start here

New to F1? The dashboard opens a guided tour on your first visit. Use **Next** and **Previous** to follow the highlighted charts. **Skip tour** or Escape returns to the dashboard. Select **Tour** beside the page title to replay it.

| Goal | Start with |
|---|---|
| Understand the project in five minutes | [Decisions, evidence and limitations](docs/methodology.md) |
| Follow the work from the beginning | [01 · Bahrain baseline](notebooks/01-Bahrain-Baseline.ipynb) and the [22-lesson index](notebooks/README.md) |
| See the analysis without installing anything | Open [Bahrain EDA](reports/Bahrain-EDA.html), [feature engineering](reports/Bahrain-Features.html) or the [interactive baseline report](reports/report.html) locally |
| Trace a request through the code | [Architecture](docs/architecture.md) and [API walkthrough](docs/Lesson19.md) |
| Check testing and failure cases | [Reproduction guide](docs/reproduction.md) and [previous audit](docs/AUDIT.md) |

## Run locally

Extract the full archive. Open the folder containing this README and pyproject.toml. You need Python 3.12, uv, and Node.js with npm. Node 20.20.2 was used for verification. Dependency installation can require internet access. The repository includes 70 timed replays and five original sensor files. The [Phase 7 build](docs/replay-integration.md) enables all 70 sensor replays locally. Generated files stay outside Git.

In the first terminal, start FastAPI.

~~~powershell
uv sync --frozen
uv run python -m uvicorn pitwall.api.main:app --reload
~~~

In a second terminal, start the dashboard from the same project root.

~~~powershell
cd frontend
npm ci
npm run dev
~~~

Visit the URL Vite prints, usually [localhost:5173](http://localhost:5173). Explore [interactive API documentation](http://127.0.0.1:8000/docs). Stop both processes with Ctrl+C. For notebooks only, the Python environment is sufficient.

## Reproduce one decision

1. In **Race strategy**, choose Austria, car 1 and lap 43. The model forecasts a 70.977-second lap 48 under uninterrupted running on the same set.
2. The simulator ranks 1,046 feasible plans using a 21-second stop assumption. Its preferred plan runs hard tyres through lap 50 and mediums to lap 71.
3. In **Race replay**, jump to the L43 checkpoint. The timing display has just entered lap 44. The next recorded stop was lap 51. This one-lap difference measures agreement with the team. We cannot observe the race time of the unchosen plan.

![Replay with synchronised telemetry and recorded pit stops](docs/images/replay.png)

## What the experiments found

- On [772 eligible Austrian pace windows](data/processed/austria_scores.csv), the five-lap mean absolute error was 0.350 s for XGBoost and 0.439 s for repeating the current lap.
- On [Hungary and Monza](data/processed/backtest_summary.csv), the hybrid strategy matched the team's five-lap pit decision 74.2% of the time. Always predicting stay out matched 87.1%. The strategy remains experimental.
- [Adaptive tyre limits](data/processed/lifespan_scores.csv) scored lower than fixed limits on held-out pit-call F1. The default remains fixed.

## Project layout

~~~text
PitWall-AI/
├── pitwall/               Python implementation
│   ├── paths.py           Shared paths resolved from this checkout
│   ├── data/              Timing, flags, telemetry and caching
│   ├── analysis/          Baselines, feature engineering, pit loss and EDA
│   ├── models/            Tyre pace, training and chronological validation
│   ├── strategy/          Simulation, optimisation, duels and uncertainty
│   ├── evaluation/        Historical backtests and lifespan calibration
│   └── api/               FastAPI application
├── frontend/              React, TypeScript, Vite and browser tests
├── notebooks/             22 numbered Jupyter lessons with saved results
├── data/                  Raw race records, processed CSVs and replay streams
├── models/                Frozen XGBoost model
├── reports/               Offline HTML reports and charts
├── docs/                  Methods, architecture, journal and audit
├── scripts/               Rebuild and notebook verification tools
├── tests/                 Python unit and integration tests
├── pyproject.toml         Python version and dependencies
└── uv.lock                Locked Python dependency versions
~~~

The data originates from [OpenF1](https://openf1.org/docs/). Replay coordinates are approximate. The dashboard uses historical sessions and a hypothetical Bahrain duel. It does not provide live team strategy or tyre safety guidance.

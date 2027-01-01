# Notebook index

Open the whole project in VS Code. Run the following from the project root.

~~~powershell
uv sync --frozen
~~~

Select the Python interpreter from .venv in the notebook kernel picker. Run cells in order. Each notebook locates the project root and starts independently with the bundled data. The six additional lessons numbered 01, 04 and 19–22 document existing project work. The sixteen earlier notebooks retain their worked outputs. The application lessons use the actual Python interfaces and saved data. Use the linked guides to follow the React code in the browser.

## From timing records to a first simulator

| Lesson | Question | Implementation |
|---|---|---|
| [01 · Bahrain baseline](01-Bahrain-Baseline.ipynb) | Can tyre features beat the last completed lap? | [Baseline](../pitwall/analysis/baseline.py) |
| [02 · Race EDA](02-Bahrain-EDA.ipynb) | Where do lap-time spikes and tyre changes occur? | [Charts](../pitwall/analysis/eda.py) |
| [03 · Features](03-Bahrain-Features.ipynb) | How do we construct a rolling history without future laps? | [Features](../pitwall/analysis/features.py) |
| [04 · Pit loss](04-Pit-Loss.ipynb) | How much time did an in-lap and out-lap cost together? | [Loss estimator](../pitwall/analysis/pit_loss.py) |
| [05 · Bahrain strategy](05-Bahrain-Strategy.ipynb) | Can a new set recover the stop cost? | [Simulator](../pitwall/strategy/simulator.py) |
| [06 · Tyre pace](06-Bahrain-Tyre-Model.ipynb) | Can we estimate a compound-specific pace curve? | [Tyre model](../pitwall/models/tyre_model.py) |

## Generalisation and race conditions

| Lesson | Question | Implementation |
|---|---|---|
| [07 · Multi-race](07-Multi-Race.ipynb) | What transfers between tracks? | [Race pairs](../pitwall/models/multi_race.py) |
| [08 · Race control](08-Race-Control.ipynb) | Which forecasts overlap an interruption? | [Intervals](../pitwall/data/race_control.py) |
| [09 · Green flag](09-Green-Flag.ipynb) | What happens on an uninterrupted tyre set? | [Green pace](../pitwall/models/green_flag.py) |
| [10 · Conditions](10-Real-Conditions.ipynb) | Do recent form, traffic and weather help? | [Context](../pitwall/models/conditions.py) |
| [11 · Walk-forward](11-Walk-Forward.ipynb) | How should a tree model be selected across time? | [Training](../pitwall/models/walk_forward.py) |
| [12 · Flag-dependent pit loss](12-Pit-Control.ipynb) | How much evidence supports cheaper stops under neutralisation? | [Pit control](../pitwall/analysis/pit_control.py) |

## Decision-making and validation

| Lesson | Question | Implementation |
|---|---|---|
| [13 · Multi-stop](13-Multi-Stop.ipynb) | Which feasible sequence minimises race time? | [Optimiser](../pitwall/strategy/multi_stop.py) |
| [14 · Duel](14-Duel.ipynb) | When can an undercut work? | [Head-to-head model](../pitwall/strategy/duel.py) |
| [15 · Monte Carlo](15-Monte-Carlo.ipynb) | How often does each stop leave Norris ahead? | [Simulation](../pitwall/strategy/monte_carlo.py) |
| [16 · Hybrid strategy](16-Hybrid-Strategy.ipynb) | How does one forecast affect an entire plan? | [Integration](../pitwall/strategy/hybrid.py) |
| [17 · Backtesting](17-Backtesting.ipynb) | How do locked decisions compare with observed outcomes? | [Evaluation](../pitwall/evaluation/backtest.py) |
| [18 · Tyre lifespan](18-Tyre-Lifespan.ipynb) | Did adaptive penalties generalise to new races? | [Calibration](../pitwall/evaluation/lifespan.py) |

## Application engineering

| Lesson | Notebook exercise | Engineering walkthrough |
|---|---|---|
| [19 · FastAPI](19-FastAPI.ipynb) | Send valid and invalid requests to the model | [Backend](../docs/Lesson19.md) |
| [20 · Dashboard](20-Dashboard.ipynb) | Reconstruct stint bar widths and handle a rejected plan | [React and TypeScript](../docs/Lesson20.md) |
| [21 · Replay](21-Replay.ipynb) | Check an exact timing boundary | [Replay engine](../docs/Lesson21.md) |
| [22 · Telemetry](22-Telemetry.ipynb) | Synchronise independent telemetry streams | [Circuit reconstruction](../docs/Lesson22.md) |

## Upgrade studies

[30 · Telemetry and pace](30-Telemetry-Pace.ipynb) · [Model evaluation](../docs/telemetry-model.md)

[29 · Replay integration](29-Replay-Integration.ipynb) · [Telemetry build guide](../docs/replay-integration.md)

[28 · Pit clock alignment](28-Pit-Clocks.ipynb) · [Synchronization guide](../docs/synchronization.md)

[27 · Pit-stop reliability](27-Pit-Reliability.ipynb) · [Detector guide](../docs/stops.md)

[26 · Independent validation](26-Independent-Validation.ipynb) · [Parquet and collection guide](../docs/validation.md)

[25 · Telemetry gaps](25-Telemetry-Gaps.ipynb) · [Gap analysis guide](../docs/gaps.md)

[24 · Four-race pilot](24-Pilot-Collection.ipynb) · [Collection guide](../docs/pilots.md)

[23 · Historical data audit](23-Historical-Audit.ipynb) · [Decisions and evidence](../docs/upgrades.md)

[Project home](../README.md) · [Detailed development history](../docs/progress.md) · [Run all notebooks](../docs/reproduction.md)

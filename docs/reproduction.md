# Reproduce and verify PitWall AI

[Home](../README.md) · [Data reference](architecture.md) · [Notebook index](../notebooks/README.md)

Run commands from the directory containing pyproject.toml unless a step says otherwise. Start from a fresh extraction for experimental reruns. Python code now uses package imports. Replace older commands such as python walk_forward.py with the module invocation below. The API entry point is pitwall.api.main:app.

## 1. Inspect or run a lesson

~~~powershell
uv sync --frozen
uv run python scripts/check_notebooks.py 1 4 11
~~~

The checker validates notebook structure and executes code cells in order in separate IPython processes. Omit the lesson numbers to run all notebooks. This works without a notebook server. It uses a noninteractive plotting backend. For interactive figures, open the notebooks in VS Code or Jupyter and select the project environment. Existing notebook files are preserved. Some cells regenerate analysis charts.

## 2. Rebuild the offline experiments

The archive includes a working model, timing snapshots and generated reports. This command is optional. It overwrites derived CSVs, figures, the baseline report and trained model. Stop FastAPI first and use a separate extraction if you need to keep the starting results.

~~~powershell
uv run python scripts/rebuild.py
~~~

The [rebuild script](../scripts/rebuild.py) runs 20 modules in dependency order, stopping at the first error. It uses the available timing snapshots. Some loaders request missing data from OpenF1 when files are absent. Restore the original archive for a like-for-like comparison.

| Stages | Important dependency | Output to inspect |
|---|---|---|
| 01–04 | Raw laps, stints and pit timing | [Predictions](../data/processed/predictions.csv), [features](../data/processed/features.csv), [pit windows](../data/processed/pit_losses.csv) |
| 05–06 | A lap 32 snapshot | [Strategy trace](../data/processed/strategy_laps.csv), [learned coefficients](../data/processed/learned_pace.csv) |
| 07–10 | Multiple races, flags, weather and gaps | [Control windows](../data/processed/control_windows.csv), [development features](../data/processed/condition_features.csv) |
| 11–12 | Development races and Austrian holdout | [Fold scores](../data/processed/race_folds.csv), [model](../models/pace_xgb.json), [pit costs](../data/processed/pit_control_circuits.csv) |
| 13–15 | Tyre inventory and circuit pit costs | [Optimal plans](../data/processed/multi_stop.csv), [duel](../data/processed/duel_results.csv), [simulation](../data/processed/mc_summary.csv) |
| 16–18 | Frozen model, fold residuals and timing | [Residuals](../data/processed/hybrid_errors.csv), [calls](../data/processed/backtest_decisions.csv), [lifespan scores](../data/processed/lifespan_scores.csv) |

For a targeted run, use the following commands in order if the pace model changed. Changes to training inputs may require the full rebuild. Restart FastAPI after updating the files it loads at startup.

~~~powershell
uv run python -m pitwall.models.walk_forward
uv run python -m pitwall.strategy.hybrid
uv run python -m pitwall.evaluation.backtest
uv run python -m pitwall.evaluation.lifespan
~~~

The pre-rendered EDA and feature HTML lessons are historical snapshots. The pipeline refreshes their data and charts. Export the corresponding notebooks to HTML separately if you need updated static lesson pages.

## 3. Optional telemetry regeneration

The compressed files already support local replay. Use these commands only to fetch and process the much larger raw streams. They require internet access and extra storage. Download windows are cached in .telemetry-cache. Retry an interrupted transfer by rerunning the first command.

~~~powershell
uv run python -m pitwall.data.fetch_telemetry
uv run python -m pitwall.data.telemetry
~~~

Use a session number after the second command to process one race. See [the telemetry lesson](Lesson22.md) for the sampling and projection rules.

## 4. Run the checks

~~~powershell
uv run python -m unittest discover
uv run python scripts/check_notebooks.py
cd frontend
npm ci
npm test
npm run build
~~~

Start the API and Vite as shown in the [README](../README.md). With Chrome installed and Vite on port 5173, run the browser check in another terminal.

~~~powershell
cd frontend
npm run test:browser
~~~

The [audit](AUDIT.md) describes the earlier regression suite. The reorganized project also checks the NumPy probability sweep used in Lesson 15. The audit's coverage percentage is a historical measurement.

## 5. Troubleshooting

| Symptom | Check |
|---|---|
| Python cannot import pitwall | Open the extracted root and use python -m with the full package name. In a notebook run the first code cell. |
| Model or timing file missing | Restore models and data from the full download. The frontend alone cannot produce predictions. |
| Connection refused | Wait for API startup, then open [health](http://127.0.0.1:8000/health). Check port 8000 and restart Vite after a configuration change. |
| No plan for a selectable lap | A valid pace estimate can coexist with an infeasible tyre strategy. Hungary, car 18, lap 42 is a regression case. |
| No replay data for a race | Choose one of the five replay sessions listed in the [session register](architecture.md). |
| Notebook environment differs from the terminal | Select the interpreter under .venv and restart the kernel. The supplied checker uses the environment selected by uv. |

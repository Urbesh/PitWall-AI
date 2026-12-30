# Lesson 19 · From a race checkpoint to an HTTP response

Our first question is how fast driver 1 might go on lap 48, given what we know at the end of lap 43 in Austria. Keep [pitwall/api/main.py](../pitwall/api/main.py) open beside the browser.

## 1. Start the server

Extract the whole archive. Open PowerShell in the PitWall-AI folder containing pyproject.toml. Use Python 3.12 and uv as in the previous lessons.

```powershell
uv sync --frozen
uv run python -m uvicorn pitwall.api.main:app --reload
```

The first command installs the versions in uv.lock. Uvicorn imports the object called app from pitwall/api/main.py. Reload restarts the server after code changes. Wait for startup to complete. Stop it with Ctrl+C.

The startup function runs once per worker before the yield. It checks the local cache, loads the trained XGBoost model and builds the eligible checkpoints. Each request accesses this shared state through request.app.state. No model training runs inside a request.

## 2. Discover the data with GET

Open [Swagger UI](http://127.0.0.1:8000/docs). Expand a route, click **Try it out**, then **Execute**. You can also open these GET links directly.

- [/health](http://127.0.0.1:8000/health) confirms startup and reports five replay sessions.
- [/races](http://127.0.0.1:8000/races) lists 13 sessions. Choose a race with replay_available set to true. The eight development races are excluded from replay.
- [/drivers?session_key=9550](http://127.0.0.1:8000/drivers?session_key=9550) lists car numbers and eligible laps in Austria. Find driver 1 and lap 43. The part after the question mark supplies a query parameter.

Lesson 17 checks 28, 23, 18, 13 and 8 laps before the scheduled finish. Austria has 71 laps, so the first checkpoint is 71 − 28 = 43. Pit activity, flags and tyre history can exclude individual drivers. Use this list for selecting examples only. Future availability would be unknown during a live race.

## 3. Send a prediction with POST

Expand POST /predict and click **Try it out**. Paste this JSON into the request body and execute.

```json
{"session_key": 9550, "driver_number": 1, "lap_number": 43}
```

Follow these lines in predict.

1. FastAPI reads the Checkpoint type annotation. Pydantic checks the three positive integers and rejects extra keys before the function runs.
2. lookup selects one row. The features in backtest.observations use readings available by that lap's end. We copy the selection so a request can work independently.
3. design(row, "Traffic") prepares the model inputs in training order. predict returns one delta per row, so [0] takes the first value.
4. The model estimates a change in seconds. Add 0.07256 to the current 70.904 to get **70.97656 seconds** for lap 48. A positive delta means slower. This assumes five more clean laps on the same set.
5. Forecast defines the response fields. FastAPI validates them and sends JSON back to the client.

Try lap 44 to get a 404 for an unavailable checkpoint. Try lap 0 to get a 422 for an invalid field. Restore lap 43.

## 4. Turn pace into a pit decision

Send the same body to POST /strategy. The hybrid method uses the forecast, compound bias and stint costs to rank 1,046 feasible plans. It chooses HARD through lap 50 and MEDIUM through lap 71. The first stint includes the tyres already fitted. A null next_stop_lap means the plan reaches the finish without a further stop. A 409 means no plan satisfies the constraints.

We kept the Lesson 17 fixed limits, a 21-second stop, one spare per compound and at most two more stops. Lesson 18's adaptive policy had lower held-out pit-call F1 than the fixed policy. The structured option in backtest.recommend keeps the plan as tuples so the API can return named fields. Existing reports still get strings.

## 5. Run a separate probability experiment

POST /simulate replays the hypothetical Bahrain duel from lap 25 to lap 30. Try this body.

```json
{"trials": 10000, "seed": 42, "gap_ms": 1800, "ver_prob": [0.15, 0.30, 0.40, 0.15]}
```

Norris starts 1.8 seconds behind. The four probabilities describe Verstappen stopping on laps 26 through 29 and must add to one. For each possible Norris stop, ahead_pct counts how often he finishes lap 30 ahead. The largest percentage wins, with ties going to the earlier stop. mc_se_pp measures sampling uncertainty in percentage points. A fixed seed lets you repeat the draws. Change only gap_ms to 500 and compare. Requests are capped at 50,000 trials.

## 6. Check the evidence

Open [/backtest](http://127.0.0.1:8000/backtest). The endpoint reads the saved Lesson 17 and 18 reports. Lower model_mae means smaller absolute lap-time errors in seconds. Compare it with repeat_mae. The New races row pools Hungary and Monza. In tyre_limits, Held out pools Baku and Singapore. Agreement with team decisions cannot establish which alternative would have won.

Run the tests in a second terminal in this folder.

```powershell
uv run python -m unittest tests.test_api -v
uv run python -m unittest discover
```

In [test_api.py](../tests/test_api.py), TestClient runs the startup context without opening a network port. The tests check the Austrian benchmark, driver discovery, input errors, an infeasible strategy and reproducible simulations. This service is intended for local historical experiments. Keep the model and data folder together.
 

[Development journal](progress.md) · [Notebook index](../notebooks/README.md)

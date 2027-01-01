# PitWall AI · Development journal

[Upgrade journal](upgrades.md) · [Project home](../README.md) · [Notebook index](../notebooks/README.md) · [Methods and decisions](methodology.md)

Run all commands from the project root. This journal follows the order in which the experiments were built. Later lessons extend the methods and interface described earlier.

## Lesson 1 · Can tyre information improve next-lap predictions?

Start with a measurable question before choosing a pit window. The exercise uses the 2024 Bahrain Grand Prix, session 9472 from [OpenF1](https://openf1.org/docs/). No account is needed for this historical session. This is an independent educational analysis.

### 1. Read a stint

Open [report.html](../reports/report.html) in your browser for the completed experiment. To reproduce it, open the project root in PowerShell. The project uses uv with Python 3.12 and a locked environment.

~~~powershell
uv sync --frozen
uv run python -m pitwall.data.collect
~~~

If the raw files are missing, the loader fetches laps and stints. Later runs use the two JSON files under data/raw/. A stint covers consecutive laps on one tyre set. Look at car 1.

| Laps | Tyres | Laps already on set at stint start |
|---|---|---|
| 1–17 | Soft | 3 |
| 18–37 | Hard | 0 |
| 38–57 | Soft | 0 |

Read data/processed/examples.csv. At the beginning of lap 3 the soft tyres have completed 3 + (3 − 1) = 5 laps. Lap 2 took 96.296 seconds. Guessing that lap 3 will take the same time gives an absolute error of 0.457 seconds against 96.753.

**Try it yourself.** How old are the tyres at the start of lap 41? Look up car 1 in the report and expand the table to check your answer.

### 2. Build an honest comparison

~~~powershell
uv run python -m unittest
uv run python -m pitwall.analysis.baseline
uv run python -m pitwall.analysis.report
~~~

Open [report.html](../reports/report.html) again. The cards summarize all drivers. The selector changes the chart and table for one car. Green shows the actual time and orange shows the prediction with tyres.

- collect.py joins each lap to its own driver and stint. It conservatively excludes first and last laps of each stint, pit exits and missing times. Each prediction requires an eligible immediately preceding lap on that same set. This retrospective selection uses known stint boundaries. The model never receives the future end lap.
- baseline.py trains on laps 1–40 and scores laps 41–57. Each prediction can use the last observed lap, including during evaluation. Scaling and regression fit on training rows alone. Ridge regression limits how large the fitted weights can become.
- The score is mean absolute error. Subtract each prediction from the actual time, ignore the sign and average the differences. A smaller number is better.

| Method | Inputs | MAE in seconds |
|---|---|---:|
| Last lap | Repeat the previous time | 0.297 |
| Pace | Previous time and race lap | 0.318 |
| Pace + tyres | Pace inputs plus compound and age | 0.309 |

The snapshot contained 1,129 lap records and 63 stints. Filtering left 644 training rows and 298 evaluation rows. Tyre features improved the regression slightly, but repeating the last time won overall. This single race cannot establish how much time a pit stop would save. Traffic, flags and changing fuel load can all affect lap times. The results cover selected laps with known histories, not a full race forecast.

### 3. Next experiment

Add the mean of the previous three consecutive laps within a stint. Shift by one before rolling so the answer never enters the inputs. Compare all methods on the same eligible rows. Keep a different race untouched for final evaluation.

After that, estimate pit-lane losses and simulate alternative stops. For multi-lap scenarios, use simulated history after the decision point. Using later actual times would give the simulator information it could never have on the pit wall.

## Lesson 2 · Exploratory analysis

Open [Bahrain-EDA.html](../reports/Bahrain-EDA.html) for the worked lesson with embedded charts. It works offline.
For hands-on practice, open the project root in VS Code, run uv sync --frozen, then open [the EDA notebook](../notebooks/02-Bahrain-EDA.ipynb) with the Python and Jupyter extensions. Choose the .venv Python kernel and press Shift+Enter through the cells. The archive already includes the OpenF1 cache.

Alternatively, run the same analysis from PowerShell.

~~~powershell
uv run --frozen python -m pitwall.analysis.eda
~~~

Close each chart window to advance. The charts folder contains the three PNGs. Rerunning overwrites those images. The original lesson uses car 1. Try car 16 and compare.

## Lesson 3 · Feature engineering

Open [Bahrain-Features.html](../reports/Bahrain-Features.html) to study the worked example offline. To change the code, use [the features notebook](../notebooks/03-Bahrain-Features.ipynb) with the Lesson 2 kernel. The first code cell loads laps and stints. Run the cells in order.

~~~powershell
uv sync --frozen
uv run python -m pitwall.analysis.features
uv run python -m unittest -v
~~~

The script writes data/processed/features.csv and data/processed/feature_predictions.csv. The notebook includes the same functions for experimentation. To keep changes from your experiments, copy the revised functions back into features.py.

The comparison uses 529 training rows through lap 40 and 289 evaluation rows after lap 40. Only rows with three consecutive previous eligible laps in the same stint qualify. Compare methods within this experiment because Lesson 1 scored 298 laps. Mean absolute error fell from 0.2953 seconds for the previous lap to 0.2670 seconds for Ridge with all three history features. This is a one-race development result.

## Lesson 4 · What does a pit stop cost?

Run `uv run python -m pitwall.analysis.pit_loss` from the project root. Open [the chart](../reports/charts/pit_losses.png) and [the stop-by-stop results](../data/processed/pit_losses.csv).

1. Find driver 1 on lap 17. Entry and exit together took 217.750 seconds.
2. Estimate normal pace using the median of laps 14–16 (97.028 s) and the median of laps 19–21 (95.283 s). Using separate medians accounts for the change of tyres.
3. Subtract both from the pair. The estimated loss is 25.439 seconds. Lane time alone measures time inside the pit lane, while this comparison estimates the extra time relative to driving on track.
4. Repeat across drivers. We could use 42 of 43 stops. Driver 27 stopped on lap 1 without enough prior timing. The median loss was 24.26 seconds. Find driver 2 on lap 10 to see why a mean can be misleading.

Traffic, tyre warm-up and unusual delays can change this estimate. It is a retrospective benchmark. The calculation uses later laps, so keep it out of live prediction features. For a race replay, calibrate costs on earlier races or completed windows available at the decision point.

Next exercise: compare two strategies over the same remaining laps and charge each for its own stops. When both strategies have one stop left, the same fixed cost cancels out. The timing of the stop then matters through tyre pace and traffic.

## Lesson 5 · Simulate a race finish

Run `uv sync --frozen`, then open [Bahrain-Strategy.ipynb](../notebooks/05-Bahrain-Strategy.ipynb) with the project kernel. Alternatively run `uv run python -m pitwall.strategy.simulator` for the [ranking](../data/processed/strategy_ranking.csv), [lap traces](../data/processed/strategy_laps.csv) and [chart](../reports/charts/strategy.png). Run tests with `uv run python -m unittest discover`.

After lap 32, driver 1 has completed 15 laps on hards. Compare staying out with one switch to fresh softs at the end of any lap from 33 through 56. Timing windows completed by lap 32 give a median loss of 24.445 s. The default wear rates are assumptions. Staying out wins under these assumptions, but reducing soft wear to 0.08 s per lap makes lap 37 fastest. A 40-lap hard stint is allowed without a tyre-life constraint. Treat this as a teaching simulation with no traffic, safety cars, fuel correction or warm-up model.

## Lesson 6 · Learn tyre pace from Bahrain

Open [Bahrain-Tyre-Model.ipynb](../notebooks/06-Bahrain-Tyre-Model.ipynb) with the project kernel or run `uv run python -m pitwall.models.tyre_model`. Run `uv run python -m unittest discover` to test the pipeline. The script saves [coefficients](../data/processed/learned_pace.csv), [predictions](../data/processed/tyre_predictions.csv), [strategy rankings](../data/processed/learned_strategy.csv) and [pace curves](../reports/charts/tyre_model.png). Lesson 5 still runs with its original defaults.

The model estimates lap time conditional on driver, race lap, tyre age and compound. It learns on 519 eligible laps through lap 32 and scores 423 later laps. Mean absolute error in seconds falls from 0.471 to 0.362 overall, but rises from 0.469 to 0.492 for softs. Both methods fit driver and race-lap effects. These are conditional predictions using the observed future tyre choices. They do not validate alternative pit decisions.

No clean training laps cover ages 0–1. Training ages span 2–20 on hards and 2–18 on softs. Treat fresh pace and long stints as extrapolation. Driver pace, traffic, fuel and strategy confound estimates. Validate on other races before using the model to make decisions.

## Lesson 7 · Multi-race training and validation

Open [Multi-Race.ipynb](../notebooks/07-Multi-Race.ipynb) and run from top to bottom with the project kernel. Alternatively run `uv sync --frozen`, `uv run python -m pitwall.models.multi_race` and `uv run python -m unittest discover`. The download includes cached laps and stints from [OpenF1](https://openf1.org/) for the first six 2024 races. Missing snapshots download automatically. The cache is ignored by Git.

We predict the change in lap time over five laps, conditional on a proposed tyre plan. The historical evaluation supplies actual endpoint compound and age as that plan. Only endpoints with eligible dry-compound timings qualify. Stops in between are allowed. This measures pace at the endpoint and excludes the cumulative cost of a stop. Race interruptions remain in the evaluation.

Bahrain through Japan train the candidates. China selects Ridge or Huber by mean absolute error. Refit the selected method on all five races and evaluate once in Miami. The [validation scores](../data/processed/validation_mae.csv), [test summary](../data/processed/miami_summary.csv) and [forecasts](../data/processed/miami_predictions.csv) are saved separately. Overlapping windows are correlated. One test race cannot establish generalisation. Huber lost to holding the current pace in Miami. Lesson 6 simulator defaults are unchanged. Reserve another weekend for future model changes.

## Lesson 8 · Race control and safety cars

Open [Race-Control.ipynb](../notebooks/08-Race-Control.ipynb) or run `uv run python -m pitwall.data.race_control`. Run `uv run python -m unittest discover` to check the integration. The archive includes cached OpenF1 race_control messages for all six weekends. See [control intervals](../data/processed/control_periods.csv), [lap tags](../data/processed/control_laps.csv), [forecast windows](../data/processed/control_windows.csv) and [Miami errors](../data/processed/miami_control_errors.csv).

The UTC overlap rule marks even partial laps. A forecast window runs from the start of lap n through the end of lap n+5. RED takes priority over SC, VSC and sector YELLOW. Separate Boolean columns preserve overlaps. YELLOW means a sector warning existed somewhere on track. CLEAR means no tracked warning overlapped. UNKNOWN means timing was incomplete. Intervals without a closing message are capped at the last timed lap. Message timestamps are approximate.

These labels describe historical conditions. Keep future events out of live inputs. We rerun Lesson 7 unchanged, preserving all 788 Miami forecasts. Do not interpret the lower error on a selected subset as an improvement in model skill. Reserve another weekend for new model evaluation.

## Lesson 9 · Green-flag tyre pace

Open [Green-Flag.ipynb](../notebooks/09-Green-Flag.ipynb) and run the cells in order. Alternatively run `uv sync --frozen`, `uv run python -m pitwall.models.green_flag` and `uv run python -m unittest discover`. The archive includes cached Imola timing, stints and race control from OpenF1 session 9515.

We condition on uninterrupted five-lap windows on one dry set. The only forecast inputs are current compound, age and lap time. Windows overlap and future interruptions are unknown at prediction time. Net pace change includes fuel, traffic and track evolution. This model cannot estimate fresh-set offsets or pit costs. The strategy simulator remains unchanged.

Compare [China validation](../data/processed/green_validation.csv) and [training filter check](../data/processed/green_filter_check.csv) with [Imola test scores](../data/processed/imola_green_summary.csv). The quadratic Huber fit won validation but lost narrowly to repeating the current lap on Imola. No soft windows qualified at Imola. See [predictions](../data/processed/imola_green_predictions.csv), [weights](../data/processed/green_weights.csv) and [fitted curves](../reports/charts/green_curves.png). Use a new race for future model changes.

## Lesson 10 · Real race conditions

Run [Real-Conditions.ipynb](../notebooks/10-Real-Conditions.ipynb) with the project kernel. Alternatively run `uv sync --frozen`, `uv run python -m pitwall.models.conditions`, then `uv run python -m unittest discover`. The downloadable archive includes eight cached [OpenF1](https://openf1.org/) weekends and weather and interval records. Missing caches download on first use.

We forecast lap n+5 at the completion of lap n, assuming continued clear running on one tyre set. The starting age describes the set at entry to lap n. The end column describes lap n+5 and is reserved for evaluation. Weather and same-driver gap joins use the latest reading no later than the estimated finish of n. We allow 120 and 15 seconds respectively. Zero or nonnumeric gaps are treated as missing. We use recorded timestamps without modelling live feed latency. Race progress approximates fuel trend. The trailing field median includes recent timed clear laps and can include pit laps. Relative age uses prior weekends in this sample. No driver's actual fuel or physical tyre wear is measured.

[China validation](../data/processed/conditions_china.csv) adds cumulative feature groups. Each candidate uses quadratic tyre terms, median imputation, standardisation and Huber regression. Fit preprocessing on training rows only. Select on China after training on Bahrain through Japan. Refit on those five weekends plus Miami and Imola. [Barcelona results](../data/processed/conditions_scores.csv) include the preselected model and an all-feature comparison. See [per-window forecasts](../data/processed/conditions_barcelona.csv) and [training rows](../data/processed/condition_features.csv). Overlapping windows and a single held-out race limit the conclusions. This experiment leaves the simulator unchanged.

## Lesson 11 · XGBoost and walk-forward validation

Run `uv sync --frozen` and open [Walk-Forward.ipynb](../notebooks/11-Walk-Forward.ipynb) with the project kernel. The script version is `uv run python -m pitwall.models.walk_forward`. Run `uv run python -m unittest discover` for the tests. The download contains all nine sampled [OpenF1](https://openf1.org/) races, including Austrian race session 9550.

Fit fresh models as the training window grows. Compare [four validation weekends](../data/processed/race_folds.csv) with equal weight and pick one of six XGBoost configurations. Hold the Lesson 10 traffic feature set fixed, including its prior selection using China. These folds are development diagnostics. Reserve Austria for [final evaluation](../data/processed/austria_scores.csv). See [all forecasts](../data/processed/austria_predictions.csv), [normalised gain](../data/processed/xgb_gain.csv) and [the chart](../reports/charts/walk_forward.png).

The saved [JSON model](../models/pace_xgb.json) accepts the columns returned by conditions.design(rows, "Traffic") and predicts change in seconds from lap n to n+5. Add current lap time once. Results apply to uninterrupted same-set windows. The model is not a pit-stop recommendation. The simulator is unchanged.

## Lesson 12 · Pit-stop loss under race control

Run [Pit-Control.ipynb](../notebooks/12-Pit-Control.ipynb) in the project kernel or use `uv run python -m pitwall.analysis.pit_control`. Run `uv run python -m unittest discover` to test. The archive contains cached [OpenF1](https://openf1.org/docs/) pit, laps and race_control data for nine 2024 weekends.

Use the final sector of the entry lap plus the first sector of the exit lap as an approximation to the pit route. Match the closest three to five distinct drivers who stayed out within 45 seconds of the same sector start and in the same race-control mode. The time window is reconstructed from recorded lap start and sector durations. Isolated yellow, transition, red and incomplete windows are excluded. Sector overlap, safety car queues, driver pace and service delays can bias the comparison. A negative estimate is retained for audit. The estimate measures time relative to peers, not positions or stationary service time.

See [per-stop audit](../data/processed/pit_control_stops.csv), [pooled results](../data/processed/pit_control_summary.csv), [circuit medians](../data/processed/pit_control_circuits.csv), [matching sensitivity](../data/processed/pit_control_sensitivity.csv) and [chart](../reports/charts/pit_control.png). Calculate savings against the same race's green median before pooling. Only two VSC stops qualify, both in China. The scenario helper applies historical circuit-specific medians to a hypothetical stop. It cannot predict a safety car or model the queue and must not use later observations for a live decision.

## Lesson 13 · Multiple pit stops

Run [Multi-Stop.ipynb](../notebooks/13-Multi-Stop.ipynb) or `uv run python -m pitwall.strategy.multi_stop`. Check with `uv run python -m unittest discover`. See the [rankings](../data/processed/multi_stop.csv), [lap traces](../data/processed/multi_stop_laps.csv) and [chart](../reports/charts/multi_stop.png).

The search minimises total time with an exact number of stops. Each stint consumes a fresh set. Use at least two compounds, two available sets per compound and a five-lap minimum for this 57-lap exercise. The Lesson 12 Bahrain green median supplies the default 23.583 s pit cost. Pace, wear, availability and stint lengths are teaching assumptions. Full-race totals exclude traffic, fuel effects, starts, warm-up and queueing. A cheaper stop on one lap is a cost sensitivity experiment. The XGBoost five-lap predictor is separate.

State consists of laps completed, inventory and stints left. Try each feasible compound and length, then cache the fastest continuation. For L laps, C compounds and K stints, a loose upper bound is (L+1)(K+1) times the product of (sets+1) over all compounds for the number of states. Each tries at most C times L actions. Storing a representative plan adds up to K entries per state. The separate brute-force routine is for tiny examples only. Integer milliseconds preserve exact ties.

## Lesson 14 · Undercut and overcut

Open [Duel.ipynb](../notebooks/14-Duel.ipynb) in the project kernel. Alternatively run `uv run python -m pitwall.strategy.duel` and `uv run python -m unittest discover`. See [results](../data/processed/duel_results.csv), [lap accounting](../data/processed/duel_laps.csv), [response grid](../data/processed/duel_grid.csv) and [chart](../reports/charts/duel.png).

This hypothetical Bahrain exercise starts after lap 25. Norris trails Verstappen by 1.8 s on hard tyres aged 16 and 18 laps respectively. Both change once to fresh mediums under Lesson 13 pace assumptions. The historical 23.583 s cost is booked on the entry lap. Wait until both out-laps have finished before comparing gaps. A positive gap means Norris trails. Negative means he leads on simulated elapsed time. The gap does not model the mechanics of passing. The model adds optional extra service, warm-up and traffic delays. These are scenario inputs, not predictions. The grid compares fixed strategies at lap 30 without fuel, live traffic, passing constraints or future race-control changes. The XGBoost estimator remains separate.

## Lesson 15 · Monte Carlo pit timing

Open [Monte-Carlo.ipynb](../notebooks/15-Monte-Carlo.ipynb) with the project kernel or run `uv run python -m pitwall.strategy.monte_carlo`. Run `uv run python -m unittest discover` for tests. See the [summary](../data/processed/mc_summary.csv), [tactics](../data/processed/mc_tactics.csv), [conditional probabilities](../data/processed/mc_opponent.csv), [sensitivity](../data/processed/mc_sensitivity.csv) and [chart](../reports/charts/monte_carlo.png).

Each of 50,000 trials evaluates all four Norris choices in the same simulated conditions. The objective is to maximise the chance that his elapsed time is lower at lap 30 after starting 1.8 s behind on lap 25. A tie is counted separately. The 39 historical Bahrain lane times supply deviations from their own median. We add these to the 23.583 s green-flag loss. This proxy does not isolate stationary service time. Other distributions are configurable assumptions. Drivers draw independently and Verstappen does not react to Norris. Fixed costs and equal pace shocks across alternatives are intentional. The lap 26 traffic experiment changes exposure for either car stopping on that lap.

Probabilities describe simulated five-lap gaps. They omit actual passing, full-race position, adaptive opponents and safety car deployments. Monte Carlo standard errors measure sampling noise only. The old deterministic duel and XGBoost model remain unchanged.

## Lesson 16 · Hybrid strategy simulation

Open [Hybrid-Strategy.ipynb](../notebooks/16-Hybrid-Strategy.ipynb) in the project kernel or run `uv run python -m pitwall.strategy.hybrid` and `uv run python -m unittest discover`. See [ranked plans](../data/processed/hybrid_plans.csv), [lap trace](../data/processed/hybrid_trace.csv), [historical errors](../data/processed/hybrid_errors.csv) and [comparison chart](../reports/charts/hybrid.png).

The replay freezes driver 1 at Austria 2024 lap 43. Lesson 11 forecasts the same-set lap 48 change once. Interpolate that change for laps 44–47. Keep the model adjustment constant and resume assumed wear beyond lap 48 until the first stop. New sets use Lesson 13 pace differences shifted to the observed circuit pace. The example assumes one spare set per dry compound, five laps minimum on new sets, at most two more stops, 21 s per stop and a 36-lap hard limit. Earlier stints already used medium and hard. This is a mid-race exercise under continued green conditions.

The risk calculation samples one hard-tyre forecast residual per trial from earlier validation races, shared across plans. It also assumes independent stop-cost shocks (0.8 s standard deviation per stop) and one common fresh pace error per trial (0.15 s per lap standard deviation). Lowest average remaining time is the objective. Regret is the time behind the fastest feasible plan in that trial. The model was selected with these development races, so the error distribution is approximate. Actual later Austrian timing is read only to check one forecast in the notebook. No historical comparison can directly validate unobserved strategies.

## Lesson 17 · Historical backtesting

Run [Backtesting.ipynb](../notebooks/17-Backtesting.ipynb) in the project kernel or use `uv run python -m pitwall.evaluation.backtest`. Test with `uv run python -m unittest discover`. The archive includes [OpenF1](https://openf1.org/) lap, interval, race-control, stint, pit and result snapshots for Hungary 9566 and Monza 9590. Austria is a replay check. See [all checkpoints](../data/processed/backtest_decisions.csv), [race scores](../data/processed/backtest_summary.csv), [driver scores](../data/processed/backtest_drivers.csv) and [chart](../reports/charts/backtest.png).

Freeze the Lesson 11 model and Lesson 16 residuals. Use each driver's laps at 28, 23, 18, 13 and 8 laps before the scheduled finish. Require observed clear dry running away from pit entry, exit and the first two stint laps. Treat pit entry as observable by the team. The analytical expectation uses zero-mean pit and fresh-pace noise, with the earlier compound-specific average residual applied to each plan's exposure. Assume 21 s pit loss at both circuits, one spare per compound and the Lesson 16 tyre caps. Enforce two compounds across past and proposed stints.

Evaluate pace only on complete uninterrupted five-lap windows. Compare box versus stay out for the next five laps on feasible decisions with observable outcomes. Exact timing offsets are recommendation minus actual next stop only when both exist. Repeated observations of the same driver or stop are correlated. Recorded actions are comparisons, not labels for optimality. Unchosen race times cannot be observed. Keep these results as a benchmark and use fresh races after changing constraints.

## Lesson 18 · Adaptive stint lengths

Run [Tyre-Lifespan.ipynb](../notebooks/18-Tyre-Lifespan.ipynb) in the project kernel or use `uv run python -m pitwall.evaluation.lifespan` and `uv run python -m unittest discover`. The ZIP includes OpenF1 historical timing for Baku 9598 and Singapore 9606. See the [survival table](../data/processed/survival.csv), [pace bands](../data/processed/pace_bands.csv), [calibration](../data/processed/lifespan_grid.csv), [paired scores](../data/processed/lifespan_scores.csv), [coverage](../data/processed/lifespan_coverage.csv), [calls](../data/processed/lifespan_calls.csv) and [chart](../reports/charts/lifespan.png).

An event is a consecutive recorded set change. Censor the last observed stint at its recorded age. A used tyre enters the risk set only after its initial age. Races, retirements, team tactics and tyre reuse can make censoring informative. The survival estimates describe use patterns, not safe life or failure probabilities. Pace stability is conditional on remaining on the same set in clear running. The one-second threshold, minimum counts and penalty shape are teaching choices. We carry sparse tails forward. Scale zero removes the original caps without a penalty. The internal 150-lap array bound is beyond the replay horizons.

Fit curves on the eight development races. Select the smallest scale tied for highest pooled five-lap pit-call F1 on Austria, Hungary and Monza. Compare on Baku and Singapore without retuning. The 21-second pit cost and spare-set assumptions remain fixed to isolate the change. Existing simulator defaults remain unchanged. Repeated checkpoints are correlated. Team actions measure agreement and do not establish the fastest strategy.

## Lesson 19 · FastAPI backend

Follow [the step-by-step API guide](Lesson19.md). From the project root run `uv sync --frozen` and `uv run python -m uvicorn pitwall.api.main:app --reload`. Open [interactive documentation](http://127.0.0.1:8000/docs). The ZIP includes the model and historical cache required for startup.

## Lesson 20 · React and TypeScript dashboard

Follow [the frontend guide](Lesson20.md). Start FastAPI from the project root. In a second terminal open frontend, run `npm ci` and then `npm run dev`. The API returns lap history with each forecast.

## Lesson 21 · Interactive race replay

Open [the replay walkthrough](Lesson21.md). Use the Lesson 20 startup commands and select Race replay. This lesson adds GET /replay and schematic motion based on historical lap timing.

## Lesson 22 · Recorded telemetry and reconstructed circuits

Open [the telemetry guide](Lesson22.md). Use Race replay to explore five 2024 events. The lesson archive includes compressed telemetry for offline use. Source checkouts without data need the earlier race caches and the two optional preparation commands in the guide.

## Reliability audit

Read [AUDIT.md](AUDIT.md) for the fixes, test results, browser checks, known limits and verification commands. Use the full archive for an offline replay after dependency installation.

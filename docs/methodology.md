# How PitWall AI makes a decision

[Home](../README.md) · [Worked notebooks](../notebooks/README.md) · [Original experiments](progress.md)

## The question that shaped the system

At the end of lap 43 in Austria, car 1 has just set a 70.904-second lap on hard tyres. Should it continue, pit soon or run to the end? Three quantities matter here. The current set may lose pace, switching sets costs time, and the new set may recover some of that cost. One historical race records only the choice the team made.

We split the problem into a **conditional pace forecast**, a **search over feasible future stints** and a **historical comparison**. This makes it possible to test the forecast separately from assumptions about strategy. It also explains how a model can improve lap-time error while still giving poor pit calls.

## 1. Establish a baseline before modelling degradation

The [Bahrain baseline](../notebooks/01-Bahrain-Baseline.ipynb) joins laps to the driver and stint. A tyre that started a stint with three laps of prior use has age five at the start of the third lap of that stint. A reused set therefore carries its earlier age. Missing preceding laps break the feature history.

We split at lap 40 to mimic a forecast made before the end of the race. Among 298 evaluation rows, the previous time alone averaged 0.297 seconds of absolute error. Ridge regression with pace and tyre features averaged 0.309. The simplest benchmark won. That result motivated the investigation of traffic, interruptions and a longer prediction horizon.

The [exploration](../reports/Bahrain-EDA.html) uses raw timing so that pit events remain visible. The regression dataset selects interior laps and uses recorded stint endings to define retrospective eligibility. The model never receives those end laps as predictors. This selection still limits where the result applies.

## 2. Separate pace change from race disruption

We changed the prediction target to the difference in seconds between lap n and lap n+5. Absolute pace varies substantially across circuits. A within-driver difference lets us ask how much the current pace might change on the same set.

The early [Miami evaluation](../data/processed/miami_summary.csv) mixed uninterrupted running with stops and control periods. Across 788 pairs the fitted model's MAE was 4.676 s, compared with 4.600 s for repeating the current lap. A stop between the two observations could dominate the outcome. Race-control messages were therefore converted into intervals. We excluded interrupted windows and required a continuous dry-tyre stint with five additional laps of age.

This changes the scientific question. The filtered result describes pace **if** a car stays on its set in clear conditions. Fuel load, traffic and driver behaviour still influence the label. It is an imperfect proxy for tyre wear. A model trained on these windows cannot estimate the probability of a safety car or tyre failure.

## 3. Keep future information out of the input

| Decision | Reason and implementation |
|---|---|
| Use only completed timing | The field pace uses a trailing 300-second median. Driver form uses preceding laps on the same set. |
| Join sensor-like readings backwards | Match the most recent interval at or before the decision, at most 15 seconds old. Weather experiments use a 120-second limit. Missing readings stay missing for the model pipeline. |
| Scale age by historical stint length | The typical length for a compound is calculated from earlier races. It cannot depend on when the observed team eventually pitted. |
| Keep race weekends together | Adjacent lap windows share observations. Randomly splitting them across training and validation would create overly similar folds. |
| Separate replay from inference | Full-race traces and pit shortcuts serve the historical display. They never enter the forecast feature matrix. |

The [feature experiments](../data/processed/conditions_china.csv) reduced China validation error from 0.428 s with tyre terms to 0.367 s with traffic and context. Adding weather raised it to 0.500 s there. We retained the traffic feature set. Weather did slightly better in a later [Barcelona comparison](../data/processed/conditions_scores.csv), which is a reason to re-evaluate on more weekends before changing the pipeline.

## 4. Select and freeze the pace model

Four expanding folds start with Bahrain, Saudi Arabia, Australia and Japan. China is the first validation race. We add China to training and validate on Miami, then repeat for Imola and Barcelona. Each fold fits a fresh model. We compare six combinations of tree depth and estimator count using equal weight per race. This prevents a larger weekend from dominating selection.

The [fold table](../data/processed/race_folds.csv) selected depth 4 and 60 trees. XGBoost can represent interactions between age, recent form and traffic, and the comparison retains a robust linear Huber model and a last-lap baseline. The final tree uses the eight development races. Its objective is absolute error and its output is a signed change in seconds.

| Austrian pace test | Mean absolute error |
|---|---:|
| Repeat the current lap | 0.439 s |
| Huber regression | 0.378 s |
| XGBoost | 0.350 s |

The [saved evaluation](../data/processed/austria_scores.csv) covers 772 eligible windows. The later backtest uses only 41 scored Austrian windows at predetermined late-race checkpoints, so its MAE differs. Austria was subsequently used for strategy development. It cannot serve as fresh evidence for that later tuning.

## 5. Convert a forecast to a plan

For car 1 at lap 43, XGBoost returns approximately +0.07256 s. Adding the current 70.904 s gives 70.97656 s at lap 48. A positive change means a slower lap. The final API displays this raw forecast. The ranking also accounts for mean compound-specific forecast residuals estimated from earlier folds.

The [hybrid simulator](../pitwall/strategy/hybrid.py) starts from the current pace. Over the first five future laps it progressively substitutes the learned change for the corresponding linear wear term so the same drift is not counted twice. Beyond the horizon the assumed wear slope resumes. After a stop, a fresh-set pace table takes over. Predictions for a continuing hard stint do not directly predict fresh-medium performance.

The late-race search permits zero, one or two further stops, one spare set per dry compound, at least five laps on each new set and a two-compound constraint where still needed. Fixed maximum set lengths are 21 soft, 29 medium and 36 hard laps. A 21-second loss is charged once per stop. These are explicit teaching assumptions. The best of 1,046 feasible Austrian plans runs hard through 50 and medium through 71.

The earlier [whole-race optimiser](../pitwall/strategy/multi_stop.py) solves a different task. It uses dynamic programming over completed laps, remaining inventory and stints left. [Bahrain results](../data/processed/multi_stop.csv) favour two stops by 2.137 s over one under those inputs. The tests compare the search against exhaustive enumeration on small races.

## 6. Represent uncertainty honestly

The full-race Bahrain pit-loss estimate is 24.256 s. It compares the in-lap plus out-lap with nearby typical pace on each side. The original lap 32 simulator recomputes this estimate using only available timing. Later [control-period estimates](../data/processed/pit_control_summary.csv) include 263 green stops, 32 safety-car stops and only two virtual-safety-car stops. We keep that sparse evidence separate from the fixed-cost backtest.

The [Bahrain duel](../notebooks/15-Monte-Carlo.ipynb) tests four possible Norris stops against uncertain Verstappen timing, pace, wear, traffic, lane loss and warm-up. Reusing random draws across alternatives makes within-trial comparisons fairer. For the same starting gap and seed, the same trial count reproduces the same scenario. The API defaults to 10,000 trials. The offline experiment uses 50,000. Its percentages measure the chance Norris is ahead at lap 30 under these assumptions, not the chance of winning a Grand Prix.

## 7. Compare locked calls with history

Before looking at actual outcomes, lock the recommendation at 28, 23, 18, 13 and 8 laps remaining, where the car has eligible timing. An unavailable continuation is reported explicitly. Score a five-lap pace forecast only if its conditions remain observable. Score a pit call by asking whether a stop occurred in the next five laps. Timing offsets require both a proposed and a recorded stop.

In [Hungary and Monza](../data/processed/backtest_summary.csv), 123 pace windows gave MAE of 0.573 s versus 0.644 s for repeating the lap. Among 163 scored decisions the hybrid called 39 imminent stops and hit nine of the 21 that occurred. Always staying out achieved 87.1% agreement because stops are rare. Hybrid agreement was 74.2%. This is why the dashboard reports both baseline comparisons and pit-call metrics.

We also tried estimating stint survival. Used sets enter the risk set at their recorded starting age. The last observed stint is censored. A subsequent contiguous stint confirms a tyre change. The curve describes historical usage, which includes tactical decisions. [Calibration](../data/processed/lifespan_grid.csv) selected penalty scale 1.0 on Austria, Hungary and Monza. On the [Baku and Singapore comparison](../data/processed/lifespan_scores.csv), adaptive pit-call F1 was 0.118 and fixed F1 was 0.127. The uncapped exploratory version reached 0.146. With only five positive outcomes in 162 paired decisions and repeated observations per driver, those differences are weak evidence. We kept the existing fixed policy and reserved future changes for new races.

## 8. Interpret the result

The strongest evidence supports short-horizon conditional pace forecasting. Race-winning strategy is a harder claim. Real tyre inventories, fuel, weather, traffic after rejoining and competitors' responses are incompletely observed. To revisit the policy, first freeze the model and constraint set, select unseen races, and report feasible coverage, false calls and missed stops alongside pace error. Preserve the old scores for comparison.

# Phase 8 · Telemetry-enhanced race pace

[Executed notebook 30](../notebooks/30-Telemetry-Pace.ipynb) · [Journal](upgrades.md) · [Model manifest](../models/phase8/manifest.json) · [Tests](../tests/test_phase8.py)

## What the forecast means

At a driver's crossing on lap L, predict the change in seconds from that lap to L+5 conditional on staying on the same tyre set. Add the predicted change to the current time to obtain the target lap time. Positive changes mean slower laps. The outcome mixes tyre effects with fuel, traffic, weather, neutralisations and incidents. No causal estimate of tyre wear, pit timing recommendation or win probability follows from this score.

The existing dashboard and live strategy still use their original model. The new timing comparator was retrained with the same examples and tree settings as the telemetry model. It is a controlled feature comparison. The percentage improvement cannot be claimed against the production model, which uses a different population and feature schema.

## Reproduce

Use Python 3.12 and the project root. The notebook and model loading tests require only the saved reports, model files and environment. Full retraining needs all 70 local [Phase 7 packs](replay-integration.md) and the matching archived weekend files. Rebuild missing packs before training. If upstream inputs change, regenerate the Phase 7 report and review coverage. Keep the historical test results for comparison.

~~~powershell
uv sync --locked --group research
.\.venv\Scripts\python.exe -m pitwall.data.lap_sensors
.\.venv\Scripts\python.exe -m pitwall.models.phase8
.\.venv\Scripts\python.exe -m unittest tests.test_phase8
.\.venv\Scripts\python.exe scripts/check_notebooks.py 30
~~~

The [extractor](../pitwall/data/lap_sensors.py) processes one compressed session at a time. Intermediate rows and individual 2025 errors are under .pilot-cache/phase8 and stay out of Git. Cached rows have a checksum, extraction version and source fingerprint. Re-extract after changes to the algorithm or inputs. Reports and models are written atomically per file. If interrupted during publication, rerun training before using the pair. The loader checks hashes, column order, session keys and forecast horizon.

## Eligibility and features

- Match the Phase 7 inventory, session identity, UTC origin, sensor count and compressed SHA-256. Reject unordered or duplicate timestamps. Only adjacent samples wholly inside the half-open lap window contribute. Hold the earlier reading for their separation, at most 1 s. Exclude larger gaps. Do not borrow the first reading from the next lap.
- Require at least 10 readings and 90% observed lap duration. Throttle features require valid throttle for 90% of that observed time. A null pedal value is unknown. Use duration-weighted speed mean and standard deviation, time braking, time at 95% throttle or more, time at 5% throttle or less without braking, and gear changes per observed minute. Each signal also contributes its deviation from the previous two laps' mean. XY is excluded because replay coordinates are projected to a display and carry circuit-specific geometry.
- [Construct examples](../pitwall/models/sensor_features.py) from three consecutive completed laps and five subsequent laps on one stint. Exclude lap one, stint starts, pit and out-laps, unknown compounds, invalid tyre ages, laps outside 40–240 s and consecutive timing discrepancies over 1 s. A following pit out-lap also disqualifies the target in-lap. The duration and gap bounds are engineering choices. The model cannot be evaluated on discarded cases. Do not use this conditional score to compare strategies that pit within five laps.
- The shared features are lap number, age, compound indicators, lap duration, recent changes and spread, difference from a trailing five-minute field median, seconds since the previous eligible driver crossed the same lap, and recent track temperature, air temperature and rain. This crossing gap is a historical proxy, not a measured live interval. Use weather at or before the crossing, at most 180 s old. Missing weather and traffic are handled by XGBoost. The field statistic includes the current car. No driver, circuit, session, future stint end, future weather or race result is a predictor.
- Future observations enter target eligibility, scoring and descriptive subgroup assignment only. The dry-green group uses dry tyres, known dry weather at the decision, no recorded rain through the window and no overlap with the existing control parser's recognised interruptions. Unknown control is excluded. Flags can miss incidents and rolling starts. This is a retrospective subgroup and cannot be selected in advance. The other group is heterogeneous.
- [Training and inference](../pitwall/models/phase8.py) use the same timing predictors for both variants. XGBoost learns with missing values. At prediction time incomplete telemetry falls back to timing. Non-finite predictions, incompatible schemas and nonpositive predicted times fail explicitly. Call forecast with a pandas DataFrame containing TIMING fields and optionally SENSOR fields. The notebook demonstrates both modes.

## Validation and choice

The [coverage table](../reports/pace8/coverage.csv) contains 14,405 examples from 2023, 16,520 from 2024 and 16,319 from 2025. All 70 events contributed. Forty-eight examples lack at least one complete telemetry input. Train first on the 22 races in 2023 and expand by six 2024 races after each validation block. Check the latest training target precedes the earliest validation decision. Session keys are not chronological identifiers.

The [four folds](../reports/pace8/validation.csv) use histogram XGBoost, absolute error, learning rate 0.05, minimum child weight 20, seed 42 and two threads. Compare depth 3 with 100 trees and depth 5 with 160. Choose one setting using the timing model's mean race-weighted validation error so tree capacity stays equal. The deeper setting won. Timing had lower average validation error than telemetry at that setting (1.368 versus 1.409 seconds). The improvement was not consistent across seasons.

Fit on 30,925 examples through 2024, then evaluate on 2025. This season was held out of Phase 8 fitting and selection, although earlier telemetry research examined its records. The [saved models](../models/phase8/manifest.json) were subsequently refitted on all 47,244 examples. Never use those refits to reproduce a purported unseen 2025 test. Rerun the training command to reproduce the chronological evaluation.

| 2025 sample | Examples | Repeat MAE | Timing MAE | Telemetry MAE |
|---|---:|---:|---:|---:|
| All | 16,319 | 2.300 s | 1.640 s | 1.455 s |
| Dry and green | 12,108 | 0.536 s | 0.624 s | 0.560 s |
| Other | 4,211 | 7.370 s | 4.560 s | 4.028 s |

The [aggregate scores](../reports/pace8/metrics.csv) include four timing fallbacks. The 95th percentile absolute error fell from 4.772 to 4.148 s. Telemetry beat timing at [17 of 24 races](../reports/pace8/races.csv). Resampling the 24 paired race differences with replacement 10,000 times gives a mean gain of 0.246 s and a [95% percentile interval](../reports/pace8/paired.json) of 0.078–0.462 s. This treats races as exchangeable and does not resolve season shift. The race-weighted average differs from the example-weighted gain.

The initial comparison screen requires a positive lower bootstrap bound, more than 1% lower overall MAE than timing and no worse 95th percentile. The candidate passed. That screen does not decide deployment. Repeating the last time still won on average in the dry-green group. The largest miss was 74.540 s for car 6 at Qatar 2025, predicting lap 55 from lap 50. The archive marks this driver as retired. The target lap was 158.927 s following a decision lap of 84.423 s. Keep the outlier. Validate a dry-pace specialist and incident fallback on untouched events before changing live predictions.

# PitWall AI upgrade journal

[Earlier development](progress.md) · [Phase 1 notebook](../notebooks/23-Historical-Audit.ipynb) · [Report files](../reports/audit/)

## How we record upgrades

Add a dated entry for each implementation, correction or change in direction. Keep old decisions and mark replacements with a link to the newer entry. Put experiments in numbered notebooks. Store repeatable logic in the package and regression checks in tests. A plan is pending until its evidence and verification are recorded.

Use this checklist for every entry.

- **Scope** — phase, date, starting revision, affected components and intended outcome.
- **Evidence** — reproduce the problem, list input versions, assumptions and missing data.
- **Decision** — alternatives considered, choice, reason and trade-offs.
- **Implementation** — link the code, notebook, artifacts and relevant changes in behavior.
- **Verification** — commands, observed results, failed cases, fixes and outstanding risks.
- **Release** — record the commit or pull request after publication, deployment state and recovery path.
- **Next experiment** — specify what evidence would change this decision.

## 2027-01-01 · Baseline

The [baseline branch](https://github.com/Urbesh/PitWall-AI/tree/baseline-2023-2025) preserves 1b5a4ac. It includes 70 race weekends, replay, strategy, duels, backtests and the frozen pace model. The 320 px qualifying archive overflow surfaced in GitHub Actions. [e504d5a](https://github.com/Urbesh/PitWall-AI/commit/e504d5a) adjusted mobile sizing on main and passed the follow-up workflow. The Phase 1 audit uses the same race inputs as both revisions.

## 2027-01-01 · Phase 1 · Historical data and telemetry

**Status** — completed locally. No deployment, retraining or alteration of source data.

**Question** — Which races can support measured playback and which fields can support future training? Inventory all completed Grand Prix race sessions in 2023–2025. Exclude other weekend sessions and cancelled events. The data describes the local snapshot. A missing stream may still be obtainable from a provider.

### Decisions

1. **Keep records in Git.** A Jupyter notebook combines reasoning, code, tables and a chart. This journal keeps architectural and release decisions readable without an external workspace. Keep both in the same change as the feature.
2. **Freeze inputs before collection.** The [input manifest](../reports/audit/inputs.csv) fingerprints 77 source files. Normalize JSON line endings to LF for platform-independent checksums and preserve compressed bytes exactly. Fetching new data during the audit would obscure the starting point. No account, credentials or live traffic is needed.
3. **Measure continuous coverage.** File presence counts alone hide gaps. Compare each driver's timed laps against the original UTC stream origin and enforce the player thresholds. Report speed independently because throttle can be missing when speed remains valid.
4. **Retain conflicting records.** The first comparison found 20 more timed rows than replay laps. Reviewing driver timestamps located inverted lap numbers in São Paulo 2023 and Japan 2024. Flag them instead of sorting by lap number and inventing a new start time. Retain long laps for suspension and garage analysis.
5. **Separate lane duration and stationary time.** Accept lane_duration or the archived pit_duration field. Keep absent stationary times unknown. Exclude service estimates from measurement labels. A missing pit feed does not establish a zero-stop race.
6. **Defer model changes.** First compare aligned driver and lap records across sources. Training now could encode replay estimates as observations. Retain the existing model until a separate evaluation defines feature availability and time-ordered splits.

### Results and interpretation

| Season | Races | Timed laps | Telemetry files | Pit records | Positive stationary times |
|---|---:|---:|---:|---:|---:|
| 2023 | 22 | 24,361 | 0 | 693 | 0 |
| 2024 | 24 | 26,543 | 5 | 825 | 149 |
| 2025 | 24 | 26,192 | 0 | 821 | 702 |
| Total | 70 | 77,096 | 5 | 2,339 | 851 |

All 70 have outlines and nonempty result, weather, position, race-control and stint tables. Position means running order. The 1,397 driver entries include 10 marked DNS. 1,360 drivers across the field entries have timed laps. Of 77,373 lap rows, 277 lack usable timing. The 20 backward laps explain why replay presents 77,076 laps. The audit also found 627 incomplete sector rows, 172 rows without a known tyre and 135 laps over five minutes. Flags overlap.

Austria, Hungary, Italy, Azerbaijan and Singapore in 2024 have both streams for all 100 entries. Of their 5,912 timed laps, 5,531 pass location continuity, 3,741 pass speed continuity, 3,740 pass the full sensor test and 3,697 pass both location and full sensor tests. 64,335 sensor rows have missing or invalid throttle. A failed lap can contain useful segments. Passing checks does not establish physical accuracy or exact pit-box location.

The empty 2023 pit feeds are Bahrain, Saudi Arabia, Australia, Azerbaijan, Miami and Monaco. Across the remaining races 1,488 pit rows lack positive stationary times. Some visits may involve no service.

### Reproduce and inspect

From the project root with development dependencies installed, run the following.

~~~powershell
python -m pitwall.data.audit
python scripts/check_notebooks.py 23 --output reports/executed
python -m unittest discover
~~~

[Audit code](../pitwall/data/audit.py) · [Boundary and snapshot tests](../tests/test_data_audit.py) · [Race summaries](../reports/audit/races.csv) · [Driver details](../reports/audit/drivers.csv) · [Flagged laps](../reports/audit/lap_flags.csv)

The notebook executed six code cells. The documentation test initially expected exactly 22 notebooks. Extend that list to 23 while retaining validation of all outputs, links and consecutive numbering. All 126 backend tests passed including boundary equality, missing channels, backward samples, calendar coverage and repeatable reports. Refresh the CSV snapshot deliberately when inputs change. Keep the earlier manifest available in Git. To roll back, revert only the audit changes. Existing runtime modules and training files are untouched.

### Next experiments · pending

- Pilot a second source on Suzuka 2023, Melbourne 2023 and Abu Dhabi 2025. Use Austria 2024 as the measured control. Compare exact season, event, driver and lap matches, UTC offsets, gaps and pit-time disagreement before bulk downloads.
- Validate pit reconstruction against the 26 recorded stationary times in Abu Dhabi 2025. Keep estimates separate and report error and unmatched cases. Review restart chronology before accepting aligned samples.
- Review data redistribution terms and repository history before public release. The project license alone does not document external data permissions. Keep personal credentials and raw download caches out of version control.

## 2027-01-01 · Phase 2 · Four-race collection

**Scope** — start from the local Phase 1 reports and the 70-race archive. Keep this a research-only experiment. The dashboard continues to use five sensor replays. No production data, user interface, model weights or deployment settings changed.

[Notebook 24](../notebooks/24-Pilot-Collection.ipynb) · [Collection and verification](pilots.md) · [Session results](../reports/pilots/sessions.csv) · [Driver results](../reports/pilots/drivers.csv)

### Decisions and corrections

1. Use an optional research dependency group for FastF1 3.10.0. Keep the production installation free of telemetry collection dependencies. The development environment received the added packages using an inexact sync to preserve existing tools.
2. An exploratory schedule lookup used round 17 for Japan and returned Qatar. Stop that probe and use round 16. Check the calendar date, event name, year and race round before accepting timing pages. No Qatar data is part of the pilot.
3. The native timing request for Japan returned HTTP 401, and the FastF1 mirror returned HTTP 404 for timing, position and car streams at all four events. Use FastF1's Jolpica client for historical tables and OpenF1 for sensor samples. No account secrets are needed. Do not treat agreement as independent ground truth.
4. Melbourne timing requests hit a provider rate limit. Slow down, retry the same page after a pause and reuse the local cache. Check the page totals and reject duplicate driver/lap keys. Preserve race numbers, including substitutions, using each race's own results.
5. Cache 92 bounded OpenF1 windows. Validate schema, driver identifiers, UTC ranges and session keys before atomic replacement. Keep conflicting samples out of the dataset by failing on conflicting duplicates. Count off-roster records and invalid locations. Normalize brake, preserve unknown throttle and keep raw inputs locally for review.
6. Keep one compressed JSON bundle per race for a direct comparison with Phase 1 and a short path to a reproducible offline rebuild. A columnar store remains a future scaling option. Input fingerprints identify the exact provider snapshots. Preserve per-source values in an outer join. Keep raw bundles and per-lap and per-visit exports out of Git. Share aggregate counts and the executed notebook.
7. Do not fill missing UTC starts from durations. Do not manufacture Melbourne stationary labels from its 65 newly located lane records. Exclude garage-length visits from the service estimator. Compare continuous coverage using the earlier thresholds to avoid moving the goalposts.
8. The initial estimator rejected any pit window with a gap over 650 ms. It matched 12 of 26 labelled Abu Dhabi visits at 145.1 ms mean absolute error. Rejecting only runs that span a gap allows a fully observed stop after an approach gap. This increased comparisons to 23 of 26 at 258.3 ms mean absolute error. The subsets differ. We chose the latter for exploratory coverage, retaining missing values and keeping estimates out of training. Abu Dhabi is now a development example and cannot serve as an untouched final validation race.

### Evidence

| Race | Shared lap durations | Extra Jolpica durations | Full laps before | Full laps after | Lane visits |
|---|---:|---:|---:|---:|---:|
| Japan 2023 | 879 | 1 | 0 | 269 | 43 |
| Australia 2023 | 993 | 2 | 0 | 329 | 65 |
| Abu Dhabi 2025 | 1,156 | 0 | 0 | 421 | 27 |
| Austria 2024 | 1,404 | 1 | 924 | 924 | 45 |

All 80 driver entries have both types of samples. We retained 1,973,593 locations and 1,964,000 sensor rows including padding. Of 4,432 timed laps, 3,912 meet the XY threshold, 2,003 meet speed continuity, and 1,943 meet both XY and complete sensor requirements. The latter increased from 20.8% to 43.8% in the research dataset only.

The shared lap times have median absolute difference 0 ms and maximum 714 ms. Of 180 visits, 115 have a lane duration from both sources, with median difference 36 ms and maximum 99 ms. The long Pérez garage stay differs by 13 ms. No service label is inferred for that visit.

The Abu Dhabi paired estimates have median absolute error 140 ms and maximum 1,420 ms. Missing comparisons are car 16 lap 39, car 43 lap 15 and car 44 lap 8. Inspect them before changing the estimator. Avoid interpreting a stationary interval as a guaranteed tyre change.

### Release and next decision

Keep the pilots separate until another labelled race verifies stop detection. First investigate sensor outages, the longest lap-time disagreement and three missing Abu Dhabi comparisons. Compare wider collection against the same thresholds and record storage costs before considering a rollout. Reuse the original 70-race pipeline if the pilot is unavailable. No push or deployment is part of Phase 2.
### Phase 2 verification

- The installed dependency set passed uv pip check and the lockfile passed uv lock --check.
- Re-executed notebooks 23 and 24 with the repository checker. All 135 Python tests and 8 frontend unit tests passed. The strategy suite still classified 18 of 419 checkpoints as infeasible.
- The pilot verifier checked all 92 telemetry windows through the stored input fingerprints, 80 driver streams for each channel family, sample ordering and shape, and the Suzuka garage case. All 387,080 existing Austrian car readings matched the same UTC millisecond and all five common sensor values exactly.
- A second offline build produced identical SHA-256 values for the four bundles and four CSV files. The source downloads were not repeated. Pilot tests cover incorrect race mapping, key collisions, naive time, missing fields, duplicate page risks, retry, damaged cache repair, detector gaps and report totals.
- The new data is local. No UI integration or live-feed validation was performed. The public mirror returned no usable native FastF1 telemetry during this run.

## 2027-01-01 · Phase 3 · Telemetry gaps, cleaning and reconstruction

**Scope** — use the four frozen Phase 2 bundles and 4,432 timed laps. [Notebook 25](../notebooks/25-Telemetry-Gaps.ipynb) contains the comparison chart and executable analysis. The [runbook](gaps.md) records the rules, assumptions, limits and commands. The [manifest](../reports/gaps/manifest.csv) identifies each input and output.

### Decisions

1. Preserve the originals. Store cleaned readings and interval decisions separately under the ignored pilot cache. Atomic replacement and SHA-256 checks support reruns without modifying Phase 2 or silently replacing measured samples with estimates.
2. Audit channel validity before filling gaps. Flag 36 out-of-range gears (9 Melbourne, 27 Austria) as unknown. Keep 197,873 missing throttle readings unknown. Range checks are pilot assumptions. An implausible gear is insufficient evidence of the true gear. Keep both location and sensor clocks independent.
3. Keep the established 1,200 ms XY and 1,000 ms sensor continuity tests. Inspect gaps up to 1,500 ms for possible reconstruction. This narrowly targets short dropouts without relaxing what qualifies as a continuous lap. The longest XY gap was 39.24 s in Melbourne. All 41 spans above the ceiling stayed unresolved.
4. Use bounded linear interpolation with measured samples on both sides. Compared with holding the last value it represents motion and permits direct error measurement. A fitted model would introduce additional training assumptions before validating data quality. Do not interpolate categorical state, throttle, RPM or Z. Do not invent observations around pits, garage stays, interruptions, braking or unsupported turns. See the runbook for the exact exclusions and their limitations.
5. Compare a deterministic sample of masked blocks to the original feed. Score the same points for the last-value reference. Treat the results as development evidence. Do not tune against these races and report them as unseen evaluation.
6. Report two denominators explicitly. Location plus speed indicates how much motion can be reconstructed. Full sensors retain the stricter Phase 2 channel requirements. An estimated speed adds no gear or throttle evidence.
7. Keep this analysis offline. The method sees later observations. No estimates enter training, predictions, live timing, production replay or the original coverage reports. No deployment or push. To roll back the experiment, stop using the Phase 3 artifacts and read the Phase 2 bundles.

### Evidence and release decision

| Race | Timed laps | XY + speed before | XY + speed after | Full before | Full after |
|---|---:|---:|---:|---:|---:|
| Japan 2023 | 879 | 269 | 362 | 269 | 269 |
| Australia 2023 | 993 | 334 | 439 | 329 | 329 |
| Abu Dhabi 2025 | 1,156 | 435 | 576 | 421 | 438 |
| Austria 2024 | 1,404 | 924 | 990 | 924 | 924 |
| Total | 4,432 | 1,962 | 2,367 | 1,943 | 1,960 |

The [gap decisions](../reports/gaps/reasons.csv) accepted 240 of 690 XY gaps and 881 of 5,220 speed gaps. The remaining 4,789 retain an exclusion reason. Counts include padding, and several intervals can affect the same lap. A new continuity pass is an estimate-assisted lap.

The [masked experiment](../reports/gaps/validation.csv) covered 62,221 speed and 136,562 position points. Mean absolute speed error was 1.46 km/h versus 3.70 for holding the last reading. Mean XY distance error was 35.30 provider units versus 446.48. The worst errors reached 17.86 km/h and 464.27 units. Inspection found uneven motion even on apparently straight segments, including a brief reversal in Melbourne. Direction tests cannot guarantee a correct path between endpoints.

**Next decision** — verify on a race outside the original four before any rollout. Investigate throttle nulls and synchronized outages by source. Avoid using the 405 extra motion laps as evidence of equally complete ML features. The strict metric gained only 17 laps.

### Verification

All 145 Python tests and eight frontend unit tests passed. The 419 strategy checkpoints retained 18 infeasible scenarios. The [new regression tests](../tests/test_gaps.py) include 10,000 seeded cases, invalid numbers and timestamps, conflicting duplicates, exact cutoffs, weak support, hidden braking, unsupported turns, red flags, pit laps, overlapping laps and garage-length interruptions. Static checks passed on the three new Python files.

The separate verifier matched each source and output digest and checked all 5,910 intervals for completeness, timing and estimate consistency. Rebuilding produced eight byte-identical artifacts. The executed notebook ran again in a temporary directory with only the summary tables and supporting code. No full race cache or network request was needed for that notebook. No live weekend, production deployment or additional race was tested.

## 2027-01-01 · Phase 4 · Independent race validation and scalable collection

**Scope** — keep the [Phase 3 experiment](gaps.md) fixed, evaluate new race sessions and build a resumable local store. [Notebook 26](../notebooks/26-Independent-Validation.ipynb) reproduces the analysis from aggregate reports. The [collection guide](validation.md) records commands, schemas, recovery and limits.

### Decisions

1. Freeze the gap source hash before acquisition. Choose Monaco, Britain, Belgium and Italy from 2025 to exercise different layouts and compare against recorded stationary times. Avoid the 2024 Monza sensor replay. These sessions are outside the development pilot but use the same providers. No retraining or model evaluation occurred.
2. Derive round numbers by sorting completed Grand Prix races inside each season. Keep full event identity checks on timing pages. Exclude cancelled events. Retain the original four pilot keys for earlier analyses. Use explicit session selections for future downloads and default to offline execution.
3. Reuse the FastF1/Jolpica race tables and OpenF1 time-window pipeline. Fetch only 80 new ten-minute-or-shorter channel windows across the four evaluation sessions. Keep missing times unknown and separate lane transit, service labels and estimates.
4. Convert all 70 local timing sessions and the eight available research streams to partitioned Parquet. Choose PyArrow in the optional research group for typed columns, compression and selective reads. Keep exact UTC keys and distinct tables for decisions. Preserve mixed lap-count and time gaps as text. Retain the old caches to recover from schema mistakes. No new public storage or paid infrastructure.
5. Stage and validate each generation before switching a single pointer. Keep previous generations available at a storage cost. Check source and output digests, use session checkpoints and isolate failures. Do not publish new aggregate results from a failed batch. Keep the local cache ignored. The CI test step now installs the research dependencies to exercise the Parquet tests. Production dependencies are unchanged.
6. Use point-weighted masked errors and report circuit-specific results, missed stops and worst cases. Preserve the failed Monaco stop instead of changing the detector during evaluation. Never equate reconstructed speed with a complete sensor vector.

### Results

| 2025 race | Timed laps | Motion before → after | Full before → after | Paired stops / labels |
|---|---:|---:|---:|---:|
| Monaco | 1,423 | 548 → 593 | 548 → 555 | 35 / 39 |
| Britain | 822 | 302 → 369 | 294 → 295 | 26 / 28 |
| Belgium | 879 | 259 → 397 | 257 → 277 | 25 / 26 |
| Italy | 974 | 364 → 514 | 363 → 378 | 15 / 19 |
| Total | 4,098 | 1,473 → 1,873 | 1,462 → 1,505 | 101 / 112 |

The new sessions cover 80 driver entries, 1,742,280 locations and 1,701,840 car readings. The frozen rule accepted 833 of 4,500 speed gaps and 310 of 740 XY gaps. On 60,917 masked speed points, mean absolute error was 1.29 km/h versus 3.39 for holding the last value. On 140,291 masked XY points, mean distance error was 34.64 versus 432.25 provider units. Both measures improved on each circuit. Hidden-point performance describes eligible blocks, not the true path during an outage.

The 101 paired pit estimates had 0.596 s mean absolute error. Eleven recorded stops were unmatched. Monaco car 87 on lap 1 recorded 28.5 s, while the estimator found only 4.72 s. A 920 ms zero-to-zero sample gap interrupted the stop under the 650 ms cutoff. This is a material failure even though the median Monaco error was only 140 ms. Belgium also had a 4.779 s error.

**Decision** — retain motion reconstruction for offline research, keep service estimates out of training and production, and test a detector that can abstain on fragmented stops. Use new races for confirmation. Do not change the original comparison after inspecting the holdout. The next collection batch can run by explicit session key. Keep the remaining 62 race telemetry downloads pending.

**Release** — local changes only. The existing application uses its original data. To roll back the research path, stop consuming the local Parquet generations and return to the prior bundles. No push, deployment or repository visibility change.

### Verification

- Read back 560 archive tables and 40 telemetry tables across 70 archive and eight telemetry partitions. Verified hashes, row counts and schemas. A driver-filtered read of Monaco returned 23,783 car samples for number 87.
- Offline resume reused four checkpoints. A second analysis and archive inventory produced three byte-identical CSV reports. The [storage tests](../tests/test_phase4.py) simulate interrupted writes, modified bytes, truncated metadata, unsafe paths, malformed streams, empty tables, changed inputs, invalid session lists, split contamination, partial results and an isolated disk-full failure. The disk-full message is a test fixture.
- Executed notebook 26. All 155 Python tests and eight frontend tests passed. Dependency, lockfile, lint, frontend compilation and local browser checks passed. The existing replay exercised 1,628,716 checks over 77,076 laps. The local 48-request overload test exercised rejection and recovery. These tests do not certify a live race, hosted deployment or concurrent writers. GitHub Actions and Docker were not run for these local changes.

## 2027-01-01 · Phase 5 · Advanced pit-stop reconstruction and telemetry reliability

[Executed notebook 27](../notebooks/27-Pit-Reliability.ipynb) · [Rules, thresholds and reproduction](stops.md) · [Tests](../tests/test_phase5.py)

### Decisions and evidence

- Reclassified the eight previously studied races as development data. Reserved Bahrain, Spain and Canada 2025 before evaluation. Collected and verified three new local telemetry partitions with Phase 4. The timing archive remains 70 races. Eleven now have detailed telemetry in this study.
- The previous longest stationary run broke at short gaps. Monaco car 87 lap 1 had a 920 ms interruption. The estimate changed from 4.72 to 28.56 seconds against 28.50 recorded. A 14 km/h spike in Belgium remained ambiguous. Protect against merging separate stops by limiting both gap filling and spike removal.
- Require race control evidence for penalty annotations. Monaco car 63 lap 53 matched a served drive-through. Japan car 11 lap 13 remains a possible garage visit. All 65 Melbourne visits lack a usable OpenF1 window. Keep them in the denominator for visits and omit unsupported estimates.
- Locked the detector source before scoring. Across 478 visits, 300 informed development and 178 were held out. Mean absolute error on 103 shared test stops fell from 219 to 138 ms. Label coverage dropped from 91.3% to 85.8%. Retain the baseline and publish both denominators. The [decision counts](../reports/stops/decisions.csv) include label availability so moving-only conflicts remain visible.
- Keep this offline. The Spain lap 8 miss and the development error of 1.18 seconds on a high-grade trace prevent treating sampling quality as certainty. Next investigate independent pit clocks, queues and conflicting labels with newly reserved sessions. No change to replay, training, hosted services or repository visibility.

### Verification

- Repeated the offline run and compared SHA-256 of all three aggregate reports and the private visit table. All four matched byte for byte. Executed notebook 27 using aggregate CSVs.
- All 164 Python tests passed, including 10,000 seeded synthetic traces. Cases cover extreme speeds, non-finite values, clock order, boundary gaps, fragmented traces, red flags, missing labels, ambiguous penalties and isolation of recorded durations. The disk-full diagnostic comes from the Phase 4 fault test.
- Eight frontend tests, production compilation, lint of the new Python files and local browser verification passed. Replay regression covered 1,628,716 checks over 77,076 laps. The local overload probe sent 48 requests with 16 clients. These exercise the existing app independently of the offline detector. No live event, Docker build or GitHub Actions run was used for Phase 5.

## 2027-01-01 · Phase 6 · Cross-source pit timing and progressive telemetry coverage

[Notebook 28](../notebooks/28-Pit-Clocks.ipynb) · [Rules and reproduction](synchronization.md) · [Tests](../tests/test_phase6.py)

### Decisions

- Investigated Spain car 22 lap 8 first. A likely problem was the original window placement. We kept the Phase 5 detector frozen and changed the window inputs only. Chose Jolpica entry times because the prior extracts did not keep this field. Converted event-local clocks to UTC with midnight handling. Used the next pit out-lap as a constraint and preserved the unmodified visit and both scores.
- Preselected Austria, Hungary and the Netherlands 2025. The Austrian feed contained an empty duration for car 22 on lap 30. Amended missing-field handling after examining this input, before telemetry scoring. The initial alignment hash began 7e10f963 and the revised hash begins 9b7ecf13. The thresholds stayed fixed. With no second duration we retained the existing clock as open_only.
- The first archive pass rejected Las Vegas 2024. The provider supplied November 23 in local time while the UTC start was November 24. Added an explicit event-local day check with matching race name, year and round. Retried using already validated pages. Added tests for a wrong race, wrong day, repeated pagination, rate limiting, corrupt caches and incomplete telemetry.
- Added Bahrain 2023 and 2024 to compare seasons. Added Japan 2025 after the clock scan flagged car 81 on lap 20. This targeted follow-up is separate from the preselected evaluation. Shifting the proposed exit back 11.469 s left the same 2.240 s estimate against a 2.100 s label. Matching stationary times cannot validate the lane boundary.
- Store raw feeds, individual decisions and resumable evaluation checkpoints in the ignored cache. Publish only aggregate counts and error sums. Separate the 70-session timing audit from detailed sensor availability. Require new evidence before changing the runtime detector or training labels.

### Final evidence and decision

- Across 70 sessions, 2,558 driver-lap visits yielded 2,329 agreements, 173 reconstructed windows, three proposed shifts, two OpenF1-only fallbacks and 51 unresolved cases. Of the unresolved cases, 46 were in Melbourne. A proposed window is distinct from a measured stop.
- Processed complete sensor downloads for 18 races. The remaining 52 have timing comparisons only. After the scan, we also collected Mexico City 2025. On lap 47 car 81 had a proposed exit 45.030 seconds earlier. The recovered 2,100 ms matched the recorded value. Spain recovered car 22 with 361 ms error. Japan retained the same measurement. These three cases cover every proposed shift in this archive.
- Estimates increased from 486 to 544. Sixty additions were unlabelled early-2023 estimates, 47 in Bahrain and 13 in Melbourne. Two labelled estimates were recovered and four previously scored estimates were withheld (Spain cars 5 and 16, Britain 22 and Abu Dhabi 23). Labelled coverage therefore fell from 354 to 352 out of 409. Mean absolute error across 350 shared stops stayed at 144.36 ms. Keep original recorded durations authoritative and keep the new windows in research pending better handling of modest clock disagreements.
- Verified all 478 previous Phase 5 decisions against the baseline pass. Replacing every archived stationary label in memory left all 2,558 clock decisions unchanged. Repeated offline evaluation reproduced both CSV files byte for byte. Executed notebook 28 with the final 18-race coverage. The full suite passed 176 Python tests, including 10,000 randomized time conversions and the earlier randomized telemetry checks. The simulated disk-full output is intentional. Eight frontend tests, the production build, new-file lint and local browser verification passed, including 1,628,716 replay checks over 77,076 laps and the 48-request overload probe. No Docker, hosted deployment or live race was tested.

## 2027-01-01 · Phase 7 · Full telemetry collection and replay integration

[Executed notebook 29](../notebooks/29-Replay-Integration.ipynb) · [Runbook and design](replay-integration.md) · [Stream inventory](../reports/replay/sessions.csv) · [Visit audit](../reports/replay/motion.csv)

### Decisions in order

1. Kept the 18 previous sensor sessions as inputs and left the Phase 6 coverage report unchanged. Reused the completed Grand Prix calendar and its UTC clock anchors. The new sensor collector skips present windows, batches at most 30 minutes and retries smaller windows if a group fails. Its four workers share one rate limit. This avoids repeated full-race downloads and preserves the prior ten-minute cache format.
2. Built each complete race independently. Validate all windows, normalize to the first timed lap, select a dense flying lap and apply a common map transform. Separate raw streams, application assets and small public reports. Store replay payloads and their checksummed manifests locally. The full archive is intentionally excluded from Git. The existing five bundled assets remain the fallback.
3. Added a separate strategy_model flag. The old sensors flag selected both playback and model controls. Using it alone would incorrectly offer model checkpoints when only an archive backtest exists. The selector now reads the local sensor inventory while the five original models retain their existing controls.
4. Reuse the frozen Phase 5 and 6 rules with recorded stationary duration taking precedence. A supported stop supplies a centre, without changing the completed lap boundaries. Require high or medium sampling support, three near-zero readings, room on each side of the hold and at most 1 s disagreement with a recorded duration. Preserve earlier approximations if evidence is insufficient. Keep garages and red flags separate.
5. Render entry and exit transit independently. Anchor supported stationary markers to a single sample time, including when seeking backwards. Stop interpolating during location gaps beyond 1.2 s. Fall back to timing with a dashed ring. Do not invent speed or pedal values across gaps. Reject invalid visit order and isolate damaged car traces. Keep earlier three-season reports available alongside sensor playback.
6. A Windows sharing error blocked replacement of the Austria pack during the first build. Added bounded replacement retries, separate temporary files and a test that the previous destination survives persistent failure. Rebuilt Austria successfully. A test interception for damaged telemetry persisted after its scenario and blocked the Bahrain check. Removed the interception at the end of the scenario and retested genuine sensor loading. An invalid-window test also caught absent client-side validation. Added explicit bounds and ordering checks before rendering.
7. Run the same engine over all lap and pit boundaries in addition to browser navigation. Check Chrome stop markers in Spain, Japan and Mexico City 2025. Their measured holds take precedence over inferred timing. Retain the Pérez garage, return and retirement regression. Use the strict all-sensor mode for this installation and the standard browser suite for a fresh checkout.

### Results and verification

- Collected 1,082 missing channel windows for 52 races, giving 1,460 windows for all 70. Of 398 initial groups, three larger requests returned 422 (Abu Dhabi 2024 and Emilia-Romagna 2025) and a Qatar 2025 request timed out. All twelve affected ten-minute slices succeeded individually. No missing windows remained. The first following builder retained the earlier Austria lock failure in its exit status. We rebuilt that session, removed its duplicate temporary file after comparing hashes, then reran the complete builder. All 70 cached input and output checks passed. Isolated fresh rebuilds for Bahrain 2023, Abu Dhabi 2024 and Spain 2025 matched the existing compressed file hashes and counts.
- Generated 515,681,894 compressed payload bytes. All 1,360 driver-session traces contain both channels. The five original telemetry origins matched at millisecond precision. The TypeScript consumer validated 31,044,592 projected positions and 30,418,681 sensor readings through the API. Coverage does not guarantee continuous observations or correct physical positions.
- The clock union contains 2,558 visits. Of 1,928 candidate stop cues, 1,914 fit the actual playback timeline and were applied, including 129 recovered windows and three shifted exits. The replay includes 2,532 visits overall. Of those, 712 use measured durations with speed-supported arrivals, 1,202 use inferred durations with supported arrivals, 131 use timing-only durations, 271 use the generic estimate, 81 are transit without a hold and 135 are extended pauses. Keep generic timing explicitly estimated.
- Updated the missing-file test to hide both the generated and bundled paths following the API refactor. All 188 Python and 11 frontend tests passed. The frontend compiled and notebook 29 executed. The strict local release run passed 1,628,724 checks over 77,076 laps and all 70 responses. It also passed the 48-request overload and recovery check. A separate Chrome run with the generated directory hidden passed using just the five bundled packs. The disk-full, rate-limit and unavailable-strategy messages in the tests are deliberate scenarios.
- New Python modules passed Ruff. A broader style scan still reports import order and dictionary style in existing files. The project-wide fatal syntax and undefined-name checks passed. These local checks did not exercise Docker, GitHub Actions, Render or a live race. The next data-quality priority is reducing generic holds without misclassifying drive-throughs or queues.

## 2027-01-01 to 2027-01-02 · Phase 8 · Telemetry-enhanced pace models

[Executed notebook 30](../notebooks/30-Telemetry-Pace.ipynb) · [Method, thresholds and failure analysis](telemetry-model.md) · [Test suite](../tests/test_phase8.py) · [Fit manifest](../models/phase8/manifest.json)

### Decisions and evidence

- Kept the five-lap conditional target to match the forecasting horizon used by PitWall. Included all 70 races and both dry and wet compounds. Used a separate dry-green analysis to expose differences between race conditions. Timing alone cannot establish causal tyre degradation.
- Checked all replay hashes and lap origins before building duration-weighted sensor features. Used completed observations, a 1 s maximum sampling gap, 90% coverage and throttle availability checks. Chose six signals plus their changes, avoiding projected map coordinates. Missing complete telemetry triggers timing fallback. Excluded pit laps, discontinuous history and targets immediately before known out-laps. The final eligibility rules gave 47,244 examples.
- Split by calendar date, starting with 2023 and four expanding six-race validation blocks in 2024. Chose depth 5 and 160 trees from timing-only validation for both models. Held all 2025 races out of fitting during comparison. Used error in seconds, equal-race differences and a paired race bootstrap to avoid treating overlapping lap windows as independent evidence.
- The 2025 comparison improved overall MAE by 11.3% against the retrained timing comparator. It won 17 races and passed the initial comparison screen. Four examples used fallback. Retained the Qatar retirement outlier. The dry-green group favoured repeating the current lap, and telemetry did not win consistently in 2024 validation. Keep both new full-data fits as offline candidates. Existing production model SHA-256 stayed 57d2a80f5c9e6325dd43bc226eed13c6d27df7b4eab764c56f5a56cceb08dc99. No dashboard switch, deployment or training on live credentials.
- Repeated sensor extraction reproduced the summaries for all 70 races. A repeated training run reproduced nine outputs byte for byte, including the local paired errors. Both reloaded refits matched in-memory predictions exactly on the full dataset. The notebook demonstrated fallback with one missing sensor input. Time-shift tests covered 10,000 seeded traces. Tests also changed future inputs, corrupted weights and schemas, injected invalid sensor values, removed laps and attempted overlapping splits.
- All 199 Python tests and 11 frontend tests passed. The disk-full and simulated rate-limit diagnostics are expected test cases. New-file lint, frontend compilation and the strict local Chrome and API release checks passed with 61,463,273 telemetry samples, 77,076 laps and 1,628,724 motion checks. Docker, hosted deployment and live race behaviour were not evaluated.

## First-visit dashboard walkthrough

- A 15-step modal tour highlights working dashboard panels in order. It introduces tyre changes and lap timing before interpreting the pace forecast, replay sensors, duel odds, historical errors, and weekend estimates. Visitors advance at their own pace with Previous and Next.
- The preview uses session 9550 and the recorded Austria weekend demo. Reopening the tour keeps the original view mounted so changing tour steps does not reset race or driver selections. The walkthrough uses a saved 10,000-trial duel from the simulator (4 versus 1, 1,800 ms behind, seed 42). A live simulation during the first test consumed a request and triggered throttling on a later duel. Reusing that result keeps the full simulation allowance available to the visitor.
- Skip, Finish, and Escape set a local browser preference named `pitwall.guide.v1`. The Tour button reopens the guide. If storage is disabled, the walkthrough can appear again after a reload. If a chart cannot load, the explanation and navigation still work.
- Browser coverage includes desktop and phone spotlight placement on every step, backtracking, completion, dismissal, reopening, race selection, no simulation submissions, and missing data with blocked storage. Run the frontend production build followed by `python scripts/verify_release.py --browser` to repeat the checks.

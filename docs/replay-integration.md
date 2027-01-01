# Phase 7 · Full historical telemetry and replay

[Notebook 29](../notebooks/29-Replay-Integration.ipynb) · [Decision journal](upgrades.md) · [Streams](../reports/replay/sessions.csv) · [Pit visits](../reports/replay/motion.csv)

## Use the local build

Start from the [dashboard instructions](../README.md). Restart the backend after a code update and reload the dashboard after generating new assets. Choose Race replay, then a season, race and driver. The selector reports Sensor replay when the server has a usable file. Pick a pit shortcut to pause at entry at 1×. Try Spain 2025, TSU, lap 8. Watch for the 2.30 s recorded stop and an aligned clock label.

A dashed ring marks a timing-based position. OpenF1 coordinates are approximate. A stationary marker during an evidence-backed hold uses one position from its midpoint to avoid jitter. Speed and pedal readings remain samples from the displayed time. They can disagree briefly with the inferred stop boundary. A blank instrument means no usable recent sample. The schematic pit lane and placeholder stops remain estimates.

Sensor replay and ML strategy coverage are separate. Five original model sessions retain the strategy controls. The other 65 use historical strategy reports, including their checkpoint calls. No live-feed credentials or model retraining are required.

## Recreate from a fresh checkout

Use Python 3.12, uv, Node and npm. Run these commands from the project root in PowerShell. The first collection is network and disk intensive. Keep a single collector and one builder. The [historical data source](https://openf1.org/) and [Jolpica](https://github.com/jolpica/jolpica-f1) may change. A refreshed feed can produce different counts.

~~~powershell
uv sync --locked --group research
npm.cmd --prefix frontend ci
.\.venv\Scripts\python.exe -m pitwall.data.pit_clocks
.\.venv\Scripts\python.exe -m pitwall.data.collect_sensors
.\.venv\Scripts\python.exe -m pitwall.data.phase7
.\.venv\Scripts\python.exe -m pitwall.data.check_replay
~~~

The [collector](../pitwall/data/collect_sensors.py) reuses all intact Phase 2 windows. A batch contains at most three adjacent ten-minute windows of the same channel. It validates session identity, timestamps, fields and nonempty slices before writing. The boundaries are half-open, including the first timestamp and excluding the next window start. Four workers share one limiter spaced by 2.1 seconds. Rate-limit responses delay subsequent requests. Failed groups retry in individual windows. Existing files are skipped by default. Use --verify to decode and check them before reuse.

The [builder](../pitwall/data/phase7.py) can run with --follow in a second shell while collection runs, polling for complete sessions for up to an hour. Run it again without --follow after collection. For a targeted recovery use --sessions 9550 --rebuild, then run the complete command to refresh the aggregate report. Rerun after any temporary lock or disk error. A read-only destination must be fixed first. Partial files do not count as completed outputs. Each file is replaced atomically. The pair of files is validated together before the API will serve it. The builder checks source hashes and the format version when resuming. Use --rebuild when changing generation logic.

## How a replay is made

1. Keep the original 70 weekend records and the Phase 6 timing audit intact. Verify the two frozen research algorithms. Reject conflicting duplicate samples. Drop off-roster channels, invalid positions and incomplete instrument samples. Out-of-range throttle is unknown. Validate speed, brake, gear and RPM before packaging.
2. Set elapsed time zero at the earliest timed lap. Timestamps in both streams use the same reference. Select a dense non-pit reference lap with no gap over 1.2 seconds and a near-closed loop. Project the lap and every car with the same rotation, translation and scale. Only positions in the display bounds enter the replay. Do not interpolate through a long outage.
3. [Pit timing](../pitwall/api/motion.py) keeps completed lap crossings and rejects overlapping visits. Accept only high or medium sampling grades with at least three near-zero readings. Require the stop to fit inside the lane. Reject a stationary estimate that misses a recorded duration by more than a second. Use the centre of the first and last near-zero samples. A recorded duration overrides the inferred one. A recovered or realigned window must also fit the neighbouring completed laps and cross the timing line. Otherwise preserve the existing timing fallback. Phase 6 results describe source visits and include visits outside playable laps. Replay counts can differ.
4. The [replay engine](../frontend/src/replay/engine.ts) handles arrival and departure separately. The hold includes arrival and excludes departure. For a missing service time without sufficient evidence the earlier 2.5 s tyre-change heuristic remains labelled as estimated. Red flags and garage stays retain separate treatment. A stationary period alone cannot identify service, queueing or a penalty.
5. The [API](../pitwall/api/sensors.py) checks session, size, payload digest, cue digest and timing constraints. File metadata invalidates cached checks after replacements. The browser validates each car trace independently, interpolates positions only across gaps up to 1,200 ms and blanks readings after 1,000 ms. Missing or rejected files fall back to the five bundled sensor packs or lap timing. A missing driver trace keeps the timing marker. The API sends one compressed race at a time.

## Verify the installation

~~~powershell
.\.venv\Scripts\python.exe -m unittest discover
npm.cmd --prefix frontend test
npm.cmd --prefix frontend run build
.\.venv\Scripts\python.exe scripts/verify_release.py --browser --all-sensors
.\.venv\Scripts\python.exe scripts/check_notebooks.py 29
~~~

Chrome is required for the browser checks. The strict option requires all 70 local sensor packs. Normal --browser checks also support the five-file distribution. [Backend edge cases](../tests/test_phase7.py) cover broken files, busy destinations, midnight splits, missing channels, out-of-bounds readings and stop evidence. [Frontend tests](../frontend/tests/telemetry.test.mjs) check scrubbing, stale samples, malformed visits and asymmetric holds. [The release audit](../frontend/tests/archive-motion.mjs) reads the real API and checks every circuit with the same TypeScript functions used in playback.

## Storage and deployment

Raw sensor windows, clock files and generated replay files are ignored under .pilot-cache. The compact CSVs contain one row per race. A fresh clone or a default Docker build will have the five bundled packs. To provide all sessions to another instance, reproduce the cache there or supply the validated replay directory at .pilot-cache/replay under the app root. Keep this directory read-only for serving. Review provider redistribution terms, storage and traffic before public distribution. The dashboard downloads and decodes a whole race when selected. Slow connections and memory-constrained browsers may fall back to timing or struggle with long sessions. No Render deployment is part of this phase.

# Four-race historical pilot

[Notebook 24](../notebooks/24-Pilot-Collection.ipynb) · [Decision journal](upgrades.md) · [Session summary](../reports/pilots/sessions.csv) · [Driver coverage](../reports/pilots/drivers.csv)

## Scope and source boundaries

This opt-in research pipeline compares race sessions only. It leaves the 70-race replay, OpenF1 snapshot, production endpoints and trained model intact.

| Event | OpenF1 session | Race round | Purpose |
|---|---:|---:|---|
| Japan 2023 | 9173 | 16 | Separate garage time from service |
| Australia 2023 | 7787 | 3 | Missing pit feed and interrupted laps |
| Abu Dhabi 2025 | 9839 | 24 | Compare service estimates with recorded durations |
| Austria 2024 | 9550 | 11 | Compare against existing telemetry by exact UTC |

[FastF1](https://github.com/theOehrly/Fast-F1) 3.10.0 provides the Ergast-compatible client for [Jolpica](https://github.com/jolpica/jolpica-f1) classification, lap duration and pit-lane timing. [OpenF1](https://openf1.org/docs/) provides the existing session records and the location and car_data streams. The pipeline does not claim FastF1 supplied the high-frequency traces. Two feeds can share underlying timing. They are useful for cross-checking but agreement alone cannot prove accuracy.

## Run from the repository root

Use Python 3.12 and the locked research group. FastF1 is optional in the dashboard. Run the following commands in order, stopping on an error.

~~~powershell
uv sync --frozen --group research
.\.venv\Scripts\python.exe -m pitwall.data.pilot_timing
.\.venv\Scripts\python.exe -m pitwall.data.pilot_fetch
.\.venv\Scripts\python.exe -m pitwall.data.pilots
.\.venv\Scripts\python.exe -m pitwall.data.check_pilots
.\.venv\Scripts\python.exe scripts/check_notebooks.py 24
.\.venv\Scripts\python.exe -m unittest discover
~~~

Only the two collectors require provider access after installation. They use public endpoints. Run them sequentially to reduce traffic. A new download may take several minutes. Rerun the interrupted command to reuse the provider cache and validated windows. Do not share tokens or copy caches from untrusted sources. Notebook 24 can run independently with the checked-in summaries and development dependencies.

## Data contracts

- [Timing](../pitwall/data/pilot_timing.py) checks round, date, season and race name on each page. It resolves driver IDs using race numbers from that event. It checks total rows and rejects duplicated keys. A rate-limit response pauses and retries the same page.
- [Telemetry](../pitwall/data/pilot_fetch.py) fetches non-overlapping half-open UTC windows of at most ten minutes. Collect four minutes before the first usable lap and one minute after the last completion, rounded down to seconds. Padding helps cover the race start and provides bracketing observations. Aggregate sample counts include padding. Each window must match the session, channel and time range. Missing or corrupt windows are retried. Files are replaced atomically.
- [Reconciliation](../pitwall/data/pilots.py) retains both lap durations and the measured start separately. A duration alone does not reconstruct a start. The join uses session, driver number and lap. Conflicting duplicates abort the build. Multiple visits on the same lap require review before extending the join. Retain provider differences, incomplete laps and outliers.
- Location and sensors keep their own UTC millisecond timestamps. Location columns are x, y and z in provider units. No projection is applied. Car columns are speed in km/h, throttle percentage, binary brake, gear, rpm and DRS code. Unknown throttle becomes null. Zero XY pairs and non-roster numbers are excluded and counted. Raw inputs remain available locally.
- Whole-lap counts use [Phase 1](../pitwall/data/audit.py) continuity rules. XY requires bracketing with at most 1,200 ms gaps. Speed requires readings no older than 1,000 ms. Full sensors also require valid throttle, brake, gear and rpm. DRS and Z are retained but not prerequisites. Gaps are never filled for these metrics.
- Pit dates act as approximate lane exits for the experiment. Lane time and stationary time have distinct fields. For visits under three minutes, find the longest run at 1 km/h or less, bounded by moving samples, lasting at least 500 ms. Estimate boundaries at adjacent sample midpoints. Split runs at missing speed or gaps over 650 ms. A candidate can include penalty time. Missing evidence stays null. Do not use these estimates as training labels.
- [Local checks](../pitwall/data/check_pilots.py) verify hashes, sample widths, ordering, membership and lap counts. The Austria comparison uses matching absolute timestamps and the five original car channels. The previous replay stores projected XY, so a direct coordinate comparison would be invalid.

## Outputs and recovery

Each ignored .pilot-cache/pilot-SESSION.json.gz includes a schema version, event identity, source hashes, channel names, per-driver streams, reconciled laps and visits, Jolpica classification and original OpenF1 weekend tables. Read one race at a time. Session and driver summaries are small and suitable for review. Detailed laps.csv and visits.csv in reports/pilots and raw downloads are ignored by Git. Confirm provider redistribution terms before publishing new data.

A failed run can leave earlier completed race files in the local cache. Resolve the reported issue, rebuild all four and verify before using the results. To stop using the pilot, omit the research commands. There is no database migration and the app does not read pilot outputs. Preserve earlier snapshots for comparisons when providers revise historical data.

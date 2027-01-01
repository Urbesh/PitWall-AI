# Phase 6 · Synchronizing pit clocks

[Notebook 28](../notebooks/28-Pit-Clocks.ipynb) · [Journal](upgrades.md) · [Session coverage](../reports/synchronization/coverage.csv) · [Detector](stops.md)

## Why a second clock matters

Spain 2025, lap 8, car 22 had a 2.3 s recorded stop and continuous movement in the original speed window. Jolpica reports an entry of 15:14:32 local. Both providers give 21.868 s in the lane. The next pit out-lap starts at 13:14:35.773 UTC. The OpenF1 timestamp of 13:19:35.821 sits nearly five minutes after that crossing. Applying the event offset and centring the entry second moves the proposed exit back 281.453 s. The unchanged detector finds 1.939 s stationary. This fixes the missed detection with 361 ms remaining error.

## Reproduce

Run from the repository root. The notebook only needs the published CSV and the research environment. Collection uses public historical data. The first collector resumes missing pit and result pages by event. The second fetches both sensor channels for the selected sessions. Keep a single writer per cache. Allow enough local disk space for compressed provider data. An interrupted download can be resumed with the same command.

~~~powershell
uv sync --locked --group research
.\.venv\Scripts\python.exe -m pitwall.data.pit_clocks
.\.venv\Scripts\python.exe -m pitwall.data.phase6 --collect 9173 7787 9839 9550 9979 9947 9939 9912 10014 9971 9963
.\.venv\Scripts\python.exe -m pitwall.data.phase6 --collect 9955 9928 9920 7953 9472 10006 9877
.\.venv\Scripts\python.exe -m pitwall.data.phase6
.\.venv\Scripts\python.exe -m unittest tests.test_phase6
.\.venv\Scripts\python.exe scripts/check_notebooks.py 28
~~~

The default run is offline. Add --rebuild to bypass evaluation checkpoints. To expand, pass --collect with additional session keys from the CSV, then run the offline command again. The offline run requires the eleven prior races and the three preselected races. Extra sessions are scored when all expected windows exist. A missing optional window leaves telemetry false. A malformed required file or conflicting stream fails the run. Run the relevant collector again after fixing connectivity. Reports are replaced per file following evaluation. If a write fails, rerun before consuming either report.

## Decisions and safeguards

1. [Clock collection](../pitwall/data/pit_clocks.py) uses Jolpica pit entry times and result rosters directly because earlier FastF1/Jolpica extracts retained lane duration only. Fetch up to 100 rows per page. Verify the round, season, date, offsets and total. Back off on rate limits. A local race date differing from the UTC date must match the calculated local day and meeting name. This handles Saturday evening in Las Vegas. Persist raw input tables under .pilot-cache/clocks.
2. [Alignment](../pitwall/data/sync_clocks.py) maps driver identifiers to race numbers for that event. Join the union by race, driver and lap. Duplicate visits or multiple anchors are ambiguous. Use the event GMT offset and closest adjacent day, allowing midnight crossings. Centre the whole-second entry by adding 500 ms. Keep original timestamps in the local audit trail.
3. Compare lane durations within 250 ms and exits within 2 s. These conservative engineering tolerances allow for rounding and reporting delay. Keep the original exit on agreement. A missing external field leaves a usable original window open_only. Never treat this fallback as independent confirmation.
4. For an absent exit, require a lane of at least 5 s and under 180 s, plus the next lap explicitly marked pit out within 2 s of the proposed window or inside it. Call this recovered. For realigned, also require more than 10 s disagreement and an anchor outside the original window with the same margin. This prevents small clock errors from triggering speculative shifts. Separate duration conflicts, duplicates and unresolved records. Retain all in coverage counts.
5. [Evaluation](../pitwall/data/phase6.py) runs the frozen Phase 5 detector twice on the same speed stream. Only the window changes. The recorded stationary time is used in scoring. A proposed window still needs independent speed evidence to produce an estimate. Phase 5 red-flag, gap and penalty safeguards remain in force. Neither a recovered window nor a moving-only trace proves tyre service.
6. Cache each scored session locally with hashes of the compressed telemetry, relevant clocks, race control, roster and evaluation code. Recompute after a checksum mismatch or input change. The source locks guard accidental changes. Keep raw data and visit details out of Git. Use .pilot-cache/phase6/visits.csv to inspect original exits, proposed exits, anchors, durations, grades and errors in milliseconds.
7. Report all decisions in [coverage.csv](../reports/synchronization/coverage.csv). Telemetry means all requested car and location windows were available and processed. It does not imply gap-free samples for every driver. Blank errors mean unavailable. Divide summed absolute error by paired counts. Compare before_common_ms and after_common_ms using the same common count. Unlabelled estimates never establish timing accuracy.

## Validation scope

Austria, Hungary and the Netherlands 2025 were selected before inspecting their speed samples. The first input check exposed a blank Austrian duration. We amended input handling and renewed the source lock before scoring. The clock thresholds stayed unchanged. All three races retained 87 of 98 labelled estimates, with 133.5 ms mean absolute error and 499 ms maximum. The three events did not exercise a large correction. Bahrain 2023 and 2024 extend coverage across seasons. Japan and Mexico City 2025 are targeted follow-ups selected from the clock scan.

OpenF1 and Jolpica may share upstream timing. This tests consistency across feeds. Neither clock is independent ground truth. The work remains offline and does not change race replay, ML predictions or live services.

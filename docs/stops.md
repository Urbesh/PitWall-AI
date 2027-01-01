# Phase 5 · Pit-stop reconstruction

[Notebook 27](../notebooks/27-Pit-Reliability.ipynb) · [Upgrade journal](upgrades.md) · [Races](../reports/stops/sessions.csv) · [Sampling grades](../reports/stops/quality.csv) · [Decision counts](../reports/stops/decisions.csv)

## Question and scope

Can we recover stationary time when one missing packet splits a real stop? A lane visit also includes travel and can include queueing. Speed cannot distinguish tyre service from repairs or a served penalty. The [detector](../pitwall/data/stop_detector.py) runs offline. Recorded values retain precedence. No app routes, replay speeds, model weights or deployment settings changed.

## Reproduce

Run from the repository root in PowerShell with Python 3.12. The first two commands are for setup and missing inputs. Follow the [storage guide](validation.md) for disk and provider requirements. Keep one writer per cache.

~~~powershell
uv sync --locked --group research
.\.venv\Scripts\python.exe -m pitwall.data.phase4 --online --sessions 9173 7787 9839 9550 9979 9947 9939 9912 10014 9971 9963
.\.venv\Scripts\python.exe -m pitwall.data.phase5
.\.venv\Scripts\python.exe -m unittest tests.test_phase5
.\.venv\Scripts\python.exe scripts/check_notebooks.py 27
~~~

The [evaluation script](../pitwall/data/phase5.py) reads cached bundles, checks source fingerprints and rebuilds missing bundles from cached inputs. The notebook requires only published aggregates. Per-visit details stay in .pilot-cache/phase5/visits.csv. Times and absolute errors are milliseconds. Blank cells mean unavailable. Session hashes identify local compressed inputs. Each file is replaced atomically after scoring all events. A disk error can leave a mixture of report versions. Free space, rerun and check report totals before using them.

## Decisions in order

1. Preserve the old longest-run method as the baseline. Use session, driver and lap to identify a visit. Reject duplicate visit keys and unsorted streams before binary search. The detector receives raw speed samples, approximate windows and race control. Only the scorer reads recorded and baseline stationary durations.
2. Treat the OpenF1 pit timestamp as an approximate exit and subtract lane duration for entry. Search the half-open UTC interval. Missing clocks stay unknown. A track red flag in the preceding 120 seconds or during the visit suppresses inference. This heuristic can miss a longer suspension. At 180 seconds in lane mark a possible garage visit. Neither rule asserts what actually happened.
3. Require four samples overall, three at 0–1 km/h spanning at least 500 ms, and movement on both sides within 1 second. This rejects isolated zeros and clipped stops. Speeds outside 0–450 km/h, non-finite values and conflicting clocks invalidate the trace. Exact duplicate pairs are tolerated in the standalone detector. The stream adapter requires strictly increasing clocks.
4. Bridge at most two stationary gaps above 650 ms and up to 1,250 ms. A longer gap anywhere in the visit rules out an estimate. Allow one isolated spike up to 6 km/h between stationary samples at most 650 ms apart. Stronger or repeated motion could be queueing or another stop. Keep those ambiguous. These thresholds reflect development traces and remain heuristic.
5. Use the midpoint between the span of stationary observations and the span between adjacent moving samples. Round half milliseconds up. Bounds assume a single uninterrupted stop. They describe sampling support, with no guarantee of containing a provider label. Mark 15 seconds or more as extended. Decline durations above 60 seconds.
6. Start at high sampling quality. A bridge, spike, gap above 650 ms or combined boundary spacing over 900 ms reduces it to medium. Multiple repairs or either boundary above 650 ms reduce it to low. Continuous motion requires at least 5 seconds, speed at least 20 km/h and gaps at most 1 second. It receives medium support and no duration. Other abstentions are unknown. Grades are unsuitable as probabilities.
7. Associate a penalty only with matching FIA issue and served messages, car number, penalty wording and one compatible visit. Allow 1 second of reporting skew at exit. Drive-through requires continuous motion. Time and stop-go require sufficient upper duration. Never subtract penalty seconds from a measurement. Wording variants, missing messages and overlapping penalties can leave associations incomplete.

## Held-out results

| 2025 race | Labelled | Estimated with label | Common stops | Baseline MAE on common | New MAE on common |
|---|---:|---:|---:|---:|---:|
| Bahrain | 40 | 32 | 31 | 187 ms | 160 ms |
| Spain | 54 | 46 | 42 | 195 ms | 131 ms |
| Canada | 33 | 31 | 30 | 287 ms | 125 ms |
| Combined | 127 | 109 | 103 | 219 ms | 138 ms |

For common stops divide the summed absolute errors in common_before_ms and common_after_ms by common. For all scored stops divide sum_ms by paired. Pool counts before dividing. Across 109 scored estimates the mean was 142 ms, median 119 ms and maximum 459 ms. Coverage fell from 116/127 to 109/127. Two Bahrain estimates for car 27 lack labels. Canada had 48 visits with continuous motion and no reference duration. These are observations of movement only.

The 18 labelled misses include 12 ambiguous runs, two outages and one each for fragmentation, uncertain boundary, unclear motion and continuous motion. Inspect Spain car 22 lap 8 before using inferred timing in replay. The selected window contains no stationary evidence despite a 2.3 second reference. Check clock alignment and independent pit entry data in a future study.

These three races are now evaluation history. Reserve fresh sessions before tuning again. Labels and speed share a provider, the test covers one season and high-quality development traces still include a 1,180 ms error. Generalization to all 70 races remains unverified.

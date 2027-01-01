# Phase 3 · Telemetry gap analysis

[Notebook 25](../notebooks/25-Telemetry-Gaps.ipynb) · [Decision journal](upgrades.md) · [Driver coverage](../reports/gaps/drivers.csv) · [Exclusions](../reports/gaps/reasons.csv) · [Validation](../reports/gaps/validation.csv) · [Manifest](../reports/gaps/manifest.csv)

## Reproduction

Open the executed notebook to review the experiment without downloading telemetry. Re-executing it reads the small Phase 2 and 3 CSV reports. To reproduce the analysis from observations, first follow the [four-race pilot guide](pilots.md). In a configured Python 3.12 environment, run the following from the repository root.

~~~powershell
python -m pitwall.data.check_pilots
python -m pitwall.data.gaps
python -m pitwall.data.check_gaps
python scripts/check_notebooks.py 25
python -m unittest discover
~~~

The [analysis](../pitwall/data/gaps.py) reads one local pilot bundle at a time. The ignored .pilot-cache/phase3 directory contains one compressed JSON object per session. Each stores the source digest, channel definitions, cleaned samples and a separate list of interval decisions. Time fields use UTC milliseconds. The build replaces each file atomically. After an interruption rerun the full build and [verifier](../pitwall/data/check_gaps.py) before consuming any result. Verify the four source hashes against the manifest before comparing experiments. Rebuilding from updated provider downloads can change results.

## Cleaning policy

- Reject mismatched sessions, schemas, rosters, malformed samples, inconsistent lap identifiers, conflicting duplicates and reversed timestamps. Collapse exact adjacent duplicate samples. Keep zero speed, idle and neutral gear. Preserve unknown values as null.
- The study accepts 0–450 km/h speed, 0–100 percent throttle, binary brake, integer gears 0–8, 0–20,000 RPM and integer DRS codes 0–15. These are screening bounds for the four pilot events. Do not infer gear 8 from an invalid 44. Do not infer a throttle percentage from a missing reading.
- Exclude zero XY pairs and nonfinite coordinates. Flag isolated jumps only when both legs exceed 1,000 provider units and three units per millisecond, the outer points span at most one second and their displacement is at most 1.5 units per millisecond. These heuristic thresholds are not surveyed distances or a physical speed model. Phase 2 already removed zero XY pairs and rejected off-roster samples.

## Reconstruction policy

An internal gap is a pair of valid channel readings more than 1,200 ms apart for XY or 1,000 ms for speed. Count gaps across the captured window, including padding. Missing leading and trailing coverage affects lap eligibility but cannot form a bracketed gap. Throttle nulls are counted separately.

1. Leave gaps over 1,500 ms unresolved. Both endpoints and two adjacent supporting observations must fit inside one timed lap. Exclude suspected overlap, pit entry and out-laps, laps over five minutes, and laps containing a track red flag or starting within ten minutes after one. This buffer is a conservative proxy, not an official restart timestamp.
2. Require the preceding and following supporting samples within 650 ms of their adjacent endpoints. For speed, all four readings must be at least 40 km/h, off brake and in a forward gear. Require unchanged endpoint gear, at most 15 km/h change across the gap and at most 10 km/h change on each support leg.
3. For XY require a chord rate of 0.1–1.5 provider units per millisecond and supporting rates of 0.1–2.0. Both support directions must have cosine similarity at least 0.98 with the chord. An unobserved turn remains possible.
4. Insert one timestamp at the integer midpoint in the research interval list only. Interpolate using elapsed time. Never extrapolate or seed another estimate with an estimate. Each rejected interval retains a reason and null estimate. Reasons reflect the first applicable rule.
5. Recompute whole-lap coverage using [the same continuity checks](../pitwall/data/audit.py). Paired means position plus speed. Full requires XY and complete measured speed, throttle, brake, gear and RPM. Only XY estimates may raise full coverage. A full lap after augmentation is not entirely measured.

## Validation and limits

Take every seventeenth candidate start per driver and channel, hide consecutive readings until the span exceeds the channel limit, and exclude blocks with original gaps over 650 ms. Score eligible blocks with the same support and context rules. Compare the line estimate at each hidden timestamp to the reading and to a last-value hold. Report absolute speed error in km/h and Euclidean XY error in provider coordinate units. Rejected blocks and scored points use different denominators. Mean errors are weighted by hidden points when combining races.

This measures agreement with the recorded feed on eligible observed segments. It cannot establish the true path through a genuine outage. All four races were inspected during development, so these are exploratory results. The method depends on future readings and must stay out of live features and training labels. Use [the regression tests](../tests/test_gaps.py) and an untouched race before changing any thresholds or promoting the estimates.

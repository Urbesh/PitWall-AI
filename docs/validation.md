# Phase 4 · Independent validation and storage

[Notebook 26](../notebooks/26-Independent-Validation.ipynb) · [Upgrade journal](upgrades.md) · [Archive inventory](../reports/validation/archive.csv) · [Session results](../reports/validation/holdout.csv) · [Masked errors](../reports/validation/masked.csv)

## Scope

The locked [evaluation plan](../pitwall/data/holdout.py) uses Monaco, Britain, Belgium and Italy from 2025. All four are outside the four development sessions. We used Monza 2025 because the original app already contained 2024 Italian telemetry. The Phase 1 audit previously examined calendar records for these events. The samples are held out for testing the Phase 3 gap algorithm. They are not an independent provider or a test of the XGBoost strategy model. These four races are now evaluation history. Reserve different races before tuning again.

The [collector](../pitwall/data/phase4.py) checks a hash of the Phase 3 source with normalized Windows line endings. Changes require a separately documented experiment. The checkpoint stores input hashes and a separate digest of the evaluation results. The first three phases remain reproducible. The [pit estimator](../pitwall/data/pilots.py) and [gap method](gaps.md) use the previous rules. No model fitting or corrections based on these outcomes.

## Run from the repository root

Use Python 3.12. Only the installation and explicitly online collection require network access.

~~~powershell
uv sync --locked --group research
.\.venv\Scripts\python.exe -m pitwall.data.lake
.\.venv\Scripts\python.exe -m pitwall.data.phase4 --inventory
.\.venv\Scripts\python.exe -m pitwall.data.phase4 --online
.\.venv\Scripts\python.exe -m pitwall.data.phase4
.\.venv\Scripts\python.exe scripts/check_notebooks.py 26
.\.venv\Scripts\python.exe -m unittest discover
~~~

The first command after installation reads the 70 local race sessions. The inventory command verifies their eight tables each. The online command collects the four validation events by default. The next command performs an offline resume. Add --rebuild to repeat analysis from cached source data. To collect another event, pass --online --sessions followed by its OpenF1 race session key from the inventory. An explicit selection replaces the default. The four-race report is only regenerated for a complete evaluation set.

The original development sessions can be converted offline after [Phase 2](pilots.md) collection.

~~~powershell
.\.venv\Scripts\python.exe -m pitwall.data.phase4 --sessions 9173 7787 9839 9550
~~~

## Storage and recovery

The [Parquet writer](../pitwall/data/lake.py) uses Zstandard compression. Year, session and table type select the data. Archive tables cover drivers, results, stints, pit records, weather, race control, positions and laps. The leader gap is text because the archive mixes elapsed time with lapped classifications. Source timestamps in these tables retain their original ISO strings. Empty pit feeds keep their schema.

Telemetry tables hold cleaned location, cleaned car readings, timing comparisons, visits and interval decisions. Each driver is a separate row group in the two sample tables. Stream timestamps use UTC milliseconds. Estimates stay in decisions. Do not treat inferred pit times or reconstructed signals as training labels. The original compressed inputs remain available for audit.

Use the current pointer to choose a generation. Never glob historical generations together. Example for local analysis using the research environment:

~~~python
import pyarrow.parquet as pq
from pitwall.data.lake import current, verify

verify(9979, "telemetry", deep=True)
folder, manifest = current(9979, "telemetry")
speeds = pq.read_table(folder / "car_data.parquet",
                       columns=["utc_ms", "speed"], filters=[("driver", "=", 87)])
print(speeds.num_rows)
~~~

A job processes one race at a time. Local memory must accommodate a complete race and temporary conversion buffers. Store downloads, bundles, checkpoints and Parquet generations under the ignored .pilot-cache directory. No credentials are required for the public historical clients. Review provider terms before redistributing data. Reported Parquet bytes exclude raw caches, manifests and older generations.

Each partition is written in a fresh directory. Schema and counts are checked before its current pointer is atomically replaced. Older generations stay on disk for recovery. A failed write can leave an unreferenced generation. Run one writer per session and budget for previous generations. The verifier checks table membership, hashes, schema and row counts. Deep checks read every batch. Rerun the same command after fixing connectivity, permissions or disk space. Successful sessions can be reused while unfinished sessions retry. Invalid window files are reacquired in online mode. A failed batch exits with an error and leaves prior reports in place. A missing source is never treated as an empty successful session.

Running the notebook uses only the compact reports. Local integration and fault-injection tests are in [test_phase4.py](../tests/test_phase4.py). CI installs the research group for tests. The production image continues to install runtime dependencies only.

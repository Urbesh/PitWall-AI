"""Local Parquet partitions. Resolve the current generation via its manifest."""

import itertools
import json
from hashlib import file_digest
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from pitwall.data.pilot_fetch import CACHE, ROOT, archive, atomic_save, calendar

STORE = CACHE / "parquet"
VERSION = 1
BASE = {
    "drivers": "driver_number:i name_acronym:s full_name:s team_name:s",
    "session_result": "driver_number:i position:i number_of_laps:i points:f dnf:b dns:b dsq:b duration:f gap_to_leader:s",
    "stints": "driver_number:i lap_start:i lap_end:i tyre_age_at_start:i compound:s",
    "pit": "driver_number:i date:s lap_number:i pit_duration:f stop_duration:f",
    "weather": "date:s track_temperature:f rainfall:i air_temperature:f",
    "race_control": "date:s category:s message:s lap_number:i flag:s scope:s sector:i driver_number:i",
    "position": "date:s driver_number:i position:i",
    "laps": "driver_number:i lap_number:i date_start:s lap_duration:f is_pit_out_lap:b duration_sector_1:f duration_sector_2:f duration_sector_3:f",
}
EXTRA = {
    "location": "driver:i utc_ms:i x:f y:f z:f",
    "car_data": "driver:i utc_ms:i speed:f throttle:f brake:i n_gear:i rpm:i drs:i",
    "lap_pairs": "driver:i lap:i start_utc_ms:i open_ms:i jolpica_ms:i difference_ms:i xy:i speed:i sensors:i",
    "visits": "driver:i lap:i exit_proxy_ms:i lane_ms:i jolpica_lane_ms:i recorded_ms:i inferred_ms:i error_ms:i",
    "decisions": "driver:i channel:s start:i end:i span:i reason:s time:i estimate:v",
}


def schema(name):
    import pyarrow as pa

    types = {
        "i": pa.int64(),
        "f": pa.float64(),
        "s": pa.string(),
        "b": pa.bool_(),
        "v": pa.list_(pa.float64()),
    }
    return pa.schema(
        [
            (field, types[kind])
            for field, kind in (
                part.split(":") for part in (BASE | EXTRA)[name].split()
            )
        ]
    )


def partition(key, kind, root):
    if (
        type(key) is not int
        or key not in calendar()
        or kind not in ("archive", "telemetry")
    ):
        raise ValueError("Unknown partition")
    return root / kind / f"year={calendar()[key][0]}" / f"session={key}"


def digest(path):
    with path.open("rb") as f:
        return file_digest(f, "sha256").hexdigest()


def current(key, kind, root=STORE):
    path = partition(key, kind, root)
    doc = json.loads((path / "current.json").read_bytes())
    gen = doc["generation"]
    if (
        doc["version"] != VERSION
        or doc["session"] != key
        or doc["kind"] != kind
        or not isinstance(gen, str)
        or len(gen) != 32
        or any(c not in "0123456789abcdef" for c in gen)
    ):
        raise ValueError("Invalid partition metadata")
    if not isinstance(doc["tables"], dict) or set(doc["tables"]) != set(
        BASE if kind == "archive" else EXTRA
    ):
        raise ValueError("Missing tables")
    return path / gen, doc


def verify(key, kind, root=STORE, deep=False):
    import pyarrow.parquet as pq

    folder, doc = current(key, kind, root)
    for name, info in doc["tables"].items():
        path = folder / (name + ".parquet")
        if path.stat().st_size != info["bytes"] or digest(path) != info["sha256"]:
            raise ValueError(f"Corrupt partition {key}/{name}")
        with pq.ParquetFile(path) as reader:
            if (
                reader.metadata.num_rows != info["rows"]
                or not reader.schema_arrow.equals(schema(name))
                or (
                    deep
                    and sum(b.num_rows for b in reader.iter_batches()) != info["rows"]
                )
            ):
                raise ValueError("Parquet round-trip mismatch")
    return doc


def publish(key, kind, source, make_batches, root=STORE):
    import pyarrow.parquet as pq

    path = partition(key, kind, root)
    try:
        cached = verify(key, kind, root)
        if cached["source"] == source:
            return cached
    except (OSError, ValueError, KeyError, TypeError):
        pass
    path.mkdir(parents=True, exist_ok=True)
    gen = uuid4().hex
    doc = {
        "session": key,
        "kind": kind,
        "generation": gen,
        "source": source,
        "version": VERSION,
        "tables": {},
    }
    with TemporaryDirectory(dir=path) as tmp:
        for name, batches in make_batches():
            if (
                name not in (BASE if kind == "archive" else EXTRA)
                or name in doc["tables"]
            ):
                raise ValueError("Unexpected table")
            file = Path(tmp) / (name + ".parquet")
            count = 0
            with pq.ParquetWriter(file, schema(name), compression="zstd") as writer:
                for batch in batches:
                    writer.write_table(batch)
                    count += batch.num_rows
            with pq.ParquetFile(file) as reader:
                if count != reader.metadata.num_rows or not reader.schema_arrow.equals(
                    schema(name)
                ):
                    raise ValueError("Invalid output")
            doc["tables"][name] = {
                "rows": count,
                "bytes": file.stat().st_size,
                "sha256": digest(file),
            }
        if set(doc["tables"]) != set(BASE if kind == "archive" else EXTRA):
            raise ValueError("Incomplete generation")
        # Only switch the reader pointer once the whole generation has closed.
        (path / gen).mkdir()
        for file in Path(tmp).glob("*.parquet"):
            file.replace(path / gen / file.name)
        atomic_save(path / "current.json", json.dumps(doc, sort_keys=True).encode())
    return doc


def archive_tables(data):
    import pyarrow as pa

    for name in BASE:
        rows = data[name]
        if name == "session_result":
            rows = [
                dict(
                    r,
                    gap_to_leader=str(r["gap_to_leader"])
                    if r["gap_to_leader"] is not None
                    else None,
                )
                for r in rows
            ]
        yield name, [pa.Table.from_pylist(rows, schema=schema(name))]


def telemetry_tables(data, events):
    import pyarrow as pa

    def batches(name):
        for driver, car in sorted(data["samples"].items(), key=lambda p: int(p[0])):
            rows = car[name]
            if not rows:
                raise ValueError(f"No {name} samples for {driver}")
            if any(a[0] >= b[0] for a, b in itertools.pairwise(rows)):
                raise ValueError("Non-monotone stream")
            fields = schema(name)
            if any(len(row) != len(fields) - 1 for row in rows):
                raise ValueError("Channel mismatch")
            yield pa.Table.from_arrays(
                [[int(driver)] * len(rows), *zip(*rows)], schema=fields
            )

    for name in ("location", "car_data"):
        yield name, batches(name)
    for name, rows in (
        ("lap_pairs", data["laps"]),
        ("visits", data["visits"]),
        ("decisions", events),
    ):
        yield name, [pa.Table.from_pylist(rows, schema=schema(name))]


def build_archive(key, root=STORE):
    source = digest(ROOT / f"data/weekends/{key}.json.gz")
    return publish(key, "archive", source, lambda: archive_tables(archive(key)), root)


if __name__ == "__main__":
    keys = calendar()
    for k in keys:
        build_archive(k)
        verify(k, "archive", deep=True)
    print("Verified archive sessions", len(keys))

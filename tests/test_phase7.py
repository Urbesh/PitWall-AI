"""No network or private sensor cache required."""

import gzip
import json
import unittest
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from pitwall.api import sensors
from pitwall.data import collect_sensors as c
from pitwall.data import phase7 as p


class Collection(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(TemporaryDirectory()))
        a = datetime(2025, 12, 31, 23, 50, tzinfo=UTC)
        times = [a + timedelta(minutes=10 * i) for i in range(4)]
        self.batch = [(times[i], times[i + 1], self.folder / str(i)) for i in range(3)]
        self.rows = [
            {
                "date": t.isoformat(),
                "session_key": 1,
                "driver_number": 44,
                "x": 1,
                "y": 2,
                "z": 3,
            }
            for t in times
        ]

    def test_boundaries(self):
        parts = c.split(self.rows[:3][::-1], 1, "location", self.batch)
        self.assertEqual(parts, [[r] for r in self.rows[:3]])
        for rows in (
            [],
            self.rows,
            self.rows[:2],
            [dict(r, session_key=2) for r in self.rows[:3]],
        ):
            with self.assertRaises(ValueError):
                c.split(rows, 1, "location", self.batch)
        with self.assertRaises(ValueError):
            c.split(self.rows[:3], 1, "car_data", self.batch)

    def test_resume_holes(self):
        a, b, path = self.batch[1]
        path.write_bytes(gzip.compress(json.dumps([self.rows[1]]).encode()))
        self.assertTrue(c.usable(path, 1, "location", a, b))
        with (
            patch.object(c, "calendar", return_value=[1]),
            patch.object(
                c, "windows", return_value=[("location", *w) for w in self.batch]
            ),
        ):
            jobs = list(c.jobs(3, True))
            self.assertEqual(
                [job[2] for job in jobs], [[self.batch[0]], [self.batch[2]]]
            )
            path.write_bytes(b"broken")
            self.assertFalse(c.usable(path, 1, "location", a, b))
            self.assertEqual(len(list(c.jobs(3, True))), 1)

    def test_partial_provider_response(self):
        response = Mock(status_code=200)
        response.json.return_value = self.rows[:2]
        with (
            patch.object(c.requests, "get") as get,
            patch.object(c, "pace") as pace,
            patch("builtins.print"),
        ):
            get.return_value.__enter__.return_value = response
            self.assertFalse(c.task((1, "location", self.batch)))
            self.assertFalse(list(self.folder.iterdir()))
            response.status_code = 429
            response.headers = {"Retry-After": "120"}
            response.raise_for_status.side_effect = c.requests.HTTPError()
            self.assertFalse(c.task((1, "location", self.batch)))
            pace.assert_called_with(120)

    def test_windows_file_in_use(self):
        target = self.folder / "old"
        target.write_bytes(b"original")
        with (
            patch.object(Path, "replace", side_effect=PermissionError),
            patch.object(p.time, "sleep"),
            self.assertRaises(PermissionError),
        ):
            p.atomic_save(target, b"next")
        self.assertEqual(target.read_bytes(), b"original")
        self.assertEqual(list(self.folder.iterdir()), [target])
        p.atomic_save(target, b"next")
        self.assertEqual(target.read_bytes(), b"next")

    def test_rejected_jobs(self):
        for keys in ([], [9550, 9550], [1]):
            with self.assertRaises(ValueError):
                p.run(keys)
        with (
            patch.object(p, "windows", return_value=[(self.folder / "missing",)]),
            patch.object(p.phase5, "save") as save,
        ):
            with self.assertRaises(RuntimeError):
                p.run([9550])
            save.assert_not_called()


class Replay(unittest.TestCase):
    def test_limits(self):
        self.assertTrue(p.acceptable([450, None, 0, 8, 25000]))
        for field, value in [
            (0, -1),
            (0, 451),
            (0, True),
            (0, float("inf")),
            (1, 101),
            (2, 2),
            (3, 9),
            (4, float("nan")),
        ]:
            sample = [100, 0, 0, 1, 2000]
            sample[field] = value
            self.assertFalse(p.acceptable(sample))

    def test_recorded_priority(self):
        visit = {
            "status": "realigned",
            "quality": "medium",
            "after_ms": 1939,
            "recorded_ms": 2300,
            "proposal_ms": 24000,
            "driver": 22,
            "lap": 8,
            "lane_ms": 21000,
        }
        samples = {"22": {"car_data": [[9000, 0], [10000, 0], [11000, 0]]}}

        def get(**overrides):
            return p.cues([{**visit, **overrides}], samples, 1000)

        self.assertEqual(get()[0]["hold"], 2300)
        self.assertEqual(get(recorded_ms=None)[0]["hold"], 1939)
        self.assertEqual(get()[0]["centre"], 9000)
        for changes in (
            {"quality": "low"},
            {"status": "unresolved"},
            {"after_ms": None},
            {"recorded_ms": 3500},
            {"lane_ms": 180000},
        ):
            self.assertEqual(get(**changes), [])

    def test_cues(self):
        row = {
            "driver": 22,
            "lap": 8,
            "source": "realigned",
            "entry": 10,
            "centre": 8000,
            "end": 25000,
            "hold": 2200,
            "quality": "high",
        }
        self.assertEqual(sensors.verified_cues([row])[22, 8], row)
        for change in (
            {"hold": -1},
            {"hold": 24000},
            {"entry": 9000},
            {"centre": float("nan")},
            {"driver": True},
            {"source": "unknown"},
            {"quality": "low"},
        ):
            with self.assertRaises(ValueError):
                sensors.verified_cues([{**row, **change}])
        with self.assertRaises(ValueError):
            sensors.verified_cues([row, row])

    def test_file_fallback(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        current = root / "packs"
        current.mkdir()
        old = root / "1.json.gz"
        old.write_bytes(b"legacy")
        self.enterContext(patch.object(sensors, "DIRECTORY", current))
        self.enterContext(patch.object(sensors, "TELEMETRY", root))
        path = current / old.name
        manifest = current / "1.json"
        raw = gzip.compress(b'{"session":1}')
        record = {
            "version": 1,
            "session": 1,
            "summary": {
                "session": 1,
                "bytes": len(raw),
                "sha256": sha256(raw).hexdigest(),
            },
            "stops": [],
            "stop_hash": sha256(b"[]").hexdigest(),
        }
        path.write_bytes(raw)
        self.assertIsNone(sensors.sensor_file(1, {}))
        for content in (
            b"{",
            b"[]",
            p.encode(dict(record, session=2)),
            p.encode(dict(record, stop_hash="wrong")),
        ):
            manifest.write_bytes(content)
            self.assertEqual(sensors.sensor_file(1, {1}), old)
        manifest.write_bytes(p.encode(record))
        self.assertEqual(sensors.sensor_file(1, {1}), path)
        path.write_bytes(raw[:-1])
        self.assertIsNone(sensors.sensor_file(1, {}))
        self.assertEqual(sensors.sensor_file(1, {1}), old)


class CapabilityTests(unittest.TestCase):
    def test_clean_install(self):
        from fastapi import HTTPException

        from pitwall.api.main import REPLAYS, health, races, telemetry

        with (
            TemporaryDirectory() as directory,
            patch.object(sensors, "DIRECTORY", Path(directory)),
        ):
            catalog = races(all_seasons=True)
            self.assertEqual(
                {r.session_key for r in catalog if r.sensors}, set(REPLAYS)
            )
            self.assertEqual(
                {r.session_key for r in catalog if r.strategy_model}, set(REPLAYS)
            )
            self.assertEqual(health()["sensor_sessions"], 5)
            with self.assertRaises(HTTPException) as error:
                telemetry(7953)
            self.assertEqual(error.exception.status_code, 404)
            self.assertEqual(telemetry(9550).status_code, 200)

    def test_mixed_install_does_not_expand_ml(self):
        from pitwall.api import archive
        from pitwall.api.main import health, races

        with patch.object(
            sensors,
            "pack",
            side_effect=lambda k: (Path("one"), {}) if k == 7953 else None,
        ):
            catalog = {r.session_key: r for r in races(all_seasons=True)}
            self.assertTrue(catalog[7953].sensors)
            self.assertFalse(catalog[7953].strategy_model)
            self.assertEqual(health()["sensor_sessions"], 6)
            self.assertEqual(len(catalog), len(archive.reports()))

    def test_replay_clocks_and_unchanged_boundaries(self):
        from pitwall.api import archive, motion
        from pitwall.api.weekend import stamp

        baseline = archive.timeline(9971, stamp)
        before = [
            (c["number"], [(l["start_ms"], l["end_ms"]) for l in c["laps"]])
            for c in baseline
        ]
        evidence = {
            "driver": 22,
            "lap": 8,
            "source": "realigned",
            "entry": 678000,
            "end": 699868,
            "centre": 685218,
            "hold": 1939,
            "quality": "medium",
        }
        with patch.object(motion, "pack", return_value=(None, {(22, 8): evidence})):
            result = motion.enrich(9971, baseline, stamp)
        self.assertEqual(
            before,
            [
                (c["number"], [(l["start_ms"], l["end_ms"]) for l in c["laps"]])
                for c in result
            ],
        )
        v = next(
            v for c in result if c["number"] == 22 for v in c["visits"] if v["lap"] == 8
        )
        self.assertEqual(v["hold"], 2300)
        self.assertEqual(v["arrival"], 684068)
        self.assertFalse(v["estimated_hold"])

"""Offline clock, collection, and reconstruction regression checks."""

import random
import unittest
from datetime import UTC, datetime, timedelta
from unittest.mock import Mock, patch

from pitwall.data import phase6 as p
from pitwall.data import pit_clocks as clocks
from pitwall.data.sync_clocks import align, decide, duration, utc_entry


class Clocks(unittest.TestCase):
    def test_lock(self):
        p.frozen()
        with patch.object(p, "NEW", (9971, 9928, 9920)), self.assertRaises(ValueError):
            p.frozen()
        with patch.object(p, "LOCK", "changed"), self.assertRaises(ValueError):
            p.frozen()

    def test_durations(self):
        for s, ms in (
            ("21.868", 21868),
            ("1:02.001", 62001),
            ("1:00:00", 3600000),
            ("0.001", 1),
        ):
            self.assertEqual(duration(s), ms)
        for s in (
            "",
            "nan",
            "Infinity",
            "-1",
            "0",
            "1e4",
            "1:60",
            "1:60:00",
            "1.0012",
            "9" * 3000,
            "99999",
        ):
            with self.assertRaises(ValueError):
                duration(s)

    def test_midnight(self):
        rng = random.Random(61)
        for _ in range(10000):
            t = rng.randint(1600000000, 1800000000)
            offset = rng.randint(-24, 28) * 30
            local = datetime.fromtimestamp(t, UTC) + timedelta(minutes=offset)
            zone = (
                "-" if offset < 0 else ""
            ) + f"{abs(offset) // 60:02d}:{abs(offset) % 60:02d}:00"
            self.assertEqual(
                utc_entry(
                    local.strftime("%H:%M:%S"),
                    zone,
                    1000 * t + rng.randint(-300000, 300000),
                ),
                t * 1000,
            )
        for value, zone in (
            ("24:00:00", "01:00:00"),
            ("00:00:00", "-20:00:00"),
            ("12:30:00Z", "00:00:00"),
        ):
            with self.assertRaises(ValueError):
                utc_entry(value, zone, 0)

    def test_clock_support(self):
        self.assertEqual(
            decide(122500, 20000, 100000, 20000, 110000), ("agreement", 122500)
        )
        self.assertEqual(
            decide(122501, 20000, 100000, 20000, 110000), ("unresolved", None)
        )
        self.assertEqual(
            decide(150000, 20251, 100000, 20000, 110000), ("duration_conflict", None)
        )
        self.assertEqual(
            decide(150000, 20250, 100000, 20000, 110000), ("realigned", 120500)
        )
        self.assertEqual(
            decide(None, None, 100000, 20000, 110000), ("recovered", 120500)
        )
        for anchor in (None, 0, 500000):
            self.assertIsNone(decide(150000, 20000, 100000, 20000, anchor)[1])
        for lane in (4999, 180000, 999999):
            self.assertIsNone(decide(None, None, 100000, lane, 100000)[1])
        with self.assertRaises(ValueError):
            decide(None, -1, None, None, None)

    def test_spain_regression_and_leakage(self):
        data = {
            "pit": [
                {
                    "driver_number": 22,
                    "lap_number": 8,
                    "date": "2025-06-01T13:19:35.821+00:00",
                    "pit_duration": 21.868,
                    "stop_duration": 2.3,
                }
            ],
            "laps": [
                {
                    "driver_number": 22,
                    "lap_number": 9,
                    "date_start": "2025-06-01T13:14:35.773+00:00",
                    "is_pit_out_lap": True,
                }
            ],
            "race_control": [],
        }
        pit = {"driverId": "a", "lap": "8", "time": "15:14:32", "duration": "21.868"}
        result = {"Driver": {"driverId": "a"}, "number": "22"}

        def run(pits, drivers):
            return align(9971, data, pits, drivers, "02:00:00")

        (r,) = run([pit], [result])
        for missing in (dict(pit, duration=""), dict(pit, time="")):
            self.assertEqual(run([missing], [result])[0]["status"], "open_only")
        self.assertEqual(r["proposal_ms"], 1748783694368)
        self.assertEqual(r["exit_proxy_ms"] - r["proposal_ms"], 281453)
        data["pit"][0]["stop_duration"] = None
        self.assertEqual(run([pit], [result])[0], dict(r, recorded_ms=None))
        samples = {
            "22": {
                "car_data": [
                    [r["entry_ms"] + i * 250, 0 if 26 <= i < 35 else 60]
                    for i in range(90)
                ]
            }
        }
        p.score(9971, data, [r], samples)
        self.assertIsNone(r["before_ms"])
        self.assertEqual(r["after_ms"], 2250)
        self.assertEqual(r["after_error"], 50)
        self.assertEqual(run([pit, pit], [result])[0]["status"], "duplicate")
        with self.assertRaises(ValueError):
            run([pit], [result, result])

    @patch("pitwall.data.pit_clocks.time.sleep")
    def test_page_sequence(self, sleep):
        def page(offset):
            return Mock(
                json=Mock(
                    return_value={
                        "MRData": {
                            "offset": offset,
                            "total": 2,
                            "RaceTable": {
                                "Races": [
                                    {
                                        "season": 2025,
                                        "round": 9,
                                        "date": "2025-06-01",
                                        "PitStops": [{"stop": offset}],
                                    }
                                ]
                            },
                        }
                    }
                )
            )

        http = Mock()
        http.get.side_effect = [page(0), page(1)]
        self.assertEqual(len(clocks.download(http, 9971, "PitStops")["PitStops"]), 2)
        http.get.side_effect = [page(0), page(0)]
        with self.assertRaises(ValueError):
            clocks.download(http, 9971, "PitStops")
        for key in ([], [9971, 9971], [-100]):
            with self.assertRaises(ValueError):
                p.collect(key)

    def test_missing_data(self):
        row = {"status": "unresolved", "recorded_ms": None}
        s = p.summary(9971, [row], None)
        self.assertIsNone(s["after_pairs"])
        self.assertFalse(s["telemetry"])
        with (
            patch.object(p, "calendar", return_value={9971: 1}),
            patch.object(p, "align", return_value=({}, [row])),
            patch.object(p, "windows", return_value=[(Mock(exists=lambda: False),)]),
            patch.object(p.phase5, "save") as save,
        ):
            with self.assertRaises(ValueError):
                p.publish()
            save.assert_not_called()

    def test_las_vegas_date_boundary(self):
        row = {
            "season": "2024",
            "round": "22",
            "raceName": "Las Vegas Grand Prix",
            "date": "2024-11-23",
            "PitStops": [1],
        }
        self.assertEqual(clocks.check(9644, row, "PitStops"), [1])
        for change in ({"round": 23}, {"date": "2024-11-22"}, {"raceName": "Wrong"}):
            with self.assertRaises(ValueError):
                clocks.check(9644, {**row, **change}, "PitStops")

    def test_verified_checkpoint(self):
        from hashlib import sha256
        from pathlib import Path
        from tempfile import TemporaryDirectory

        d = {"drivers": [], "race_control": []}
        sig = sha256(b"").hexdigest()
        with (
            TemporaryDirectory() as folder,
            patch.object(p, "LOCAL", Path(folder)),
            patch("pitwall.data.pilots.windows", return_value=[]),
            patch.object(p, "score") as score,
        ):
            p.telemetry(1, d, [{}], sig)
            p.telemetry(1, d, [{}], sig)
            self.assertEqual(score.call_count, 1)
            (Path(folder) / "evaluated-1.json").write_bytes(b"{")
            p.telemetry(1, d, [{}], sig)
            self.assertEqual(score.call_count, 2)
            p.telemetry(1, d, [{"anchor_ms": 15}], sig)
            self.assertEqual(score.call_count, 3)
            with self.assertRaises(ValueError):
                p.telemetry(1, d, [{}], "bad")

    def test_network_retry_and_corruption(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory

        import requests

        response = Mock()
        response.status_code = 429
        response.raise_for_status.side_effect = requests.HTTPError(response=response)
        http = Mock()
        http.get.return_value = response
        with patch.object(clocks.time, "sleep") as sleep:
            with self.assertRaises(requests.HTTPError):
                clocks.download(http, 9971, "PitStops")
            self.assertEqual(http.get.call_count, 4)
            sleep.assert_any_call(65)
        with TemporaryDirectory() as folder, patch.object(clocks, "DIR", Path(folder)):
            (Path(folder) / "9971-PitStops.json").write_bytes(b"corrupt")
            with self.assertRaises(ValueError):
                clocks.load(9971)

            def replacement(http, k, field):
                return {
                    "season": "2025",
                    "round": "9",
                    "date": "2025-06-01",
                    field: [1],
                }

            with patch.object(clocks, "download", side_effect=replacement) as source:
                self.assertEqual(clocks.load(9971, http), [[1], [1]])
                self.assertEqual(clocks.load(9971), [[1], [1]])
                self.assertEqual(source.call_count, 2)

    def test_gate_boundaries(self):
        self.assertEqual(decide(130500, 20000, 100000, 20000, 101000)[0], "unresolved")
        self.assertEqual(decide(130501, 20000, 100000, 20000, 101000)[0], "realigned")
        self.assertEqual(decide(130501, 20000, 100000, 20000, 115000)[0], "unresolved")
        self.assertEqual(decide(None, None, 100000, 20000, 97999)[0], "unresolved")
        self.assertEqual(decide(None, None, 100000, 20000, 98000)[0], "recovered")
        self.assertEqual(decide(None, None, 100000, 20000, 122501)[0], "unresolved")

    def test_published_coverage(self):
        import csv

        with (p.REPORT / "coverage.csv").open(encoding="utf8") as f:
            rows = list(csv.DictReader(f))
        self.assertEqual([int(r["session"]) for r in rows], list(p.calendar()))
        for r in rows:
            self.assertEqual(sum(int(r[key]) for key in p.STATUSES), int(r["visits"]))
            if r["telemetry"] == "False":
                self.assertEqual(r["after_pairs"], "")
                continue
            self.assertEqual(len(r["fingerprint"]), 64)
            for method in ("before", "after"):
                self.assertLessEqual(int(r["common"]), int(r[method + "_pairs"]))
                self.assertLessEqual(int(r[method + "_pairs"]), int(r["labels"]))
                self.assertLessEqual(
                    int(r[method + "_pairs"]), int(r[method + "_estimates"])
                )
            if int(r["session"]) in p.NEW:
                self.assertEqual(r["before_pairs"], r["after_pairs"])
                self.assertEqual(r["before_sum_ms"], r["after_sum_ms"])

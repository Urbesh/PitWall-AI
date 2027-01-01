import unittest
from collections import Counter
from tempfile import TemporaryDirectory
from pathlib import Path

from pitwall.data.audit import covered, inventory, stream, write


class Audit(unittest.TestCase):
    def test_boundary_rules(self):
        self.assertTrue(covered([0, 1200], 0, 1200, 1200, True))
        self.assertFalse(covered([0, 1201], 0, 1200, 1200, True))
        self.assertFalse(covered([0], 1, 10, 1200, True))
        self.assertTrue(covered([0], 0, 1000, 1000, False))
        self.assertFalse(covered([0, 1001], 0, 1001, 1000, False))
        self.assertFalse(covered([1, 2], 0, 2, 1000, False))
        self.assertFalse(covered([], 0, 2, 1000, False))

    def test_bad_sensor_rows(self):
        times, errors = stream([[0, 0], [500, None], [500, 0], [400, 1],
                                [600, float("nan")], [900, 101], [], [1200, 100]],
                               ("throttle",), 1000)
        self.assertEqual(times, [0, 1200])
        self.assertEqual(errors["unordered"], 2)
        self.assertEqual(errors["malformed"], 1)
        self.assertEqual(errors["throttle"], 3)
        self.assertEqual(errors["gaps"], 1)

    def test_archive(self):
        tables = inventory()
        races, drivers, issues, manifest = tables
        self.assertEqual(Counter(r["year"] for r in races), {2023:22, 2024:24, 2025:24})
        self.assertEqual(len({r["session"] for r in races}), 70)
        self.assertEqual(len(manifest), 72+sum(r["telemetry_file"] for r in races))
        self.assertEqual(sum(r["lap_rows"] for r in drivers), sum(r["lap_rows"] for r in races))
        self.assertEqual(sum("lap_regression" in row["flags"] for row in issues),
                         sum(r["lap_regression"] for r in races))
        for r in drivers:
            self.assertLessEqual(r["both_laps"], min(r["xy_laps"], r["sensor_laps"]))
            self.assertLessEqual(r["sensor_laps"], r["speed_laps"])
            self.assertLessEqual(r["speed_laps"], r["timed"])
        with TemporaryDirectory() as tmp:
            write(tables, Path(tmp))
            for f in Path(tmp).glob("*.csv"):
                self.assertEqual(f.read_text(encoding="utf8"),
                                 (Path(__file__).resolve().parents[1] / "reports/audit" / f.name)
                                 .read_text(encoding="utf8"))

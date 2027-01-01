"""No API calls. Exercise failure recovery inside temporary storage."""

import csv
import json
import unittest
from importlib.util import find_spec
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from pitwall.data import lake, phase4
from pitwall.data.holdout import HOLDOUT
from pitwall.data.pilot_fetch import PILOTS, calendar, windows


class ValidationTests(unittest.TestCase):
    def test_disjoint(self):
        phase4.frozen()
        self.assertTrue(set(PILOTS).isdisjoint(HOLDOUT))
        self.assertEqual(
            [calendar()[k] for k in HOLDOUT],
            [(2025, 8), (2025, 12), (2025, 13), (2025, 16)],
        )
        self.assertEqual(sum(len(list(windows(k))) for k in HOLDOUT), 80)
        with patch.object(phase4, "GAP_SHA", "wrong"), self.assertRaises(ValueError):
            phase4.frozen()
        with (
            patch.object(phase4, "HOLDOUT", (9173,) * 4),
            self.assertRaises(ValueError),
        ):
            phase4.frozen()

    def test_invalid_selection(self):
        for keys in ([], [9979, 9979], [True], [0], ["../"], [1.0]):
            with self.assertRaises(ValueError):
                phase4.run(keys)
        with self.assertRaises(ValueError):
            lake.partition(9979, "../escape", Path("."))

    @patch.object(phase4, "collect_race")
    @patch.object(phase4.lake, "build_archive")
    @patch.object(phase4, "resume", return_value=None)
    @patch.object(phase4, "process", side_effect=[OSError("disk full"), {}])
    def test_continue_independent_sessions(self, process, resume, build, collect):
        with self.assertRaisesRegex(RuntimeError, "9979"):
            phase4.run([9979, 9947])
        self.assertEqual(process.call_count, 2)
        collect.assert_not_called()

    def test_refuse_partial(self):
        with (
            patch.object(phase4, "resume", return_value=None),
            patch.object(phase4, "report") as save,
        ):
            with self.assertRaises(ValueError):
                phase4.publication()
            save.assert_not_called()

    def test_results(self):
        def rows(name):
            with (phase4.OUT / f"{name}.csv").open(encoding="utf8") as f:
                return list(csv.DictReader(f))

        races = rows("archive")
        self.assertEqual(len(races), 70)
        self.assertEqual({int(r["session"]) for r in races}, set(calendar()))
        self.assertEqual(sum(int(r["laps"]) for r in races), 77373)
        summary = rows("holdout")
        self.assertEqual([int(r["session"]) for r in summary], list(HOLDOUT))
        for r in summary:
            self.assertLessEqual(int(r["paired_stops"]), int(r["labels"]))
            for metric in ("paired", "full"):
                self.assertLessEqual(
                    int(r[metric + "_clean"]), int(r[metric + "_augmented"])
                )
                self.assertLessEqual(int(r[metric + "_augmented"]), int(r["timed"]))
        scores = rows("masked")
        self.assertEqual(len(scores), 8)
        self.assertEqual(
            {(int(r["session"]), r["channel"]) for r in scores},
            {(k, c) for k in HOLDOUT for c in ("speed", "xy")},
        )
        for row in scores:
            self.assertGreater(int(row["points"]), 0)
            self.assertGreaterEqual(float(row["worst"]), float(row["p95"]))


@unittest.skipUnless(find_spec("pyarrow"), "Install the research group to test Parquet")
class PartitionTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.key = 9979

    def make(self):
        return lake.archive_tables({name: [] for name in lake.BASE})

    def save(self, source="first"):
        return lake.publish(self.key, "archive", source, self.make, self.root)

    def test_empty_tables_and_reuse(self):
        first = self.save()
        self.assertEqual(lake.verify(self.key, "archive", self.root, deep=True), first)
        never = Mock(side_effect=AssertionError("unexpected rebuild"))
        self.assertEqual(
            lake.publish(self.key, "archive", "first", never, self.root), first
        )
        self.assertNotEqual(first["generation"], self.save("updated")["generation"])

    def test_failed_write_preserves_previous(self):
        first = self.save()
        with (
            patch.object(lake, "atomic_save", side_effect=OSError("disk full")),
            self.assertRaises(OSError),
        ):
            self.save("second")
        self.assertEqual(lake.verify(self.key, "archive", self.root), first)
        with self.assertRaises(ValueError):
            lake.publish(self.key, "archive", "third", list, self.root)
        self.assertEqual(lake.verify(self.key, "archive", self.root), first)

    def test_byte_corruption(self):
        first = self.save()
        path, _ = lake.current(self.key, "archive", self.root)
        file = path / "laps.parquet"
        raw = file.read_bytes()
        file.write_bytes(raw[:9] + bytes([raw[9] ^ 1]) + raw[10:])
        with self.assertRaises(ValueError):
            lake.verify(self.key, "archive", self.root)
        self.assertNotEqual(first["generation"], self.save()["generation"])
        lake.verify(self.key, "archive", self.root, deep=True)

    def test_pointer_corruption(self):
        doc = self.save()
        pointer = lake.partition(self.key, "archive", self.root) / "current.json"
        for contents in (
            b"{",
            b"[]",
            json.dumps(dict(doc, generation="../outside")).encode(),
        ):
            pointer.write_bytes(contents)
            self.save()
            lake.verify(self.key, "archive", self.root, deep=True)

    def test_bad_telemetry(self):
        for rows in (
            [],
            [[1, 2]],
            [[2, 3, 4, 5], [2, 3, 4, 5]],
            [[2, 3, 4, 5], [1, 3, 4, 5]],
        ):
            with self.assertRaises(ValueError):
                lake.publish(
                    self.key,
                    "telemetry",
                    "bad",
                    lambda rows=rows: lake.telemetry_tables(
                        {"samples": {"1": {"location": rows}}}, []
                    ),
                    self.root,
                )
            self.assertFalse(
                (
                    lake.partition(self.key, "telemetry", self.root) / "current.json"
                ).exists()
            )

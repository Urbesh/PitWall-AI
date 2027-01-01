"""Offline Phase 8 tests. No raw sensor cache or network required."""

import json
import random
import unittest
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock

import numpy as np
import pandas as pd

from pitwall.data.lap_sensors import SIGNALS, check_stream, summarize
from pitwall.models import phase8 as p
from pitwall.models.sensor_features import SENSOR, TIMING, candidate_rows


def iso(ms):
    return datetime.fromtimestamp(ms / 1000, UTC).isoformat()


def example():
    rows = [
        {
            "driver": 22,
            "lap": i,
            "start": (i - 1) * 80000,
            "end": i * 80000,
            "coverage": 1,
            "mean_speed": 200,
            "braking": 0.2,
            "full_throttle": 0.6,
            "coasting": 0.02,
            "shifts_min": 28,
            "speed_sd": 52,
        }
        for i in range(2, 10)
    ]
    data = {
        "stints": [
            {
                "driver_number": 22,
                "compound": "MEDIUM",
                "lap_start": 1,
                "tyre_age_at_start": 0,
            }
        ],
        "laps": [],
        "pit": [],
        "race_control": [],
        "weather": [
            {
                "date": iso(320000),
                "track_temperature": 38,
                "rainfall": 0,
                "air_temperature": 24,
            }
        ],
    }
    return data, rows


def frame():
    return pd.DataFrame(candidate_rows(1, *example()))


class Sensors(unittest.TestCase):
    def test_boundary_and_null_throttle(self):
        rows = [[i * 1000, 100, None, 1, 2, 8000] for i in range(10)]
        result = summarize(rows, 0, 10000)
        self.assertEqual(result["coverage"], 0.9)
        self.assertEqual(result["braking"], 1)
        self.assertIsNone(result["coasting"])
        self.assertEqual(
            result,
            summarize(
                [[-1, 0, 1, 0, 1, 0], *rows, [10000, 400, 80, 0, 8, 17000]], 0, 10000
            ),
        )
        self.assertIsNone(summarize(rows, 0, 10001)["mean_speed"])
        for invalid in ([], rows[:1], rows[:5] + rows[6:]):
            self.assertTrue(
                all(summarize(invalid, 0, 10000)[k] is None for k in SIGNALS)
            )
        with self.assertRaises(ValueError):
            summarize(rows, 0, 0)

    def test_impossible_stream(self):
        row = [1000, 200, 100, 1, 8, 15000]
        for bad in (
            [row, row],
            [row, [0, *row[1:]]],
            [[False, *row[1:]]],
            [[0, 1]],
            [None],
        ):
            with self.assertRaises(ValueError):
                check_stream(bad)
        for value in (None, False, 10**100, -1, 451, np.nan, np.inf):
            with self.assertRaises(ValueError):
                check_stream([[0, value, 100, 1, 8, 10000]])

    def test_weighted_and_random_clock_invariance(self):
        rng = random.Random(881)
        for _ in range(10000):
            t = 0
            stream = []
            for _ in range(rng.randrange(10, 30)):
                stream.append(
                    [
                        t,
                        rng.randrange(451),
                        rng.choice([None, 10, 95]),
                        rng.randrange(2),
                        rng.randrange(9),
                        5000,
                    ]
                )
                t += rng.choice([125, 250, 500, 1000, 1001])
            a = summarize(stream, 0, t)
            offset = 10**12
            self.assertEqual(
                a,
                summarize(
                    [[x + offset, *rest] for x, *rest in stream], offset, t + offset
                ),
            )
            self.assertTrue(0 <= a["coverage"] <= 1)
            if a["mean_speed"] is not None:
                self.assertTrue(0.9 <= a["coverage"] <= 1)
                self.assertTrue(0 <= a["mean_speed"] <= 450)
                self.assertTrue(0 <= a["braking"] <= 1)
        rows = [[i * 200, 0, 0, 0, 1, 1000] for i in range(9)] + [
            [2500, 100, 100, 0, 2, 6000],
            [3000, 100, 100, 0, 2, 6000],
        ]
        self.assertAlmostEqual(summarize(rows, 0, 3001)["mean_speed"], 100 / 6)


class Timing(unittest.TestCase):
    def test_future_isolation(self):
        d, rows = example()
        (baseline,) = candidate_rows(1, d, rows)
        d["weather"].append(
            {"date": iso(320001), "track_temperature": 80, "rainfall": 1}
        )
        d["stints"][0]["lap_end"] = 300
        rows[-1]["end"] += 3000
        for r in rows[3:]:
            r.update(braking=0.95, mean_speed=401, full_throttle=0.03)
        rows.append({**rows[0], "driver": 15, "start": 315000, "end": 400000})
        d["stints"].append(dict(d["stints"][0], driver_number=15))
        (changed,) = candidate_rows(1, d, rows)
        self.assertEqual(changed["change"], 3)
        self.assertEqual(changed["track_c"], 38)
        for name in TIMING + SENSOR:
            self.assertEqual(changed[name], baseline[name])

    def test_censoring(self):
        for missing in range(8):
            data, rows = example()
            rows.pop(missing)
            self.assertFalse(candidate_rows(1, data, rows))
        for lap in range(2, 10):
            data, rows = example()
            data["pit"] = [{"driver_number": 22, "lap_number": lap}]
            self.assertFalse(candidate_rows(1, data, rows))
        d, r = example()
        d["laps"] = [{"driver_number": 22, "lap_number": 10, "is_pit_out_lap": True}]
        self.assertFalse(candidate_rows(1, d, r))
        d, r = example()
        d["stints"].append(dict(d["stints"][0], lap_start=6))
        self.assertFalse(candidate_rows(1, d, r))
        with self.assertRaises(ValueError):
            candidate_rows(1, d, [*r, r[-1]])

    def test_unknown_weather_and_flags(self):
        d, r = example()
        d["weather"][0]["date"] = iso(1)
        (result,) = candidate_rows(1, d, r)
        self.assertIsNone(result["track_c"])
        self.assertFalse(result["dry_green"])
        d, r = example()
        d["race_control"] = [
            {
                "date": iso(60000),
                "message": "TRACK CLEAR",
                "flag": "GREEN",
                "scope": "Track",
            }
        ]
        self.assertTrue(candidate_rows(1, d, r)[0]["dry_green"])
        d["race_control"].append(
            {
                "date": iso(321000),
                "message": "SAFETY CAR DEPLOYED",
                "flag": None,
                "scope": "Track",
            }
        )
        self.assertFalse(candidate_rows(1, d, r)[0]["dry_green"])

    def test_folds(self):
        f = pd.DataFrame(
            {
                "session": p.KEYS,
                "decision": np.arange(70) * 20,
                "target_at": np.arange(70) * 20 + 10,
            }
        )
        folds = list(p.folds(f))
        self.assertEqual([len(t) for t, _ in folds], [22, 28, 34, 40])
        for t, v in folds:
            self.assertLess(t.target_at.max(), v.decision.min())
            self.assertTrue(set(p.TEST).isdisjoint(v.session))
        for left, right in (
            ([], [1]),
            (p.DEV, p.DEV),
            (p.TEST, p.DEV),
            (p.DEV, [0]),
            ([*p.DEV, p.DEV[0]], p.TEST),
        ):
            with self.assertRaises(ValueError):
                p.split(f, left, right)
        f.loc[0, "target_at"] = f.loc[46, "decision"]
        with self.assertRaises(ValueError):
            p.split(f, p.DEV, p.TEST)
        with self.assertRaises(ValueError):
            p.tune(f)


class Models(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.models = p.load_models()

    def test_missing_sensor_fallback(self):
        x = frame()
        out = p.forecast(x, self.models)
        self.assertEqual(out.source.iloc[0], "telemetry")
        self.assertEqual(out.target_lap.iloc[0], 9)
        no_sensor = p.forecast(x.drop(columns=list(SENSOR)), self.models)
        self.assertEqual(no_sensor.source.iloc[0], "timing")
        for name in SENSOR:
            pd.testing.assert_frame_equal(
                no_sensor, p.forecast(x.assign(**{name: np.nan}), self.models)
            )
        polluted = x.assign(
            change=1e9, target_at=1, driver=999, session=-1, dry_green=True
        )
        pd.testing.assert_frame_equal(p.forecast(polluted, self.models), out)

    def test_no_invalid_predictions(self):
        x = frame()
        for name, value in (
            ("pace", np.nan),
            ("braking", -1),
            ("lap", 1.2),
            ("mean_speed", 451),
            ("rain", np.inf),
            ("SOFT", 1),
            ("age", -1),
            ("delta_coasting", 4),
        ):
            with self.assertRaises(ValueError):
                p.forecast(x.assign(**{name: value}), self.models)
        for v in (np.nan, np.inf, -1000):
            bad = Mock()
            bad.predict.return_value = np.array([v])
            with self.assertRaises(ValueError):
                p.forecast(x, {**self.models, "telemetry": bad})
        with self.assertRaises(ValueError):
            p.fit(x.assign(change=np.inf), "timing", (1, 1))

    def test_artifact_tampering(self):
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            meta = json.loads((p.ART / "manifest.json").read_bytes())
            (folder / "manifest.json").write_text(json.dumps(meta))
            (folder / "timing.json").write_bytes(b"truncated")
            with self.assertRaisesRegex(ValueError, "checksum"):
                p.load_models(folder)
            meta["horizon"] = 3
            (folder / "manifest.json").write_text(json.dumps(meta))
            with self.assertRaisesRegex(ValueError, "manifest"):
                p.load_models(folder)

    def test_reports(self):
        coverage = pd.read_csv(p.REPORT / "coverage.csv")
        self.assertEqual(coverage.session.tolist(), list(p.KEYS))
        self.assertTrue((coverage.examples > 0).all())
        self.assertTrue((coverage.complete <= coverage.examples).all())
        test = pd.read_csv(p.REPORT / "races.csv")
        self.assertEqual(test.segment.tolist(), list(p.TEST))
        summary = pd.read_csv(p.REPORT / "metrics.csv").iloc[0]
        self.assertEqual(summary.n, test.n.sum())
        self.assertEqual(
            summary.n, coverage.loc[coverage.year == 2025, "examples"].sum()
        )
        for metric in ("timing", "repeat", "telemetry"):
            mae = test[metric + "_mae"]
            self.assertAlmostEqual(
                summary[metric + "_mae"], np.average(mae, weights=test.n)
            )
            self.assertAlmostEqual(summary[metric + "_macro"], mae.mean())

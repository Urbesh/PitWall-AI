"""Run synthetic failure cases and verify published aggregates without downloads."""

import math
import random
import unittest
from collections import Counter

import pandas as pd

from pitwall.data.gaps import (
    OUT,
    PILOTS,
    analyze,
    clean,
    context,
    gaps,
    interpolate,
    masked,
    reject,
)


def sensor(t, speed=180, gear=5, brake=0):
    return [t, speed, 55, brake, gear, 9000, 0]


def free(a, b):
    return ""


class GapTests(unittest.TestCase):
    def test_malformed(self):
        for bad in (
            None,
            [],
            [1],
            sensor(-1),
            sensor(2**53),
            sensor(1.5),
            sensor(True),
        ):
            with self.assertRaises(ValueError):
                clean([bad], False, Counter())
        for bad in ([sensor(2), sensor(1)], [sensor(2), sensor(2, 140)]):
            with self.assertRaises(ValueError):
                clean(bad, False, Counter())
        row = sensor(1, gear=44)
        self.assertEqual(len(clean([row, row], False, Counter())), 1)
        self.assertEqual(row[4], 44)

    def test_nulls_and_bounds(self):
        for value in (
            -1,
            math.inf,
            -math.inf,
            math.nan,
            "90",
            True,
            10**500,
            None,
            451,
        ):
            r = clean([sensor(1, value)], False, Counter())[0]
            self.assertIsNone(r[1])
            self.assertEqual(r[2:], sensor(1)[2:])
        self.assertEqual(clean([[0, 0, 0, 0, 0, 0, 0]], False, Counter())[0], [0] * 7)
        self.assertEqual(
            clean([[1, 450, 100, 1, 8, 20000, 15]], False, Counter())[0],
            [1, 450, 100, 1, 8, 20000, 15],
        )
        self.assertEqual(
            clean([[1, 40, 101, 0.5, 1.5, -1, 16]], False, Counter())[0],
            [1, 40, None, None, None, None, None],
        )

    def test_teleport(self):
        xy = [[0, 1, 1, 0], [200, 9000, -8000, 0], [400, 180, 1, 1], [600, 0, 0, 0]]
        result = clean(xy, True, Counter())
        self.assertEqual(result[1][1:3], [None, None])
        self.assertEqual(result[-1][1:3], [None, None])
        self.assertEqual(xy[1][1], 9000)

    def test_thresholds(self):
        for dt in (1000, 1001, 1500, 1501, 39240, 10**12):
            rows = list(map(sensor, [0, 200, 200 + dt, 400 + dt]))
            events = list(gaps(rows, "speed", free, 11))
            if dt == 1000:
                self.assertFalse(events)
            else:
                self.assertEqual(events[0]["estimate"], [180] if dt <= 1500 else None)
        for t in (0, 10, 11, -1):
            with self.assertRaises(ValueError):
                interpolate([0, 1], [10, 2], t, 1)

    def test_unsafe_contexts(self):
        for rows in ([], [sensor(1)]):
            self.assertFalse(list(gaps(rows, "speed", free, 1)))
        rows = list(map(sensor, [0, 200, 1400, 1600]))
        self.assertEqual(
            next(gaps(rows[1:], "speed", free, 1))["reason"], "weak_support"
        )
        for bad in (
            sensor(1400, 0),
            sensor(1400, 250),
            sensor(1400, gear=8),
            sensor(1400, brake=1),
            sensor(1400, gear=None),
        ):
            self.assertIsNone(
                next(gaps(rows[:2] + [bad] + rows[3:], "speed", free, 1))["estimate"]
            )
        self.assertEqual(
            reject("xy", [0, 0, 0], [200, 100, 0], [1500, 750, 0], [1700, 750, 100]),
            "turn_or_jump",
        )

    def test_protected_laps(self):
        base = 1700000000000
        data = {
            "laps": [
                {
                    "driver": 11,
                    "lap": i,
                    "start_utc_ms": base + i * 100000,
                    "open_ms": 100000,
                }
                for i in range(1, 6)
            ],
            "visits": [{"driver": 11, "lap": 2}],
            "openf1": {"race_control": [], "laps": []},
        }
        _, block = context(data, 11)
        self.assertFalse(block(base + 110000, base + 111000))
        self.assertTrue(block(base + 199000, base + 200000))
        for lap in (2, 3):
            self.assertEqual(
                block(base + lap * 100000 + 10, base + lap * 100000 + 1020), "pit_lap"
            )
        data["laps"][3]["open_ms"] = 2588523
        _, block = context(data, 11)
        self.assertEqual(block(base + 410000, base + 411001), "suspension_or_long_lap")
        self.assertEqual(block(base + 510000, base + 511001), "overlap")
        data["openf1"]["race_control"] = [
            {"flag": "RED", "scope": "Track", "date": "2023-11-14T22:15:00Z"}
        ]
        _, block = context(data, 11)
        self.assertEqual(block(base + 110000, base + 111000), "suspension_or_long_lap")

    def test_mask_does_not_see_hidden_speed(self):
        rows = [sensor(i * 250) for i in range(9)]
        exact = list(masked(rows, "speed", free))
        self.assertTrue(exact)
        rows[3][1] = 0
        changed = list(masked(rows, "speed", free))
        self.assertEqual(len(exact), len(changed))
        self.assertEqual(max(x[0] for x in changed), 180)

    def test_invalid_session(self):
        with self.assertRaises(ValueError):
            analyze({"schema": 2}, 9173)
        with self.assertRaises(ValueError):
            analyze({"schema": 1, "metadata": {"session": 7787}}, 9173)

    def test_seeded_extremes(self):
        rng = random.Random(58031)
        accepted = 0
        for _ in range(10000):
            t = rng.randrange(0, 2**52)
            gap = rng.randint(1001, 1500) if _ % 2 else rng.randint(1, 40000)
            rows = [
                sensor(t),
                sensor(t + 150),
                sensor(
                    t + 150 + gap,
                    rng.randint(170, 190) if _ % 3 else rng.randrange(450),
                ),
                sensor(t + 350 + gap),
            ]
            for e in gaps(rows, "speed", free, 1):
                if e["estimate"] is not None:
                    accepted += 1
                    self.assertTrue(1000 < gap <= 1500)
                    self.assertTrue(e["start"] < e["time"] < e["end"])
                    self.assertTrue(
                        min(rows[1][1], rows[2][1])
                        <= e["estimate"][0]
                        <= max(rows[1][1], rows[2][1])
                    )

        self.assertGreater(accepted, 3000)
        self.assertLess(accepted, 4000)

    def test_aggregates(self):
        drivers = pd.read_csv(OUT / "drivers.csv")
        self.assertEqual(set(drivers.session), set(PILOTS))
        self.assertEqual(len(drivers), 80)
        self.assertFalse(drivers.duplicated(["session", "driver"]).any())
        reasons = pd.read_csv(OUT / "reasons.csv")
        for channel in ("xy", "speed", "paired", "full"):
            self.assertTrue(
                (drivers[channel + "_augmented"] >= drivers[channel + "_clean"]).all()
            )
            self.assertTrue((drivers[channel + "_augmented"] <= drivers.timed).all())
        for ch in ("xy", "speed"):
            rows = reasons[reasons.channel == ch]
            self.assertEqual(rows["count"].sum(), drivers[ch + "_gaps"].sum())
            self.assertEqual(
                rows[rows.reason == "interpolated"]["count"].sum(),
                drivers[ch + "_filled"].sum(),
            )
        scores = pd.read_csv(OUT / "validation.csv")
        self.assertEqual(len(scores), 8)
        self.assertTrue((scores.points > 0).all())
        self.assertTrue((scores.mae < scores.hold_mae).all())

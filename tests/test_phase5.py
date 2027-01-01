import csv
import random
import unittest

from pitwall.data import phase5 as p
from pitwall.data.stop_detector import detect, penalties, reconstruct


def trace(*speeds):
    return [(250 * i, v) for i, v in enumerate(speeds)]


def stop(*inside):
    rows = trace(60, *inside, 30)
    return detect(rows, 0, len(rows) * 250)


class StopTests(unittest.TestCase):
    def test_support(self):
        f = stop(*([0] * 10))
        self.assertEqual(
            (f.lower_ms, f.duration_ms, f.upper_ms, f.quality),
            (2250, 2500, 2750, "high"),
        )
        self.assertEqual(stop(0, 1, 0).duration_ms, 750)
        self.assertEqual(stop(0, 0).reason, "too_few_stationary")
        self.assertEqual(stop(*([0] * 60)).kind, "extended_stop")
        self.assertEqual(stop(*([0] * 241)).reason, "atypical_duration")

    def test_gap(self):
        for gap, reason in (
            (650, "bounded"),
            (920, "bounded"),
            (1250, "bounded"),
            (1251, "outage"),
        ):
            rows = [(0, 65), (250, 0), (500, 0), (500 + gap, 0), (750 + gap, 50)]
            f = detect(rows, 0, 1000 + gap)
            self.assertEqual(f.reason, reason)
            if f.duration_ms:
                self.assertEqual(f.duration_ms, 500 + gap)
                self.assertEqual(f.bridged, int(gap > 650))
        self.assertEqual(
            detect(
                [(0, 60), (1001, 0), (1300, 0), (1600, 0), (1900, 50)], 0, 2000
            ).reason,
            "uncertain_boundary",
        )

    def test_spikes(self):
        self.assertEqual(stop(0, 0, 6, 0, 0).spikes, 1)
        for inside in (
            [0, 0, 7, 0, 0],
            [0, 0, 3, 3, 0],
            [0, 3, 0, 3, 0],
            [0, 0, 60, 50, 0, 0],
        ):
            self.assertIsNone(stop(*inside).duration_ms)

    def test_bad_input(self):
        for v in (True, None, [], float("nan"), float("inf"), -1, 451, 10**500):
            self.assertEqual(stop(0, v, 0, 0).reason, "bad_speed")
        for a, b in (
            (None, 1),
            (1, None),
            (2, 1),
            (0, 0),
            (-1, 2),
            (True, 50),
            (1, 2**53),
        ):
            self.assertIsNone(detect([], a, b).duration_ms)
        rows = trace(40, 0, 0, 0, 30)
        self.assertEqual(detect([rows[0], *rows], 0, 1500), detect(rows, 0, 1500))
        for bad in ([(0, 1)], [(1,)], [(True, 0)], [(1500, 0)]):
            self.assertIsNone(detect(rows + bad, 0, 1500).duration_ms)
        with self.assertRaises(ValueError):
            reconstruct({"1": {"car_data": rows[::-1]}}, [(1, 0, 1500)], [], [])

    def test_no_false_stationary(self):
        self.assertEqual(detect([], 0, 180000).kind, "garage_candidate")
        self.assertEqual(
            reconstruct({}, [(1, 120000, 121000)], [], [0])[0].kind, "suspension"
        )
        self.assertEqual(detect(trace(0, 0, 0, 30), 0, 1000).reason, "unbounded")
        self.assertEqual(detect([], 0, 5000).reason, "sparse")
        self.assertEqual(stop(5, 5, 5).reason, "no_clear_stop")

    def test_penalty_evidence(self):
        motion = detect(trace(*([60] * 20)), 0, 5000)
        self.assertEqual(motion.kind, "moving_only")
        self.assertIsNone(motion.duration_ms)
        for name, label, f in (
            ("DRIVE THROUGH", "drive_through", motion),
            ("10 SECOND STOP AND GO", "stop_go", stop(*([0] * 44))),
            ("5 SECOND TIME", "time_penalty", stop(*([0] * 30))),
        ):
            issue = f"FIA STEWARDS: {name} PENALTY FOR CAR 11"
            notices = [(1, issue), (50000, issue + " - PENALTY SERVED")]
            v = (11, 100, 20000, f)
            self.assertEqual(penalties(notices, [v])[0].penalty, label)
            for partial in (notices[:1], notices[1:], notices + [(2, issue)]):
                self.assertIsNone(penalties(partial, [v])[0].penalty)
            self.assertIsNone(penalties(notices, [(12, *v[1:])])[0].penalty)
            self.assertEqual(penalties(notices, [v, (11, 21000, 41000, f)]), [f, f])

    def test_label_isolation(self):
        visit = {
            "session": 1,
            "driver": 1,
            "lap": 1,
            "exit_proxy_ms": 1250,
            "lane_ms": 1250,
            "recorded_ms": 5000,
            "inferred_ms": 100,
        }
        d = {
            "metadata": {"session": 1},
            "visits": [visit],
            "samples": {"1": {"car_data": trace(40, 0, 0, 0, 30, 0)}},
            "openf1": {"race_control": []},
        }
        before = p.infer(d)
        self.assertEqual(before[0].duration_ms, 750)
        visit.update(recorded_ms=None, inferred_ms=9999)
        self.assertEqual(before, p.infer(d))
        self.assertEqual(p.metrics(p.evaluate(d))["paired"], 0)
        d["visits"].append(visit)
        with self.assertRaises(ValueError):
            p.infer(d)

    def test_random_invariants(self):
        rng = random.Random(547)
        accepted = 0
        for _ in range(10000):
            t = 0
            rows = [(0, 40)]
            for _ in range(rng.randrange(1, 32)):
                t += rng.choice([100, 250, 300, 600, 910, 1300])
                rows.append((t, rng.choice([0, 0, 0, 1, 2, 7, 60])))
            rows.append((t + 250, 40))
            f = detect(rows, 0, t + 500)
            if f.duration_ms is not None:
                accepted += 1
                self.assertTrue(
                    500 <= f.lower_ms <= f.duration_ms <= f.upper_ms <= t + 500
                )
                self.assertLessEqual(f.max_gap_ms, 1250)
                self.assertEqual(
                    f,
                    detect(
                        [(a + 10**12, v) for a, v in rows], 10**12, t + 500 + 10**12
                    ),
                )
            else:
                self.assertIsNone(f.lower_ms)
                self.assertIsNone(f.upper_ms)
        self.assertGreater(accepted, 50)

    def test_publication(self):
        p.frozen()

        def read(name):
            with (p.OUT / name).open() as f:
                return list(csv.DictReader(f))

        sessions = read("sessions.csv")
        self.assertEqual({int(r["session"]) for r in sessions}, set(p.DEV + p.TEST))
        for s in sessions:
            self.assertEqual(
                int(s["visits"]),
                sum(
                    int(r["count"])
                    for r in read("decisions.csv")
                    if r["session"] == s["session"]
                ),
            )
        for split in ("development", "test"):
            for field in ("visits", "labels", "paired", "common", "sum_ms", "over_1s"):
                self.assertEqual(
                    *[
                        sum(int(r[field]) for r in rows if r["split"] == split)
                        for rows in (sessions, read("quality.csv"))
                    ]
                )

import unittest

import pandas as pd

from pitwall.models.multi_race import (FEATURES, TRAIN, VALIDATION, TEST, fit, load_sessions,
                        make_pairs, select, evaluate)


class MultiRaceTests(unittest.TestCase):
    def setUp(self):
        self.rows = pd.DataFrame(dict(session_key=[1, 1, 1, 2], driver_number=[4]*4,
                                 lap_number=[10, 14, 15, 20], age=[11, 2, 3, 8],
                                 stint_number=[1, 2, 2, 2], compound=["HARD"]+["MEDIUM"]*3,
                                 lap_duration=[96, 97, 95, 94]))

    def test_exact_horizon_and_weekend_boundary(self):
        pairs = make_pairs(self.rows)
        self.assertEqual(len(pairs), 1)
        self.assertEqual(pairs.iloc[0].change, -1)
        self.assertEqual(pairs[FEATURES].iloc[0].tolist(), [-11, 3, 0, 1, 0])

    def test_no_target_in_features(self):
        original = make_pairs(self.rows)
        self.rows.loc[2, "lap_duration"] += 30
        changed = make_pairs(self.rows)
        pd.testing.assert_frame_equal(original[FEATURES], changed[FEATURES])
        self.assertNotEqual(original.change.iloc[0], changed.change.iloc[0])

    def test_different_driver(self):
        self.rows.loc[2, "driver_number"] = 8
        self.assertTrue(make_pairs(self.rows).empty)

    def test_overlap_guard(self):
        with self.assertRaises(ValueError):
            select(self.rows, self.rows)

    def test_chronological_races(self):
        self.assertEqual((*TRAIN, VALIDATION, TEST), (9472, 9480, 9488, 9496, 9673, 9507))
        train = load_sessions(TRAIN)
        valid = load_sessions([VALIDATION])
        test = load_sessions([TEST])
        self.assertEqual((len(train), len(valid), len(test)), (2491, 636, 788))
        winner = select(train, valid).index[0]
        model = fit(pd.concat([train, valid]), winner)
        out = evaluate(model, test)
        self.assertFalse(out.forecast.isna().any())
        self.assertAlmostEqual(out.model_error.mean(), 4.6764, places=3)

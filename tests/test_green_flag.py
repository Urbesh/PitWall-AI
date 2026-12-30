import unittest

import pandas as pd
from pitwall.models.green_flag import (TRAIN, VALIDATION, IMOLA, green_only, load_green, validate,
                        train_model, forecast, features, evaluate_green)


class GreenTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.train = load_green(TRAIN)
        cls.valid = load_green([VALIDATION])

    def test_historical_filter(self):
        sample = pd.concat([self.train.iloc[:1]]*5, ignore_index=True)
        sample.loc[1, "stop"] = True
        sample.loc[2, "status"] = "UNKNOWN"
        sample.loc[3, "status"] = "SC"
        sample.loc[4, "age_end"] += 1
        self.assertEqual(len(green_only(sample)), 1)

    def test_inputs(self):
        row = pd.DataFrame(dict(compound=["MEDIUM"], age=[5]))
        x = features(row, True)
        self.assertEqual(x.MEDIUM_age2.item(), .25)
        self.assertEqual(x.HARD.item(), 0)
        self.assertEqual(len(features(row, False).columns), 6)

    def test_no_future_fields_needed(self):
        model = train_model(self.train, "Huber quadratic")
        now = self.valid[["age", "compound", "lap_duration"]]
        pd.testing.assert_series_equal(forecast(model, now), forecast(model, self.valid))

    def test_race_split(self):
        with self.assertRaises(ValueError):
            validate(self.train, self.train)
        self.assertFalse(set(self.train.session_key) & {9507, VALIDATION, IMOLA})
        self.assertEqual((len(self.train), len(self.valid)), (2013, 407))

    def test_holdout(self):
        test = load_green([IMOLA])
        winner = validate(self.train, self.valid).drop("Repeat current lap").idxmin()
        model = train_model(pd.concat([self.train, self.valid]), winner)
        results, summary = evaluate_green(model, test)
        self.assertEqual(len(results), 878)
        self.assertTrue(pd.isna(summary.loc["SOFT", "model_s"]))
        self.assertAlmostEqual(summary.loc["ALL", "model_s"], .5255, places=3)

import unittest
import pandas as pd

from pitwall.strategy.simulator import State, simulate
from pitwall.models.tyre_model import design, fit_pace, split_laps, evaluate, prepare, fetch


class TyreTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = prepare(fetch("laps"), fetch("stints"))
        cls.train, cls.test = split_laps(cls.rows)

    def test_age_columns(self):
        x = design(self.train)
        self.assertTrue((x.hard_age + x.soft_age == self.train.age).all())
        self.assertTrue((x.hard_age * x.soft_age == 0).all())
        self.assertNotIn("lap_duration", x)
        self.assertNotIn("lap_end", x)

    def test_future_times_cannot_change_fit(self):
        changed = self.rows.copy()
        changed.loc[changed.lap_number > 32, "lap_duration"] += 100
        self.assertEqual(fit_pace(self.train)[1], fit_pace(split_laps(changed)[0])[1])

    def test_unknown_compound(self):
        with self.assertRaises(ValueError):
            design(self.test.assign(compound="MEDIUM"))

    def test_same_laps(self):
        model, _ = fit_pace(self.train)
        predictions, scores = evaluate(self.train, self.test, model)
        self.assertEqual(len(predictions), 423)
        self.assertFalse(predictions.isna().any().any())
        self.assertTrue(self.train.lap_number.max() < self.test.lap_number.min())
        self.assertAlmostEqual(scores.loc["ALL", "learned"], .3621, places=4)

    def test_simulator_matches_regression_when_anchored(self):
        model, pace = fit_pace(self.train)
        x = design(pd.DataFrame(dict(driver_number=[1]*3, lap_number=[33,34,35],
                                    compound=["HARD","SOFT","SOFT"], age=[15,0,1])))
        expected = model.predict(x.reindex(columns=model.feature_names_in_, fill_value=0))
        run = simulate(State(32, 15, expected[0], 24), 33, pace, finish=35)
        for actual, predicted in zip(run.driving_s, expected):
            self.assertAlmostEqual(actual, predicted)

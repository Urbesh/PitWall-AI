import unittest
import pandas as pd
from pitwall.data.collect import prepare
from pitwall.analysis.features import make_features, HISTORY, BASE


class TestFeatures(unittest.TestCase):
    def setUp(self):
        self.laps = pd.DataFrame([
            dict(driver_number=car, lap_number=lap, lap_duration=90 + car + lap,
                 is_pit_out_lap=False)
            for car in [1, 16] for lap in range(1, 19)
        ])
        self.stints = pd.DataFrame([
            dict(driver_number=car, stint_number=stint, lap_start=start,
                 lap_end=start+8, compound="SOFT", tyre_age_at_start=3)
            for car in [1, 16] for stint, start in [(1, 1), (2, 10)]
        ])

    def build(self):
        return make_features(prepare(self.laps, self.stints))

    def test_resets_and_values(self):
        data = self.build()
        self.assertEqual(data.groupby(["driver_number","stint_number"]).lap_number.min().tolist(),
                         [5,14,5,14])
        row = data.iloc[0]
        self.assertEqual(row.age, 7)
        self.assertEqual(row.mean_3, 94)
        self.assertEqual(row.trend_3, 1)
        self.assertAlmostEqual(row.spread_3, (2/3)**0.5)

    def test_missing_lap_resets_window(self):
        self.laps = self.laps[self.laps.lap_number != 4]
        self.assertEqual(self.build().lap_number.min(), 8)

    def test_no_current_or_future_time_in_inputs(self):
        before = self.build().query("lap_number == 5")
        self.laps.loc[self.laps.lap_number >= 5, "lap_duration"] += 30
        after = self.build().query("lap_number == 5")
        pd.testing.assert_frame_equal(before[BASE + HISTORY], after[BASE + HISTORY])
        self.assertTrue((before.lap_duration != after.lap_duration).all())

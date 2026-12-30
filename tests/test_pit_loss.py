import unittest

import pandas as pd

from pitwall.analysis.pit_loss import estimate_losses


class PitLossTests(unittest.TestCase):
    def setUp(self):
        self.laps = pd.DataFrame(dict(driver_number=[1]*8, lap_number=range(2, 10),
            lap_duration=[98, 98, 115, 102, 116, 96, 95, 96],
            is_pit_out_lap=[False]*4 + [True] + [False]*3))
        self.pits = pd.DataFrame([dict(driver_number=1, lap_number=5, lane_duration=25)])

    def test_distinct_medians_and_pair(self):
        result = estimate_losses(self.laps, self.pits)
        self.assertEqual(result.loss_s.iloc[0], 24)

    def test_gap(self):
        result = estimate_losses(self.laps.drop(2), self.pits)
        self.assertEqual(result.status.iloc[0], "missing timing")

    def test_wrong_out_lap(self):
        self.laps["is_pit_out_lap"] = False
        result = estimate_losses(self.laps, self.pits)
        self.assertEqual(result.status.iloc[0], "unexpected out-lap")

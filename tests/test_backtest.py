import unittest
from unittest.mock import patch

import pandas as pd

from pitwall.evaluation.backtest import inputs, observations, recommend, reveal, costs, summarize, timing
from pitwall.strategy.hybrid import trace, Settings


class ReplayTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.typical, cls.biases, cls.model = inputs()
        cls.rows, cls.laps, cls.periods = observations(9550, cls.typical)
        cls.row = cls.rows.query("driver_number == 1 and lap_number == 43")

    def test_repeat_lesson16(self):
        locked = recommend(self.row, self.model, self.biases)
        self.assertNotIn("actual_box", locked)
        self.assertEqual(locked.hybrid_box.item(),50)
        self.assertEqual(locked.tyre_box.item(),49)
        self.assertAlmostEqual(locked.prediction_s.item(),70.9765603)
        scored = reveal(9550,locked,self.laps,self.periods)
        self.assertEqual(scored.actual_box.item(),51)
        self.assertEqual(scored.offset.item(),-1)

    def test_cost_matches_replay(self):
        r = self.row.iloc[0]
        for plan in [(("HARD",50),("MEDIUM",71)),(("HARD",49),("SOFT",59),("MEDIUM",71))]:
            cfg = Settings()
            baseline, expected = costs(r,plan,.15,.08,cfg)
            laps = trace(self.row,.23,plan,cfg)
            self.assertAlmostEqual(expected,laps.driving_s.sum()+laps.pit_s.sum())
            self.assertAlmostEqual(baseline,laps.baseline_s.sum()+laps.pit_s.sum())

    def test_cutoff(self):
        now = self.row.decision.item()
        def truncated(session, endpoint):
            df = timing(session,endpoint)
            if endpoint == "laps":
                end = pd.to_datetime(df.date_start,format="mixed",utc=True)+pd.to_timedelta(df.lap_duration,unit="s")
                return df[end <= now].copy()
            if endpoint == "stints":
                return df[df.lap_start<=43].assign(lap_end=43)
            return df[df.date<=now].copy()
        with patch("pitwall.evaluation.backtest.timing", side_effect=truncated):
            rows,_,_ = observations(9550,self.typical)
        limited = rows.query("driver_number == 1 and lap_number == 43")
        pd.testing.assert_frame_equal(recommend(limited,self.model,self.biases),
                                      recommend(self.row,self.model,self.biases))

    def test_future_pit_not_scored_as_clear(self):
        rows,laps,periods = observations(9590,self.typical)
        locked = recommend(rows.query("driver_number==4 and lap_number==30"),self.model,self.biases)
        scored = reveal(9590,locked,laps,periods)
        self.assertTrue(scored.target_s.isna().all())
        self.assertEqual(summarize(scored)["actual_soon"],1)

import unittest

import pandas as pd
import numpy as np
from pitwall.strategy.hybrid import (snapshot,predict_delta,trace,catalogue,risk,Settings,design,DATA)


class HybridTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.row = snapshot()
        cls.delta = predict_delta(cls.row)
        cls.table = catalogue(cls.row,cls.delta)

    def test_observed_inputs(self):
        r = self.row.iloc[0]
        self.assertLessEqual(r.field_at,r.decision)
        self.assertLessEqual(r.gap_at,r.decision)
        self.assertEqual(r.age,19)
        self.assertNotIn("lap_end", self.row)
        previous = pd.read_csv(DATA/"austria_predictions.csv").query("driver_number==1 and lap_number==43")
        self.assertAlmostEqual(r.lap_duration + self.delta, previous.XGBoost.item(), places=5)

    def test_model_and_reset(self):
        plan = (("HARD",50),("MEDIUM",71))
        d = trace(self.row,self.delta,plan,Settings()).set_index("lap")
        self.assertAlmostEqual(d.loc[48,"driving_s"],self.row.lap_duration.item()+self.delta)
        self.assertEqual(d.loc[51,"age"],0)
        self.assertEqual(d.loc[51:,"weight"].sum(),0)
        self.assertEqual(d.pit_s.sum(),21)
        self.assertEqual(len(d),28)
        other = trace(self.row,self.delta+1,plan,Settings())
        self.assertAlmostEqual(other.driving_s.sum()-d.driving_s.sum(),d.weight.sum())

    def test_inventory_and_finishing(self):
        self.assertEqual(len(self.table),1046)
        for plan in self.table.plan:
            self.assertEqual(plan[-1][1],71)
            self.assertLessEqual(plan[0][1],59)
            self.assertEqual(len(set(t for t,n in plan[1:])),len(plan)-1)

    def test_paired_replay(self):
        r = risk(self.table,[-.2,.3],trials=100)
        self.assertAlmostEqual(r.best_share_pct.sum(),100)
        self.assertTrue(r.mean_regret_s.ge(0).all())
        pd.testing.assert_frame_equal(r,risk(self.table,[-.2,.3],trials=100))

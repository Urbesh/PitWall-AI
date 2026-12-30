import unittest
import pandas as pd
import numpy as np

from pitwall.evaluation.lifespan import (survival, stint_sample, penalty, calibrate, metrics,
                      HOLDOUT, DEVELOPMENT, RACES)


class LifespanTests(unittest.TestCase):
    def test_delayed_entry_and_censoring(self):
        d = pd.DataFrame(dict(compound=["HARD"]*3, entry=[0,0,2],
                              exit=[1,3,4],event=[True,False,True]))
        c = survival(d)
        self.assertEqual(c.at_risk.tolist(), [2,1,2,1])
        self.assertEqual(c.survival.tolist(), [.5,.5,.5,0])

    def test_calendar_and_last_stint(self):
        self.assertFalse(set(HOLDOUT) & (set(DEVELOPMENT)|set(RACES)))
        d = stint_sample()
        self.assertEqual(len(d),448)
        self.assertFalse(d.groupby(["session_key","driver_number"]).tail(1).event.any())
        c = survival(d)
        self.assertTrue(c.groupby("compound").survival.diff().dropna().le(0).all())
        self.assertTrue(c.survival.between(0,1).all())

    def test_reset(self):
        prefix = {"HARD":np.r_[0,np.arange(10).cumsum()], "SOFT":np.r_[0,np.arange(10).cumsum()]}
        self.assertEqual(penalty((("HARD",6),("SOFT",9)),4,2,prefix),3+4+0+1+2)

    def test_holdout_guard(self):
        with self.assertRaises(ValueError):
            calibrate(pd.DataFrame({"race":["Baku"]}))

    def test_coverage_and_missing_stop(self):
        d = pd.DataFrame(dict(decision_scored=[True]*3,fixed_feasible=[1,0,2],
            actual_soon=[True,True,False],lap=[25]*3,adaptive=[30,26,np.nan]))
        self.assertEqual(metrics(d,"adaptive")["n"],2)
        self.assertEqual(metrics(d,"adaptive",shared=False)["tp"],2)

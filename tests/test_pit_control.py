import unittest
import pandas as pd
from pitwall.analysis.pit_control import classify, collect_stops, summarize, scenario
from pitwall.strategy.simulator import State


class PitControlTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.stops = collect_stops()

    def test_partial_and_exact_boundaries(self):
        windows = pd.DataFrame(dict(start=[0,1,2,3,5],end=[2,4,5,6,7],
                                    duration_sector_3=[1]*5,duration_sector_1=[1]*5))
        periods = pd.DataFrame([dict(start=2,end=5,kind="SC")])
        self.assertEqual(classify(windows, periods)["mode"].tolist(),
                         ["GREEN","TRANSITION","SC","TRANSITION","GREEN"])

    def test_snapshot(self):
        self.assertEqual(len(self.stops),334)
        used = self.stops.query("reason == 'used'")
        self.assertTrue(used.peers.between(3,5).all())
        self.assertTrue(used.loss_s.lt(0).any())
        self.assertEqual(summarize(self.stops).stops.tolist(),[263,2,32])
        self.assertAlmostEqual(summarize(self.stops).loc["SC","median_saving_s"],3.328)

    def test_china(self):
        row = self.stops.query("race == 'China' and driver == 4 and lap == 22").iloc[0]
        self.assertEqual(row["mode"],"VSC")
        self.assertAlmostEqual(row.loss_s, 19.608)
        self.assertNotIn("4", row.peer_ids.split())

    def test_scenario(self):
        state = State(20, 6, 99.0, 25)
        runs = [scenario(state,21,self.stops,"China",m,finish=25) for m in ["GREEN","SC"]]
        self.assertAlmostEqual(runs[0].elapsed_s.iloc[-1]-runs[1].elapsed_s.iloc[-1],1.7535)
        self.assertEqual(state.pit_loss_s,25)
        with self.assertRaises(ValueError):
            scenario(state,21,self.stops,"Miami","VSC")

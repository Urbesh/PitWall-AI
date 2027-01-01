import unittest
from collections import Counter

from fastapi.testclient import TestClient
from pitwall.api.main import app


class Seasons(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = cls.enterClassContext(TestClient(app))

    def test_every_gp(self):
        races = self.client.get("/races?all_seasons=true").json()
        self.assertEqual(Counter(r["year"] for r in races), {2023:22,2024:24,2025:24})
        self.assertEqual(len({r["session_key"] for r in races}),70)
        self.assertEqual(sum(r["strategy_model"] for r in races),5)
        for race in races:
            key = race["session_key"]
            with self.subTest(key=key):
                params = {"session_key":key}
                board = self.client.get("/weekend",params={"archive":key}).json()
                self.assertEqual(board["session"],key)
                self.assertIn("advice",board)
                self.assertEqual(board["finish"],race["laps"])
                cars = self.client.get("/replay", params=params).json()
                self.assertGreater(len(cars), 10)
                for car in cars:
                    laps = car["laps"]
                    self.assertTrue(laps)
                    self.assertTrue(all(0<=l["start_ms"]<l["end_ms"] for l in laps))
                    self.assertTrue(all(a["end_ms"]<=b["start_ms"] and a["lap"]<b["lap"]
                                        for a,b in zip(laps,laps[1:])))
                trace = self.client.get("/outline",params=params).json()["points"]
                self.assertGreaterEqual(len(trace),90)
                self.assertTrue(all(0<x<600 and 0<y<350 for x,y in trace))
                grid = self.client.get("/simulate",params=params).json()
                self.assertGreaterEqual(len(grid),2)
                self.assertEqual(len(set(d["lap"] for d in grid)),1)
                self.assertTrue(all(d["code"] and d["team"] and d["age"]>0 for d in grid))
                start = grid[0]["lap"]
                result = self.client.post("/simulate",json=dict(params,focus=grid[0]["number"],
                                          opponent=grid[1]["number"],trials=100)).json()
                self.assertIn(result["recommended_lap"],range(start+1,start+5))
                self.assertLessEqual(start+5,race["laps"])
                report = self.client.get("/backtest",params=params).json()
                self.assertGreater(report["rolling_n"],0)
                self.assertEqual(report["n"]==0,report["model"] is None)
                self.assertTrue(race["pit_data"] or not report["calls"])

    def test_wrong_session(self):
        for k in [9086, 9900, -1, 999999]:
            for url in ("/backtest","/replay","/outline","/simulate"):
                self.assertEqual(self.client.get(url,params={"session_key":k}).status_code,404)
            self.assertEqual(self.client.post("/simulate",json={"session_key":k}).status_code,
                             422 if k<0 else 404)

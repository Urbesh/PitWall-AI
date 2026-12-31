import json
import unittest
from unittest.mock import patch
from fastapi.testclient import TestClient

from pitwall.api.main import app
from pitwall.api.weekend import recording, snapshot, stamp
from pitwall.strategy.live import advise


def austria(at="13:53:51"):
    data, _ = recording()
    return dict(snapshot(data, stamp("2024-06-30T"+at+"Z")), state="live", session=9550, race=True)


class LiveStrategyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = cls.enterClassContext(TestClient(app))
        cls.board = austria()

    def test_matches_frozen_backtest_at_lap_43(self):
        call = advise(self.board, 1, 71, 21, app.state)
        self.assertEqual((call["lap"],call["target"]), (43,48))
        self.assertAlmostEqual(call["pace"], 70.976560325, places=3)
        self.assertEqual(call["plan"]["feasible"], 1046)
        self.assertEqual(call["plan"]["box"], 50)
        self.assertEqual(call["plan"]["stints"], (("HARD",50),("MEDIUM",71)))
        self.assertEqual(call, advise(self.board, 1, 71, 21, app.state))

    def test_no_future_features(self):
        data, _ = recording()
        at = stamp("2024-06-30T13:53:51Z")
        reduced = dict(data)
        for key in ("race_control","intervals","position","weather","pit"):
            reduced[key] = [r for r in data[key] if stamp(r["date"])<=at]
        reduced["laps"] = [r for r in data["laps"] if r.get("lap_duration") and r.get("date_start")
                           and stamp(r["date_start"])+r["lap_duration"]<=at]
        reduced["stints"] = [dict(s,lap_end=999) for s in data["stints"]]
        self.assertEqual(snapshot(reduced,at)["_inputs"], self.board["_inputs"])

    def test_missing_data_and_stale(self):
        for condition in ({"state":"stale"}, {"rain":1}, {"rain":None}, {"control":"RED"},
                          {"control":"YELLOW"}, {"race":False}, {"_inputs":{}}):
            result = advise(dict(self.board,**condition),1,71,22,app.state)
            self.assertEqual(list(result), ["reason"])
        for finish in [None, 40, 47]:
            self.assertIn("reason", advise(self.board,1,finish,22,app.state))

    def test_neutralisation_uses_no_green_forecast(self):
        self.assertEqual(austria("14:18:00")["control"],"YELLOW")
        self.assertEqual(austria("14:20:45")["control"],"VSC")
        self.assertEqual(austria("14:21:22")["control"],"CLEAR")
        for control, loss in [("SC",12),("VSC",14)]:
            with patch.object(app.state.model,"predict",side_effect=AssertionError):
                call = advise(dict(self.board,control=control),1,71,20,app.state)
            self.assertNotIn("pace",call)
            self.assertEqual(call["next_loss"],loss)
            self.assertNotIn("stability",call["plan"])

    def test_scenario_changes_plan_and_rival(self):
        board = austria("13:36:00")
        normal = advise(board,4,71,22,app.state)
        self.assertEqual(normal["duel"]["rival"],"VER")
        self.assertLess(normal["duel"]["undercut"],normal["duel"]["overcut"])
        change = advise(self.board,1,71,22,app.state,"SC")
        self.assertEqual(change["plan"]["box"],44)
        self.assertNotIn("duel",change)
        self.assertLessEqual(change["plan"]["stability"],100)

    def test_live_route_guards_and_session_binding(self):
        with patch("pitwall.api.weekend.feed.current",return_value=self.board):
            for query in ("loss=0","finish=101","scenario=RED","driver=-1"):
                self.assertEqual(self.client.get("/weekend?"+query).status_code,422)
            for session in (9550, 1234):
                response = self.client.get(f"/weekend?session={session}&driver=1&finish=71")
                result = response.json()
                self.assertNotIn("_inputs",result)
                self.assertEqual("pace" in result["advice"], session==9550)
                self.assertEqual(response.headers["cache-control"],"no-store")
        with patch("pitwall.api.weekend.feed.current",return_value=dict(self.board,state="stale")):
            self.assertNotIn("advice",self.client.get("/weekend").json())

    def test_demo_all_drivers(self):
        board = austria("13:36:00")
        for car in board["cars"]:
            result = advise(board,car["number"],71,22,app.state)
            json.dumps(result,allow_nan=False)
            if result.get("plan"):
                plan = result["plan"]
                self.assertTrue(0 <= plan["stability"] <= 100)
                if plan["box"]:
                    lo, hi = plan["window"]
                    self.assertTrue(car["lap"] < lo <= plan["box"] <= hi < 71)

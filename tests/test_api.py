import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
from pitwall.api.main import app

POINT = dict(session_key=9550, driver_number=1, lap_number=43)


class TestAPI(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.enterClassContext(patch("requests.get", side_effect=AssertionError("Unexpected download")))
        cls.client = cls.enterClassContext(TestClient(app))

    def test_ready(self):
        self.assertEqual(self.client.get("/health").json()["replay_sessions"], 70)
        self.assertGreaterEqual(self.client.get("/health").json()["sensor_sessions"], 5)
        self.assertEqual(self.client.get("/docs").status_code, 200)
        paths = self.client.get("/openapi.json").json()["paths"]
        self.assertEqual(len(paths), 12)
        self.assertIn("/weekend/sessions", paths)
        self.assertIn("/weekend", paths)

    def test_discovery(self):
        races = self.client.get("/races").json()
        self.assertEqual(len(races), 13)
        for race in races:
            drivers = self.client.get("/drivers", params={"session_key": race["session_key"]}).json()
            self.assertTrue(drivers)
            self.assertEqual(any(d["eligible_laps"] for d in drivers), race["replay_available"])
            if race["session_key"] == 9550:
                self.assertIn(43, next(d["eligible_laps"] for d in drivers if d["driver_number"] == 1))

    def test_forecast(self):
        data = self.client.post("/predict", json=POINT).json()
        self.assertEqual(data["target_lap"], 48)
        self.assertTrue(all(34 <= r["lap"] <= 43 for r in data["history"]))
        self.assertEqual(data["history"][-1], {"lap": 43, "seconds": data["current_s"]})
        self.assertAlmostEqual(data["predicted_s"], 70.97656, places=4)
        self.assertAlmostEqual(data["current_s"] + data["delta_s"], data["predicted_s"])

    def test_strategy(self):
        data = self.client.post("/strategy", json=POINT).json()
        self.assertEqual(data["feasible_plans"], 1046)
        self.assertEqual(data["next_stop_lap"], 50)
        self.assertEqual(data["stints"][-1], {"compound": "MEDIUM", "end_lap": 71})

    def test_no_plan(self):
        point = dict(session_key=9566, driver_number=18, lap_number=42)
        self.assertEqual(self.client.post("/strategy", json=point).status_code, 409)

    def test_bad_checkpoint(self):
        self.assertEqual(self.client.get("/drivers?session_key=123").status_code, 404)
        for route in ("/predict", "/strategy"):
            for change in (dict(session_key=9472), dict(driver_number=999), dict(lap_number=44)):
                self.assertEqual(self.client.post(route, json=POINT | change).status_code, 404)
            for change in (dict(lap_number=0), dict(actual_s=70), dict(driver_number=True)):
                self.assertEqual(self.client.post(route, json=POINT | change).status_code, 422)

    def test_duel(self):
        body = {"trials": 500, "seed": 7}
        result = self.client.post("/simulate", json=body).json()
        self.assertEqual(result, self.client.post("/simulate", json=body).json())
        options = result["outcomes"]
        self.assertEqual([r["box_lap"] for r in options], [26, 27, 28, 29])
        self.assertEqual(result["recommended_lap"], max(options, key=lambda r: r["ahead_pct"])["box_lap"])
        for row in options:
            self.assertAlmostEqual(row["ahead_pct"] + row["tie_pct"] + row["behind_pct"], 100)

    def test_focus_duel(self):
        grid = self.client.get("/simulate").json()
        self.assertEqual(len({d["number"] for d in grid}), 20)
        def duel(a, b):
            return self.client.post("/simulate", json={"focus":a, "opponent":b, "gap_ms":0})
        for a,b in ((4,4),(4,999),(None,4),(4,None),(True,4)):
            self.assertEqual(duel(a,b).status_code, 422)
        first, reverse = duel(4,1).json(), duel(1,4).json()
        self.assertNotEqual(first["outcomes"], reverse["outcomes"])
        self.assertGreater(reverse["outcomes"][0]["ahead_pct"],first["outcomes"][0]["ahead_pct"])

    def test_duel_validation(self):
        for body in ({"trials": 50001}, {"ver_prob": [.2]*4}, {"seed": -1}, {"trials": 0}):
            self.assertEqual(self.client.post("/simulate", json=body).status_code, 422)

    def test_scores(self):
        data = self.client.get("/backtest").json()
        self.assertEqual(data["pace_and_strategy"][0]["race"], "Austria")
        self.assertIn("Held out", {item["race"] for item in data["tyre_limits"]})

    def test_replay(self):
        for session in (9550, 9566, 9590, 9598, 9606):
            cars = self.client.get(f"/replay?session_key={session}").json()
            drivers = self.client.get(f"/drivers?session_key={session}").json()
            expected = {d["driver_number"]: d["eligible_laps"] for d in drivers}
            self.assertEqual(set(expected), {c["number"] for c in cars})
            for car in cars:
                laps = car["laps"]
                self.assertTrue(all(0 <= r["start_ms"] < r["end_ms"] for r in laps))
                self.assertTrue(all(a["end_ms"] <= b["start_ms"] for a,b in zip(laps,laps[1:])))
                self.assertEqual(expected[car["number"]], [r["lap"] for r in laps if r["checkpoint"]])
        self.assertEqual(self.client.get("/replay?session_key=9086").status_code, 404)

    def test_replay_crossing(self):
        cars = self.client.get("/replay").json()
        car = next(c for c in cars if c["number"] == 1)
        lap = next(r for r in car["laps"] if r["lap"] == 43)
        self.assertEqual(lap["end_ms"], 3048318)
        self.assertTrue(lap["checkpoint"])
        self.assertEqual(lap["compound"], "HARD")
        self.assertTrue(any(r["pit"] for r in car["laps"]))

    def test_telemetry(self):
        from bisect import bisect_right
        self.assertEqual(self.client.get("/telemetry?session_key=9086").status_code, 404)
        for session in (9550,9566,9590,9598,9606):
            response = self.client.get(f"/telemetry?session_key={session}")
            self.assertEqual(response.status_code, 200)
            data = response.json()
            self.assertEqual(data["session"],session)
            self.assertGreater(len(data["track"]),100)
            self.assertTrue(all(0<=x<=600 and 0<=y<=350 for x,y in data["track"]))
            for car in self.client.get(f"/replay?session_key={session}").json():
                trace = data["cars"][str(car["number"])]
                for key in ("xy","sensors"):
                    values = trace[key]
                    self.assertTrue(values)
                    self.assertTrue(all(a[0]<b[0] for a,b in zip(values,values[1:])))
            if session==9550:
                readings = data["cars"]["1"]["sensors"]
                i = bisect_right(readings,3048318,key=lambda r:r[0])
                self.assertEqual(readings[i-1],[3048173,277,100,0,7,11014])

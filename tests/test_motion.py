"""Regression coverage for replay motion across the calendar."""
import unittest

from fastapi.testclient import TestClient
from pitwall.api.main import app


class Motion(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = cls.enterClassContext(TestClient(app))

    def test_perez_return(self):
        cars = self.client.get("/replay?session_key=9173").json()
        car = next(c for c in cars if c["number"] == 11)
        garage = next(v for v in car["visits"] if v["kind"] == "IN GARAGE")
        self.assertEqual(garage["end"]-garage["entry"], 2485900)
        self.assertLess(garage["entry"], 1800000)
        self.assertGreater(garage["end"], 3900000)
        self.assertTrue(car["retired"])
        self.assertTrue(car["laps"][-1]["out"])

    def test_calendar_motion(self):
        races = self.client.get("/races?all_seasons=true").json()
        self.assertEqual(len(races), 70)
        for race in races:
            key = race["session_key"]
            with self.subTest(session=key):
                cars = self.client.get("/replay", params={"session_key": key}).json()
                self.assertTrue(any(c["visits"] for c in cars))
                for car in cars:
                    one, two = car["splits"]
                    self.assertTrue(0 < one < two < 1)
                    laps, visits = car["laps"], car["visits"]
                    last = laps[0]["start_ms"]
                    for v in visits:
                        self.assertTrue(last <= v["entry"] < v["end"] <= laps[-1]["end_ms"])
                        self.assertTrue(0 <= v["hold"] < v["end"]-v["entry"])
                        last = v["end"]
                    for lap in laps:
                        if lap["end_ms"]-lap["start_ms"] > 300000:
                            self.assertTrue(any(v["kind"] in ("IN GARAGE", "RED FLAG")
                                                and v["entry"] < lap["end_ms"]
                                                and v["end"] > lap["start_ms"] for v in visits),
                                            (key, car["number"], lap))

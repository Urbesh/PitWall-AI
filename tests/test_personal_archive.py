import json
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
import requests

from pitwall.api.main import app
from pitwall.api import weekend as w
from pitwall.api.archive import catalog, recording


class PersonalAccess(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)

    def test_bearer_is_request_scoped(self):
        seen = []
        def read(source):
            seen.append((source.token, source.username, source.password))
            return {"state": "waiting"}
        with patch.object(w.Source, "read", read), patch.object(w.feed, "current", return_value={"state":"offline"}):
            for secret in ("first-test", "another-test"):
                r = self.client.get("/weekend", headers={"Authorization":"Bearer "+secret})
                self.assertEqual(r.json(), {"state":"waiting"})
                self.assertIn("no-store", r.headers["cache-control"])
                self.assertEqual(r.headers["vary"], "Authorization")
            self.assertEqual(self.client.get("/weekend").json()["state"], "offline")
        self.assertEqual(seen, [("first-test",None,None), ("another-test",None,None)])

    def test_provider_errors_private(self):
        for status in (401, 403, 429, 500):
            response = requests.Response()
            response.status_code = status
            with patch.object(w.Source, "read", side_effect=requests.HTTPError("secret", response=response)):
                r = self.client.get("/weekend", headers={"Authorization":"Bearer test"})
                self.assertEqual(r.status_code, status if status != 500 else 502)
                self.assertNotIn("secret", r.text)
        with patch.object(w.Source, "read") as read:
            for value in ("Basic abc", "Bearer abc def", "Bearer "+"a"*4097):
                self.assertEqual(self.client.get("/weekend", headers={"Authorization":value}).status_code,401)
            self.assertEqual(self.client.get("/weekend?demo=true",headers={"Authorization":"Bearer test"}).status_code,400)
            read.assert_not_called()

    def test_stale_feed_does_not_predict(self):
        with patch.object(w.Source, "read", return_value=dict(state="live",end=1e11,last_signal=1,cars=[{"number":1}])):
            r = self.client.get("/weekend",headers={"Authorization":"Bearer example"})
            self.assertEqual(r.json()["state"], "stale")
            self.assertNotIn("advice", r.json())


class Archive(unittest.TestCase):
    def test_coverage(self):
        sessions = [s for s in catalog().values() if not s["is_cancelled"]]
        self.assertEqual(len(sessions),350)
        for year,count in ((2023,22),(2024,24),(2025,24)):
            self.assertEqual(sum(s["year"] == year and s["session_name"]=="Race" for s in sessions), count)
        for s in sessions:
            data = recording(s["session_key"])
            self.assertTrue(data["drivers"] and data["session_result"])
            if s["session_key"] != 9900:
                self.assertTrue(data["laps"])

    def test_replay_and_personal_inference(self):
        with TestClient(app) as client:
            self.assertEqual(client.get("/weekend?archive=9086").status_code,404)
            self.assertEqual(client.get("/weekend?archive=-1").status_code,404)
            self.assertEqual(client.get("/weekend?archive=9550&checkpoint=0").status_code,422)
            for key in (7953,9550,9693,9839,9900):
                b = client.get(f"/weekend?archive={key}").json()
                self.assertEqual(b["session"],key)
                self.assertNotIn("_inputs",b)
                self.assertTrue(b["cars"])
                if key==9900:
                    self.assertAlmostEqual(b["cars"][0]["best"],101.117)
                else:
                    self.assertLessEqual(max(c["lap"] for c in b["cars"]),b["checkpoint"])
            board = w.demo_snapshot(int(w.time.monotonic()//2))
            live = dict(board,state="live",last_signal=w.time.time(),end=w.time.time()+600)
            with patch.object(w.Source,"read",return_value=live):
                r=client.get("/weekend?finish=71&session=9550",headers={"Authorization":"Bearer example"})
                self.assertIn("plan",r.json()["advice"])
                self.assertNotIn("_inputs",r.json())
            archive=client.get("/weekend?archive=9550&checkpoint=43&driver=1").json()
            self.assertIn("plan",archive["advice"])
            self.assertNotIn("result",archive["cars"][0])
            json.dumps(archive,allow_nan=False)

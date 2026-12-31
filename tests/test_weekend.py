from datetime import datetime, timezone
import os
import time
import unittest
from unittest.mock import Mock, patch

import requests
from fastapi import Response

from pitwall.api import weekend as w


def iso(t):
    return datetime.fromtimestamp(t, timezone.utc).isoformat()


class Weekend(unittest.TestCase):
    def setUp(self):
        with patch.dict(os.environ, {}, clear=True):
            self.source = w.Source()
        self.feed = w.Feed(self.source)

    def test_demo_and_offline_separation(self):
        self.assertEqual(self.feed.current()["state"], "offline")
        response = Response()
        demo = w.weekend(response, True)
        self.assertEqual(response.headers["cache-control"], "no-store")
        self.assertEqual(demo["state"], "demo")
        self.assertEqual(len(demo["cars"]), 20)
        self.assertTrue(all(w.stamp(e["time"]) <= demo["clock"] for e in demo["events"]))

    def test_no_future_information(self):
        data = dict(laps=[dict(driver_number=7, lap_number=i, date_start=iso(i*100),
                               lap_duration=70 if i <= 3 else 71) for i in range(1, 8)],
                    position=[], intervals=[dict(driver_number=7, date=iso(600), gap_to_leader=1)],
                    stints=[dict(driver_number=7, lap_start=1, compound="HARD", tyre_age_at_start=2),
                            dict(driver_number=7, lap_start=7, compound="SOFT")],
                    pit=[dict(driver_number=7, date=iso(701), lap_number=7)],
                    race_control=[dict(date=iso(710), message="RED")], weather=[], drivers=[])
        result = w.snapshot(data, 700)
        car = result["cars"][0]
        self.assertEqual((car["lap"], car["age"], car["delta"], car["stops"]), (6, 8, 1, 0))
        self.assertIsNone(car["gap"])
        self.assertFalse(result["events"])
        self.assertIsNone(w.snapshot(data, 800)["cars"][0]["delta"])

    def test_authenticated_session_and_expiry(self):
        self.source.username, self.source.password = "test", "private"
        session = dict(session_key=1, date_start=iso(time.time()-500), date_end=iso(time.time()+500),
                       session_name="Race", session_type="Race", country_name="Austria")
        http = self.source.http = Mock()
        http.post.return_value.json.return_value = dict(access_token="example", expires_in="3600")
        def respond(url, **kwargs):
            self.assertEqual(kwargs["headers"]["Authorization"], "Bearer example")
            self.assertFalse(kwargs["allow_redirects"])
            payload = {"sessions": [session], "position": [dict(session_key=1, driver_number=7,
                       position=1, date=iso(time.time()-2))], "intervals": [dict(session_key=1,
                       driver_number=7, date=iso(time.time()-2), gap_to_leader=None)]}
            result = Mock()
            result.json.return_value = payload.get(url.split("/")[-1], [])
            return result
        http.get.side_effect = respond
        self.feed.refresh()
        self.assertEqual(self.feed.current()["state"], "live")
        self.feed.value["clock"] -= 46
        self.assertEqual(self.feed.current()["state"], "stale")
        self.source.expires = 0
        session["date_end"] = iso(time.time()-5)
        self.feed.refresh()
        self.assertEqual(self.feed.current()["state"], "waiting")
        self.assertNotIn("cars", self.feed.current())
        self.assertEqual(http.post.call_count, 2)

    def test_failure_backoff_and_recovery(self):
        self.source.token = "example"
        self.feed.value = {"state":"live", "cars":[{"number":1}]}
        for status in (401, 403, 429, 503):
            response = requests.Response()
            response.status_code = status
            self.source.read = Mock(side_effect=requests.HTTPError("secret", response=response))
            self.feed.refresh()
            for _ in range(100):
                result = self.feed.current()
                self.assertEqual(result["state"], "stale")
                self.assertEqual(result["cars"][0]["number"], 1)
                self.assertNotIn("secret", str(result))
            self.source.read.assert_called_once()
        self.source.read = Mock(return_value={"state":"waiting"})
        self.feed.refresh()
        self.assertEqual(self.feed.current()["state"], "waiting")

    def test_single_inflight_refresh(self):
        self.source.token = "example"
        with patch.object(w, "Thread") as thread:
            for _ in range(100):
                self.feed.current()
            thread.assert_called_once()

"""All pilot unit tests run offline without the optional provider dependency."""
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
import unittest
import gzip
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

import pandas as pd

from pitwall.data.pilot_fetch import PILOTS, fetch, validate, windows
from pitwall.data.pilot_timing import collect_pages, verify_event
from pitwall.data.pilots import index, millis, stationary


class PilotTests(unittest.TestCase):
    def test_event_identity(self):
        verify_event(9173, 2023, 16, "Japanese Grand Prix", "2023-09-24")
        for bad in [(2023, 17, "Japanese Grand Prix", "2023-09-24"),
                    (2023, 16, "Qatar Grand Prix", "2023-09-24"),
                    (2023, 16, "Japanese Grand Prix", "2023-09-23")]:
            with self.assertRaises(ValueError):
                verify_event(9173, *bad)

    def test_bounds(self):
        self.assertEqual(set(PILOTS), {9173, 7787, 9839, 9550})
        for key in PILOTS:
            jobs = list(windows(key))
            self.assertEqual(len(jobs), len({j[-1] for j in jobs}))
            for channel in ("car_data", "location"):
                times = [(a,b) for ch,a,b,_ in jobs if ch == channel]
                self.assertTrue(all(a < b for a,b in times))
                self.assertTrue(all(a[1] == b[0] for a,b in zip(times,times[1:])))

    def test_payload(self):
        a = datetime(2023, 9, 24, tzinfo=timezone.utc)
        b = a + timedelta(minutes=10)
        row = dict(session_key=9173, driver_number=11, date=a.isoformat(), x=1,y=2,z=3)
        validate([row], 9173, "location", a,b)
        for broken in ([], [None], [dict(row, session_key=7787)], [dict(row, date=b.isoformat())],
                       [dict(row, driver_number=None)], [{"session_key":9173}]):
            with self.assertRaises(ValueError):
                validate(broken, 9173, "location", a,b)
        with self.assertRaises(ValueError):
            validate([row], 9173, "car_data", a,b)

    def test_utc(self):
        self.assertEqual(millis("2023-09-24T05:04:05.252Z"), millis("2023-09-24T14:04:05.252+09:00"))
        with self.assertRaises(ValueError):
            millis("2023-09-24T05:04:05")

    def test_stops(self):
        samples = [[i*250, v] for i,v in enumerate([15,8,0,1,0,0,0,0,0,0,12,32])]
        self.assertEqual(stationary(samples,0,3000), 2000)
        for bad in ([], samples[2:], samples[:-2], samples[:3]+samples[7:],
                    [[0,40],[250,20],[500,30]], [[0,4],[200,None],[400,7]]):
            self.assertIsNone(stationary(bad,0,3000))
        self.assertIsNone(stationary(samples,3000,6000))
        self.assertEqual(stationary([[-1500,25]] + samples,-1600,3000),2000)
        self.assertIsNone(stationary([[0,4],[200,0],[400,None],[600,0],[800,5]],0,1000))

    def test_key_collision(self):
        row = {"driver": 11, "lap": 14}
        with self.assertRaises(ValueError):
            index([row,row], "driver", "lap")

    @patch("pitwall.data.pilot_timing.time.sleep")
    def test_pagination_and_retry(self, sleep):
        def page(i):
            meta = dict(season=2023, round=16, raceName="Japanese Grand Prix",raceDate="2023-09-24")
            return SimpleNamespace(description=pd.DataFrame([meta]),total_results=2,
                                   content=[pd.DataFrame([dict(lap=i)])])
        fetch = Mock(side_effect=[RuntimeError("Too Many Requests"),page(1),page(2)])
        self.assertEqual(collect_pages(fetch,9173),[dict(lap=1),dict(lap=2)])
        self.assertEqual([c.kwargs["offset"] for c in fetch.call_args_list],[0,0,1])
        sleep.assert_any_call(65)
        broken = page(2)
        broken.total_results = 3
        with self.assertRaises(ValueError):
            collect_pages(Mock(side_effect=[page(1),broken]),9173)

    @patch("pitwall.data.pilot_fetch.time.sleep")
    def test_resume_and_repair(self, sleep):
        a = datetime(2023, 9, 24, tzinfo=timezone.utc)
        b = a + timedelta(minutes=10)
        rows = [dict(session_key=9173,driver_number=11,date=a.isoformat(),x=1,y=2,z=3)]
        with TemporaryDirectory() as tmp:
            path = Path(tmp)/"window.gz"
            path.write_bytes(b"partial")
            client = Mock()
            response = client.get.return_value
            response.json.return_value = rows
            response.content = json.dumps(rows).encode()
            with patch("pitwall.data.pilot_fetch.windows",return_value=[("location",a,b,path)]):
                fetch(9173,client)
                fetch(9173,client)
                client.get.assert_called_once()
                self.assertEqual(json.loads(gzip.decompress(path.read_bytes())),rows)

    def test_results_are_consistent(self):
        from pitwall.data.pilots import REPORT
        overview = pd.read_csv(REPORT/"sessions.csv").set_index("session")
        drivers = pd.read_csv(REPORT/"drivers.csv")
        self.assertEqual(set(overview.index),set(PILOTS))
        self.assertTrue(overview.index.is_unique)
        self.assertFalse(drivers.duplicated(["session","driver"]).any())
        for key in PILOTS:
            group = drivers.loc[drivers.session == key]
            self.assertEqual(len(group),overview.loc[key,"drivers"])
            self.assertTrue((group.locations > 0).all())
            self.assertTrue((group.sensors_raw > 0).all())
            for column in ("locations","sensors_raw","timed","both","xy","speed","sensors"):
                self.assertEqual(group[column].sum(),overview.loc[key,column])
            self.assertTrue((group.both <= group.xy).all())
            self.assertTrue((group.both <= group.sensors).all())
            self.assertTrue((group.sensors <= group.speed).all())
        self.assertEqual(overview.loc[9839,"recorded"],26)
        self.assertGreater(overview.loc[7787,"jolpica_visits_only"],0)

import unittest
import pandas as pd

from pitwall.data.race_control import intervals, label_windows, session_data, diagnose, RACES


class ControlTests(unittest.TestCase):
    def test_boundaries(self):
        windows = pd.DataFrame({"start":[1,2,3,4,None], "end":[2,3,5,6,8]})
        sc = pd.DataFrame([dict(kind="SC", start=2, end=4)])
        out = label_windows(windows, sc)
        self.assertEqual(out.status.tolist(), ["CLEAR","SC","SC","CLEAR","UNKNOWN"])

    def test_sector_independence(self):
        events = pd.DataFrame(dict(session_key=[1]*4, date=[1,2,3,4],
            message=[""]*4, scope=["Sector"]*4, sector=[1,2,1,2],
            flag=["YELLOW","DOUBLE YELLOW","CLEAR","CLEAR"]))
        self.assertEqual(intervals(events, 5).end.tolist(), [3,4])

    def test_china_transition(self):
        p, _, _ = session_data(9673)
        self.assertEqual(p.query("kind=='VSC'").end.iloc[0], p.query("kind=='SC'").start.iloc[0])

    def test_red_restart(self):
        p, _, _ = session_data(9496)
        self.assertEqual(p.query("kind=='RED'").ended_by.iloc[0], "SESSION STARTED")

    def test_partial_lap_and_ending_warning(self):
        p, laps, windows = session_data(9507)
        self.assertEqual(p.query("kind=='SC'").end.iloc[0], pd.Timestamp("2024-05-05 20:56:01Z"))
        car = laps.query("driver_number==4").set_index("lap_number")
        self.assertEqual(car.loc[[23,27,28,32,33],"status"].tolist(), ["VSC","CLEAR","SC","SC","CLEAR"])
        self.assertTrue(windows.query("driver_number==4 and lap_number==27").SC.item())

    def test_flags_never_change_predictions(self):
        pairs = pd.concat([session_data(s)[2] for s in RACES], ignore_index=True)
        self.assertEqual(len(pairs), 3915)
        results = diagnose(pairs)
        self.assertEqual(len(results), 788)
        self.assertEqual(results.status.eq("CLEAR").sum(), 595)
        self.assertTrue(results.nlargest(40, "model_error").SC.all())
        stripped = pairs.drop(columns=["SC","VSC","RED","YELLOW","status","start","end"])
        pd.testing.assert_series_equal(results.forecast, diagnose(stripped).forecast)

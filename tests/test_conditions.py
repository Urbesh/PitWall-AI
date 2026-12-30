import unittest

import pandas as pd

from pitwall.models.conditions import (attach, build, design, TRAIN, VALIDATION, MIAMI,
                        IMOLA, BARCELONA, compare, test_scores as score_holdout)


class ConditionsTests(unittest.TestCase):
    def test_time_and_driver(self):
        t = pd.Timestamp("2024-06-23 12:00:00Z")
        rows = pd.DataFrame({"decision":[t]*3, "driver_number":[1,2,3]})
        data = pd.DataFrame(dict(date=t + pd.to_timedelta([-1,1,-18,-2], unit="s"),
                                 driver_number=[1,1,2,3], interval=[.8,.2,1,5]))
        out = attach(rows, data, ["interval"], "gap_at", 15, "driver_number")
        self.assertAlmostEqual(out.interval.iloc[0], .8)
        self.assertTrue(pd.isna(out.interval.iloc[1]))
        self.assertEqual(out.interval.iloc[2], 5)

    def test_calendar_order(self):
        with self.assertRaises(ValueError):
            build([VALIDATION, 9472])

    def test_end_to_end(self):
        rows = build([*TRAIN, VALIDATION, MIAMI, IMOLA, BARCELONA])
        for col in ["gap_at", "weather_at", "field_at"]:
            self.assertTrue((rows[col].isna() | (rows[col] <= rows.decision)).all())
        self.assertTrue(rows[rows.session_key == 9472].relative_age.isna().all())
        self.assertTrue(rows.loc[rows.lap_number == rows.lap_start+2, "prev2"].isna().all())
        altered = rows.drop(columns=["status","end","lap_duration_end","age_end","change","stop"])
        pd.testing.assert_frame_equal(design(rows,"Weather"), design(altered,"Weather"))
        scores = compare(rows[rows.session_key.isin(TRAIN)], rows[rows.session_key == VALIDATION])
        self.assertEqual(scores.idxmin(), "Traffic")
        out, summary = score_holdout(rows[rows.session_key != BARCELONA],
                                     rows[rows.session_key == BARCELONA], scores.idxmin())
        self.assertEqual(len(out), 814)
        self.assertAlmostEqual(summary.loc["Overall","Selected"], .51005, places=4)

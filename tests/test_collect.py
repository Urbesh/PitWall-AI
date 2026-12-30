import unittest
import pandas as pd
from pitwall.data.collect import prepare


class TestExamples(unittest.TestCase):
    def test_stint_boundaries_age_and_missing_lap(self):
        laps = pd.DataFrame(dict(driver_number=1, lap_number=range(1, 11),
                                 lap_duration=[91, 92, 93, 94, 95, 96, 97, None, 99, 100],
                                 is_pit_out_lap=False))
        tyres = pd.DataFrame(dict(driver_number=1, stint_number=[1, 2], compound="SOFT",
                                  lap_start=[1, 5], lap_end=[4, 10], tyre_age_at_start=[3, 0]))
        examples = prepare(laps, tyres)
        self.assertEqual(examples.lap_number.tolist(), [3, 7])
        self.assertEqual(examples.previous.tolist(), [92, 96])
        self.assertEqual(examples.age.tolist(), [5, 2])

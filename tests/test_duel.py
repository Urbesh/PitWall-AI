import unittest
from dataclasses import replace

from pitwall.strategy.duel import VER, NOR, bahrain, duel, response_grid, strategy


class DuelTests(unittest.TestCase):
    race = bahrain()

    def gap(self, ver=VER, nor=NOR):
        return duel(self.race, ver, nor).gap_ms.iloc[-1]

    def test_reset_and_charge(self):
        trace = duel(self.race)
        self.assertEqual(trace.nor_age.tolist(), [16,0,1,2,3])
        self.assertEqual(trace.ver_age.tolist(), [18,19,20,0,1])
        self.assertEqual(trace.nor_pit_ms.sum(), 23583)
        self.assertEqual(trace.ver_pit_ms.sum(), 23583)
        self.assertEqual(trace.gap_ms.tolist(), [25253,23568,-1665,-1465,-1265])

    def test_traffic_threshold(self):
        for extra in (-1,0,1):
            self.assertEqual(self.gap(nor=replace(NOR,traffic_ms=(1265+extra,))),extra)

    def test_pit_cost_cancels_only_if_equal(self):
        flat = replace(self.race,pit_ms=40000)
        self.assertEqual(duel(flat).gap_ms.iloc[-1],self.gap())
        cheap = replace(flat,overrides=((26,39000),))
        self.assertEqual(duel(cheap).gap_ms.iloc[-1],self.gap()-1000)

    def test_cover_and_overcut(self):
        self.assertEqual(self.gap(replace(VER,box=27)),285)
        early = replace(VER,box=26)
        late = replace(NOR,box=28)
        self.assertEqual(strategy(early,late),"Overcut")
        self.assertEqual(self.gap(early,late),4345)
        self.assertEqual(self.gap(replace(early,traffic_ms=(3000,2000)),late),-655)

    def test_symmetry_and_extra_delays(self):
        self.assertTrue(duel(self.race,VER,VER,gap_ms=0).gap_ms.eq(0).all())
        self.assertEqual(self.gap(nor=replace(NOR,service_ms=500,warmup_ms=200)),self.gap()+700)
        self.assertEqual(response_grid(self.race).shape,(4,4))

    def test_invalid(self):
        for car in [replace(NOR,box=25),replace(NOR,box=30),replace(NOR,age=36),
                    replace(NOR,traffic_ms=(-1,))]:
            with self.assertRaises(ValueError):
                duel(self.race,nor=car)

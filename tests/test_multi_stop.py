import unittest
from dataclasses import replace
from pitwall.strategy.multi_stop import Race, Tyre, bahrain, optimise, brute_force, replay, compare


class MultiStopTests(unittest.TestCase):
    toy = Race(4,(Tyre("SOFT",90000,2000,4,1),Tyre("HARD",92000,500,4,1)),15000)

    def test_exhaustive(self):
        for race in [self.toy, replace(self.toy, overrides=((3,1000),)),
                     Race(8,(Tyre("A",1000,50,6,2),Tyre("B",1050,20,6,2)),100,2)]:
            for n in range(4):
                all_plans = list(brute_force(race,n))
                result = optimise(race,n)
                if not all_plans:
                    self.assertIsNone(result)
                    continue
                best = min(cost for plan,cost in all_plans)
                self.assertEqual(result.feasible,len(all_plans))
                self.assertEqual(result.total_ms,best)
                self.assertEqual(result.ties,sum(cost==best for plan,cost in all_plans))
                self.assertIn((result.plan,best),all_plans)

    def test_inventory_and_compounds(self):
        self.assertIsNone(optimise(self.toy,0))
        self.assertIsNone(optimise(self.toy,2))
        self.assertIsNotNone(optimise(replace(self.toy,min_compounds=1),0))
        with self.assertRaises(ValueError):
            replay(self.toy,(("SOFT",2),("SOFT",4)))

    def test_charge_and_reset(self):
        laps = replay(self.toy,(("SOFT",2),("HARD",4)))
        self.assertEqual(laps.pit_s.tolist(),[0,15,0,0])
        self.assertEqual(laps.age.tolist(),[0,1,0,1])
        self.assertEqual(laps.elapsed_ms.iloc[-1],381500)

    def test_bahrain(self):
        r = bahrain()
        table, traces = compare(r)
        self.assertEqual(table.feasible.sum(),378596)
        self.assertEqual(table.ties.tolist(),[2,3,12])
        self.assertEqual(table.gap_s.tolist(),[2.137,0,7.368])
        self.assertEqual(len(traces),171)
        crossover = replace(r,pit_ms=25720)
        self.assertEqual(optimise(crossover,1).total_ms,optimise(crossover,2).total_ms)

    def test_lap_specific_cost(self):
        r = replace(self.toy,overrides=((3,0),))
        self.assertEqual(optimise(r,1).plan[0][1],3)
        with self.assertRaises(ValueError):
            replace(r,overrides=((4,100),))

import unittest
from pitwall.strategy.simulator import State, Pace, compare, simulate, bahrain_state


class StrategyTests(unittest.TestCase):
    state = State(32, 15, 96, 24)

    def test_stop_timing(self):
        run = simulate(self.state, 33, finish=35)
        self.assertEqual(run.compound.tolist(), ["HARD", "SOFT", "SOFT"])
        self.assertEqual(run.age.tolist(), [15, 0, 1])
        self.assertEqual(run.pit_s.tolist(), [24, 0, 0])
        self.assertAlmostEqual(run.elapsed_s.iloc[-1], 96 + 24 + 94.65 + 94.77)

    def test_stay(self):
        run = simulate(self.state, finish=34)
        self.assertAlmostEqual(run.elapsed_s.iloc[-1], 192.05)
        self.assertEqual(run.pit_s.sum(), 0)

    def test_invalid(self):
        for lap in (32, 57, 33.5):
            with self.assertRaises(ValueError):
                simulate(self.state, lap)

    def test_flat_pace(self):
        result = compare(self.state, Pace(0, 0, 0))
        self.assertEqual(len(result), 25)
        self.assertTrue(result.drop("Stay out").gap_s.eq(24).all())

    def test_bahrain_snapshot(self):
        state = bahrain_state()
        self.assertAlmostEqual(state.pit_loss_s, 24.445)
        self.assertEqual(state.hard_age, 15)
        self.assertEqual(compare(state).index[0], "Stay out")
        self.assertEqual(compare(state, Pace(soft_wear=.08)).index[0], "Box 37")

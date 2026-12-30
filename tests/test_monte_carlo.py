import unittest
from dataclasses import replace

import numpy as np
import pandas as pd

from pitwall.strategy.duel import response_grid, bahrain
from pitwall.strategy.monte_carlo import Assumptions, BOX, simulate, summary, by_opponent, tactics


class MonteCarloTests(unittest.TestCase):
    cfg = Assumptions(trials=2000)

    def test_matches_all_deterministic_duels(self):
        grid = response_grid(bahrain())
        for i, lap in enumerate(BOX):
            cfg = replace(self.cfg, ver_prob=tuple(int(i==j) for j in range(4)),
                          traffic_prob=(0,)*4, pace_sd_ms=0, wear_sd=0,
                          warmup_max_ms=0, lane_scale=0)
            gaps, opponent = simulate(cfg)
            self.assertTrue((opponent == lap).all())
            self.assertTrue(gaps.eq(grid.loc[lap]).all().all())

    def test_seed_and_paired_gap(self):
        gaps, opponent = simulate(self.cfg)
        repeat, choices = simulate(self.cfg)
        pd.testing.assert_frame_equal(gaps, repeat)
        np.testing.assert_array_equal(opponent, choices)
        shifted, _ = simulate(replace(self.cfg, gap_ms=2800))
        np.testing.assert_allclose(shifted - gaps, 1.0)

    def test_probabilities_and_ties(self):
        gaps, opponent = simulate(self.cfg)
        s = summary(gaps)
        np.testing.assert_allclose(s.ahead_pct+s.behind_pct+s.tie_pct, 100)
        self.assertEqual(summary(pd.DataFrame({26:[0,1,-1,0]})).loc[26,"tie_pct"],50)
        self.assertEqual(tactics(gaps,opponent).trials.sum(),4*len(gaps))
        self.assertEqual(by_opponent(gaps,opponent).shape,(4,4))

    def test_invalid_inputs(self):
        for kw in [dict(trials=0),dict(ver_prob=(.1,)*4),dict(wear_sd=-1),
                   dict(traffic_prob=(2,0,0,0))]:
            with self.assertRaises(ValueError):
                Assumptions(**kw)

    def test_notebook_probability_sweep(self):
        for risk in np.arange(.25, 1.0, .1):
            Assumptions(traffic_prob=(risk,.25,.25,.25))
        with self.assertRaises(ValueError):
            Assumptions(ver_prob=(True,0,0,0))

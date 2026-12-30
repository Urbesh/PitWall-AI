import tempfile
import unittest
from pathlib import Path
import numpy as np
from pitwall.models.walk_forward import (DEVELOPMENT, AUSTRIA, build, folds, walk_forward, select_tree,
                          final_test, design, holdout, XGBRegressor)


class WalkForwardTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dev = build(DEVELOPMENT)
        cls.test = holdout()

    def test_calendar(self):
        blocks = list(folds(self.dev))
        self.assertEqual([n for n, _, _ in blocks], ["China","Miami","Imola","Barcelona"])
        for i, (_, train, valid) in enumerate(blocks, 4):
            self.assertEqual(set(train.session_key), set(DEVELOPMENT[:i]))
            self.assertEqual(set(valid.session_key), {DEVELOPMENT[i]})
            self.assertLess(train.decision.max(), valid.decision.min())

    def test_reject_leakage(self):
        contaminated = self.dev.copy()
        contaminated.loc[0, "session_key"] = AUSTRIA
        with self.assertRaises(ValueError):
            list(folds(contaminated))
        with self.assertRaises(ValueError):
            final_test(self.dev, self.dev, "d4_t60")

    def test_grid_holdout_and_reload(self):
        scores = walk_forward(self.dev)
        config = select_tree(scores)
        self.assertEqual(config, "d4_t60")
        out, report, _, tree = final_test(self.dev, self.test, config)
        self.assertEqual(len(out), 772)
        self.assertAlmostEqual(report.loc["Overall","XGBoost"], .349582, places=4)
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent) as folder:
            path = Path(folder) / "tree.json"
            tree.save_model(path)
            restored = XGBRegressor()
            restored.load_model(bytearray(path.read_bytes()))
            prediction = restored.predict(design(self.test, "Traffic"))
            np.testing.assert_allclose(out.XGBoost, self.test.lap_duration + prediction)


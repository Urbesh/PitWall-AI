"""Deterministic regression sweep. No network and no fixture writes."""
from pathlib import Path
from random import Random
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
from pitwall.api.main import app
from pitwall.strategy.monte_carlo import Assumptions
from pitwall.strategy.multi_stop import Race, Tyre, optimise, brute_force, replay
from pitwall.strategy.simulator import State, simulate


class EdgeCases(unittest.TestCase):
    def test_integer_domains(self):
        for invalid in [True, -1, 1.25, float("nan"), float("inf")]:
            with self.assertRaises(ValueError):
                Race(10, (), invalid)
            with self.assertRaises(ValueError):
                simulate(State(0, 0, 80, 22), invalid)
        for value in (float("nan"), float("inf"), -1):
            with self.assertRaises(ValueError):
                Assumptions(wear_sd=value)
            with self.assertRaises(ValueError):
                simulate(State(4, 1, 88, value))
        with self.assertRaises(ValueError):
            Race(3, (), 0, overrides=((1, 0), (1, 2)))
        with self.assertRaises(ValueError):
            replay(Race(3, (), 0), (("UNKNOWN", 3),))

    def test_random_search_against_enumeration(self):
        rng = Random(393)
        for _ in range(100):
            laps = rng.randint(2, 8)
            tyres = tuple(Tyre(t, rng.randint(100, 110), rng.randint(0, 5),
                               rng.randint(1, laps), rng.randint(0, 3)) for t in 'AB')
            race = Race(laps, tyres, rng.randrange(50), rng.randint(1, 2),
                        rng.randint(1, 2), ((rng.randrange(1, laps), 0),))
            stops = rng.randint(0, 2)
            result = optimise(race, stops)
            plans = list(brute_force(race, stops))
            if not plans:
                self.assertIsNone(result)
            else:
                best = min(cost for _, cost in plans)
                self.assertIn((result.plan, best), plans)
                self.assertEqual(result.total_ms, best)
                self.assertEqual(result.feasible, len(plans))
                self.assertEqual(result.ties, sum(cost == best for _, cost in plans))


class AllSessions(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.enterClassContext(patch('requests.get', side_effect=AssertionError('Network use')))
        cls.client = cls.enterClassContext(TestClient(app))

    def test_bad_json_and_nonfinite(self):
        for body in ('{"trials":NaN}', '{"gap_ms":1e999}', '{"trials":Infinity}',
                     '{"ver_prob":[true,false,0,0]}', '{"ver_prob":["1",0,0,0]}',
                     '{"ver_prob":[NaN,1,0,0]}','{','null','[]'):
            response = self.client.post('/simulate',content=body,headers={'content-type':'application/json'})
            self.assertEqual(response.status_code,422,body)
            self.assertIn('detail',response.json())

    def test_missing_reports(self):
        with patch('pitwall.api.main.DATA', Path(__file__) / 'absent'), patch('pitwall.api.sensors.TELEMETRY', Path(__file__) / 'absent'), patch('pitwall.api.sensors.DIRECTORY', Path(__file__) / 'absent'):
            self.assertEqual(self.client.get('/backtest').status_code,503)
            self.assertEqual(self.client.get('/telemetry').status_code,404)
        with patch('pitwall.strategy.monte_carlo.DATA',Path('absent')):
            self.assertEqual(self.client.post('/simulate',json={}).status_code,503)

    def test_random_duels(self):
        rng = Random(902)
        for i in range(40):
            p = [rng.random() for _ in range(4)]
            body = dict(gap_ms=rng.choice([-60000,60000,rng.randint(-10000,10000)]),
                        ver_prob=[x/sum(p) for x in p],seed=rng.randrange(2**32),
                        trials=[1,50000][i] if i < 2 else rng.randint(2, 200))
            response = self.client.post('/simulate',json=body)
            self.assertEqual(response.status_code,200,response.text)
            rows = response.json()['outcomes']
            for r in rows:
                self.assertAlmostEqual(sum(r[k] for k in ['ahead_pct','tie_pct','behind_pct']),100)
            self.assertEqual(response.json()['recommended_lap'],max(rows,key=lambda r:r['ahead_pct'])['box_lap'])

    def test_every_checkpoint(self):
        checked = infeasible = 0
        for race in self.client.get('/races').json():
            if not race['replay_available']:
                continue
            session = race['session_key']
            for driver in self.client.get('/drivers',params={'session_key':session}).json():
                for lap in driver['eligible_laps']:
                    point = dict(session_key=session,driver_number=driver['driver_number'],lap_number=lap)
                    checked += 1
                    with self.subTest(**point):
                        f = self.client.post('/predict',json=point).json()
                        self.assertEqual(f['target_lap'],lap+5)
                        self.assertGreater(f['predicted_s'],0)
                        self.assertEqual(f['history'][-1],dict(lap=lap,seconds=f['current_s']))
                        self.assertTrue(all(lap-9 <= r['lap'] <= lap for r in f['history']))
                        response = self.client.post('/strategy',json=point)
                        if response.status_code==409:
                            self.assertIn('No feasible',response.json()['detail'])
                            infeasible += 1
                            continue
                        self.assertEqual(response.status_code,200)
                        plan = response.json()
                        stints = plan['stints']
                        self.assertEqual(stints[0]['compound'],f['compound'])
                        self.assertEqual(stints[-1]['end_lap'],race['laps'])
                        self.assertEqual(plan['next_stop_lap'],stints[0]['end_lap'] if len(stints)>1 else None)
                        ends = [lap]+[s['end_lap'] for s in stints]
                        self.assertEqual(ends,sorted(set(ends)))
        self.assertEqual(checked,419)
        print(f'Checked {checked} checkpoints, {infeasible} infeasible')

class CacheSafety(unittest.TestCase):
    def test_invalid_download_is_not_saved(self):
        from pitwall.data.fetch_telemetry import valid_window, fetch
        path = Path("9550-00-location.json")
        row = dict(session_key=9550, driver_number=1, date="2024-06-30T13:04:00Z", x=1, y=0)
        self.assertTrue(valid_window([row],path))
        self.assertFalse(valid_window([row, dict(row,session_key=9566)],path))
        with patch("pitwall.data.fetch_telemetry.requests.get") as get, patch("pitwall.data.fetch_telemetry.time.sleep"), \
             patch("pitwall.data.fetch_telemetry.atomic_save") as save, patch("builtins.print"):
            get.return_value.json.return_value = []
            with self.assertRaises(RuntimeError):
                fetch((path,"unused"))
            save.assert_not_called()

    def test_projection_preserves_aspect(self):
        import numpy as np
        from pitwall.data.telemetry import project
        for pts in ([],[[0,0],[1,1],[2,2]],[[0,0],[0,1],[float("nan"),0]]):
            with self.assertRaises(ValueError):
                project(pts)
        rng=Random(5)
        for _ in range(25):
            points=np.array([[rng.uniform(-10,10),rng.uniform(-10,10)] for i in range(20)])
            out=np.array(project(points)(points))
            self.assertTrue(((out>=0)&(out<=[600,350])).all())
            ratios=np.linalg.norm(out-out[0],axis=1)[1:]/np.linalg.norm(points-points[0],axis=1)[1:]
            np.testing.assert_allclose(ratios,np.median(ratios),rtol=.025)

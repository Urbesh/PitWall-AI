"""Run lessons 1–18 in order from the repository root."""
from pathlib import Path
import os
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
STAGES = (
    'data.collect', 'analysis.baseline', 'analysis.report', 'analysis.eda',
    'analysis.features', 'analysis.pit_loss', 'strategy.simulator', 'models.tyre_model',
    'models.multi_race', 'data.race_control', 'models.green_flag', 'models.conditions',
    'models.walk_forward', 'analysis.pit_control', 'strategy.multi_stop', 'strategy.duel',
    'strategy.monte_carlo', 'strategy.hybrid', 'evaluation.backtest', 'evaluation.lifespan',
)


if __name__ == '__main__':
    for folder in ['data/processed','reports/charts','models']:
        (ROOT / folder).mkdir(parents=True,exist_ok=True)
    for stage in STAGES:
        print(f'Running pitwall.{stage}', flush=True)
        subprocess.run([sys.executable, '-m', 'pitwall.' + stage], cwd=ROOT,
                       env=dict(os.environ, MPLBACKEND='Agg'), check=True)

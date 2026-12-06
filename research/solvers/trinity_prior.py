"""Official solve() entrypoint for the non-learned Trinity-derived pipeline."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from solvers import trinity_adapter as _adapter


class MyOptimizer(_adapter.TrinityPriorOptimizer):
    pass


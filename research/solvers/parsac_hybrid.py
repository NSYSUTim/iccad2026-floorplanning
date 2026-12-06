"""Official entrypoint: weighted PARSAC seed + common exact-area corrections."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from solvers import parsac_adapter as _adapter


class MyOptimizer(_adapter.PARSACOptimizer):
    pass

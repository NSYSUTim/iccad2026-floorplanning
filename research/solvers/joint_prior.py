"""Non-learned control: graph seed, geometric refinement, LP and joint SOCP."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from solvers.trinity_adapter import TrinityPriorOptimizer
from solvers.trinity_joint import JointRepairMixin


class MyOptimizer(JointRepairMixin, TrinityPriorOptimizer):
    """Does not load, download or evaluate any neural network weights."""

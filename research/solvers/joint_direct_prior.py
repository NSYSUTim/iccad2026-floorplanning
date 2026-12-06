"""Matching direct-repair control with graph initialization and no model weights."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from solvers import trinity_adapter as _adapter
from solvers.joint_direct import DirectRepairMixin


class MyOptimizer(DirectRepairMixin, _adapter.TrinityPriorOptimizer):
    """Only graph geometry, optional closed-form refinement, SOCP and LP are used."""

"""Serial CA-SA with the published cooling schedule and common contest repair.

This is a port, not a reproduction of the paper's parallel experiment. MIB
dimensions are shared and shape-locked, matching Trinity's classical adapter;
the native engine has no synchronized MIB shape perturbation interface.
"""
from solvers.parsac_adapter import PARSACOptimizer
from solvers.joint_direct import DirectRepairMixin


class MyOptimizer(DirectRepairMixin, PARSACOptimizer):
    worker_script = "scripts/parsac_staged_worker.py"
    lock_mib_shapes = True

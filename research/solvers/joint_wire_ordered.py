"""Conservative ordered-center LP, preserving the same incumbent and certificate."""
from solvers import joint_wire_polish as _wire


class MyOptimizer(_wire.MyOptimizer):
    ordered_compaction = True

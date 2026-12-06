"""Public alpha baseline plus shared input-only repair of negative coordinates."""
import importlib.util
from pathlib import Path
import numpy as np
from solvers import trinity_adapter as _adapter

spec = importlib.util.spec_from_file_location("related_alpha_base", Path(__file__).with_name("input_only_optimizer.py"))
_base = importlib.util.module_from_spec(spec)
spec.loader.exec_module(_base)


class MyOptimizer(_base.MyOptimizer):
    def solve(self, block_count, area_targets, b2b_connectivity, p2b_connectivity,
              pins_pos, constraints, target_positions=None):
        args = (block_count, area_targets, b2b_connectivity, p2b_connectivity,
                pins_pos, constraints, target_positions)
        result = super().solve(*args)
        out = np.asarray(result, dtype=float)
        if np.any(out[:, :2] < -1e-9):
            inst = _adapter.input_instance(*args)
            out = _adapter.nonnegative_repack(inst, out, repair_topology=True)
            if not _adapter._valid(inst, out):
                raise ValueError("Nonnegative repair failed")
        return [tuple(float(v) for v in row) for row in out]


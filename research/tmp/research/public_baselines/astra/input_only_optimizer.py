"""Research-only read-through adapter for Astra b29f75112e2833b482db86175cb18c8234a6cd5d."""
import os
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
import op_wrapper as upstream


class MyOptimizer(upstream.MyOptimizer):
    def solve(self, *args, **kwargs):
        result = super().solve(*args, **kwargs)
        out = np.asarray(result, dtype=float)
        if not np.isfinite(out).all() or np.any(out[:, :2] < -1e-9):
            raise ValueError("Upstream output contains invalid or negative coordinates")
        path = os.environ.get("FLOORPLAN_STAGES_DIR")
        if path:
            Path(path).mkdir(parents=True, exist_ok=True)
            self._audit_calls = getattr(self, "_audit_calls", 0) + 1
            np.savez_compressed(Path(path) / f"output_{self._audit_calls:04d}.npz", selected=out)
        return result

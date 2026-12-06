"""Research-only adapter; upstream algorithm is kept unchanged.

Lawrence-eth/opc-eda-2026, commit 1718513378918c2bb60b2adaeb2bf6668dbc6450.
Disable the optional reference-baseline file lookup in the upstream constructor.
"""
import os
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
import my_optimizer as upstream


class MyOptimizer(upstream.MyOptimizer):
    def __init__(self, verbose=False):
        super().__init__(verbose)
        self._baselines_by_n = {}

    def solve(self, *args, **kwargs):
        result = super().solve(*args, **kwargs)
        out = np.asarray(result, dtype=float)
        if not np.isfinite(out).all():
            raise ValueError("Upstream output contains nonfinite coordinates")
        path = os.environ.get("FLOORPLAN_STAGES_DIR")
        if path:
            Path(path).mkdir(parents=True, exist_ok=True)
            self._audit_calls = getattr(self, "_audit_calls", 0) + 1
            np.savez_compressed(Path(path) / f"output_{self._audit_calls:04d}.npz", selected=out)
        return result

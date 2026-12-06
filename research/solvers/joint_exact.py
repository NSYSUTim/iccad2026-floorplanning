"""Conditional exact-area correction after the fast learned/convex pipeline."""
import json
import os
import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from solvers import joint_direct as _direct
from solvers.exact_area import polish_exact_area
from trinity.floorplan.scoring.soft import check_soft
from trinity.floorplan.types import Placement


class MyOptimizer(_direct.MyOptimizer):
    def __init__(self, verbose=False):
        super().__init__(verbose)
        import cvxpy  # library loading only; all per-instance modeling stays in solve()
        self.polish_steps = int(os.environ.get("FLOORPLAN_POLISH_STEPS", "2"))
        self.min_violation = float(os.environ.get("FLOORPLAN_POLISH_MIN_V", ".1"))
        self.min_area_ratio = float(os.environ.get("FLOORPLAN_POLISH_MIN_AREA_RATIO", "1.01"))

    def solve(self, *args, **kwargs):
        started = time.perf_counter()
        original = super().solve(*args, **kwargs)
        base_seconds = time.perf_counter() - started
        if self.polish_steps <= 0:
            return original
        inst = self.last_instance
        best = np.asarray(original, dtype=np.float64)
        violations = check_soft(Placement(best, inst)).v_rel
        details = self.last_profile["direct_repairs"]
        max_ratio = max((r.get("cone_area_ratio_max", 1.) for r in details), default=1.)
        fallback = any(r.get("used_lp_fallback", False) for r in details)
        if violations < self.min_violation or (max_ratio < self.min_area_ratio and not fallback):
            return original
        best, info = polish_exact_area(inst, best, iterations=self.polish_steps, policy="constraints")
        info.update(block_count=inst.block_count, base_solve_seconds=base_seconds,
                    total_solve_seconds=time.perf_counter() - started,
                    trigger={"violations": violations, "max_area_ratio": max_ratio, "lp_fallback": fallback})
        path = os.environ.get("FLOORPLAN_PROFILE_PATH")
        if path:
            with Path(path).with_name("exact_profiles.jsonl").open("a", encoding="utf-8") as stream:
                stream.write(json.dumps(info) + "\n")
        stages = os.environ.get("FLOORPLAN_STAGES_DIR")
        if stages:
            np.savez_compressed(Path(stages) / f"exact_case_{self.calls:04d}_n{inst.block_count}.npz",
                                baseline=np.asarray(original), selected=best)
        return [tuple(float(x) for x in row) for row in best]

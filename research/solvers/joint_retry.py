"""Retry convex repair from a hard-feasible layout when the raw topology fails."""
import json
import os
import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from solvers import trinity_joint as _joint
from solvers.trinity_joint import physical_metrics, dominates
from solvers.joint_socp import repair_joint


class MyOptimizer(_joint.MyOptimizer):
    def solve(self, *args, **kwargs):
        original = super().solve(*args, **kwargs)
        inst = self.last_instance
        # This decision sees only candidate validity/physical objectives. No IDs,
        # reference quality or precomputed answers are available.
        if any(r.get("accepted", False) for r in self.last_joint_report["repairs"]):
            return original
        start = time.perf_counter()
        best = np.asarray(original, dtype=np.float64)
        before = physical_metrics(inst, best)
        candidate, info = repair_joint(inst, best, exact_contacts=self.exact_contacts)
        info["accepted"] = False
        if candidate is not None:
            after = physical_metrics(inst, candidate)
            info["metrics"] = after
            if dominates(after, before):
                best = candidate
                info["accepted"] = True
        report = {"block_count": inst.block_count, "before": before,
                  "after": physical_metrics(inst, best),
                  "extra_seconds": time.perf_counter() - start, "repair": info}
        path = os.environ.get("FLOORPLAN_PROFILE_PATH")
        if path:
            with Path(path).with_name("retry_profiles.jsonl").open("a", encoding="utf-8") as f:
                f.write(json.dumps(report) + "\n")
        stages = os.environ.get("FLOORPLAN_STAGES_DIR")
        if stages:
            np.savez_compressed(Path(stages) / f"retry_case_{self.calls:04d}_n{inst.block_count}.npz",
                                baseline=np.asarray(original), selected=best)
        return [tuple(float(x) for x in row) for row in best]

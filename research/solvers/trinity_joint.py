"""Trinity warm start + joint SOCP shapes/positions, accepted by Pareto dominance."""
import json
import os
import sys
import time
from pathlib import Path

import numpy as np
import torch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from iccad2026_evaluate import evaluate_solution
from solvers import trinity_adapter as _adapter
from solvers.joint_socp import repair_joint, initialize_backend
from solvers.contact_snap import snap_contacts_preserving_anchors
from trinity.floorplan.geometry import bbox_area
from trinity.floorplan.scoring.cost import hpwl_fast
from trinity.floorplan.types import Placement


def physical_metrics(instance, boxes):
    """Raw objectives + Intel's own geometry-only soft count, with no references."""
    _adapter._check_input_only(instance)
    empty_edges = torch.empty((0, 3))
    geometry = evaluate_solution(
        {"positions": [tuple(x) for x in boxes], "runtime": 1.0}, {},
        torch.as_tensor(instance.constraints), empty_edges, empty_edges, torch.empty((0, 2)),
        torch.as_tensor(instance.area_targets), instance.target_positions)
    # Its placeholder quality/cost is deliberately discarded. Only the exact
    # geometry-dependent violation count is needed for the acceptance decision.
    return (hpwl_fast(Placement(boxes, instance)), bbox_area(boxes), geometry.violations_relative)


def dominates(candidate, baseline):
    return (all(a <= b + 1e-8 * max(1.0, abs(b)) for a, b in zip(candidate, baseline))
            and any(a < b - 1e-8 * max(1.0, abs(b)) for a, b in zip(candidate, baseline)))


class JointRepairMixin:
    def __init__(self, verbose=False):
        super().__init__(verbose)
        initialize_backend()
        self.exact_contacts = os.environ.get("FLOORPLAN_EXACT_CONTACTS", "1") != "0"

    def solve(self, *args, **kwargs):
        original = super().solve(*args, **kwargs)
        inst = self.last_instance
        best = np.asarray(original, dtype=np.float64)
        before = physical_metrics(inst, best)
        best_metrics = before
        repairs = []
        started = time.perf_counter()
        for raw in self.last_raw_candidates:
            candidate, info = repair_joint(inst, raw, seconds=3.0, exact_contacts=self.exact_contacts)
            if candidate is not None:
                after = physical_metrics(inst, candidate)
                info["metrics"] = after
                info["accepted"] = dominates(after, best_metrics)
                if info["accepted"]:
                    best, best_metrics = candidate, after
            repairs.append(info)
        contact_change = 0.0
        if self.exact_contacts:
            snapped = snap_contacts_preserving_anchors(inst, best)
            if _adapter._valid(inst, snapped):
                after = physical_metrics(inst, snapped)
                if dominates(after, best_metrics):
                    contact_change = float(np.max(np.abs(snapped[:, :2] - best[:, :2])))
                    best, best_metrics = snapped, after
        report = {"block_count": inst.block_count, "before": before, "after": best_metrics,
                  "extra_seconds": time.perf_counter() - started,
                  "accepted": before != best_metrics, "repairs": repairs,
                  "exact_contacts_enabled": self.exact_contacts, "final_contact_snap_change": contact_change}
        self.last_joint_report = report
        path = os.environ.get("FLOORPLAN_PROFILE_PATH")
        if path:
            with Path(path).with_name("joint_profiles.jsonl").open("a", encoding="utf-8") as f:
                f.write(json.dumps(report) + "\n")
        stages = os.environ.get("FLOORPLAN_STAGES_DIR")
        if stages:
            np.savez_compressed(Path(stages) / f"joint_case_{self.calls:04d}_n{inst.block_count}.npz",
                                baseline=np.asarray(original), selected=best)
        return [tuple(float(x) for x in row) for row in best]


class MyOptimizer(JointRepairMixin, _adapter.TrinityModelOptimizer):
    """Released Trinity model followed by input-only joint convex repair."""

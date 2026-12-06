"""Generate -> joint convex repair; invoke the full LP ladder only on failure."""
import json
import math
import os
import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from solvers import trinity_adapter as adapter
from solvers.contact_snap import snap_contacts_preserving_anchors
from solvers.joint_socp import repair_joint, initialize_backend
from trinity.floorplan.legalize.scale_pack import scale_pack_legalize, last_info
from trinity.floorplan.types import Placement


class DirectRepairMixin:
    def __init__(self, verbose=False):
        super().__init__(verbose)
        initialize_backend()
        self.exact_contacts = os.environ.get("FLOORPLAN_EXACT_CONTACTS", "1") != "0"

    def solve(self, block_count, area_targets, b2b_connectivity, p2b_connectivity,
              pins_pos, constraints, target_positions=None):
        started, cpu_started = time.perf_counter(), time.process_time()
        inst = adapter.input_instance(block_count, area_targets, b2b_connectivity,
                                      p2b_connectivity, pins_pos, constraints, target_positions)
        raw, generated, seed = self.generate_raw(inst)
        refined = time.perf_counter()
        self.last_instance, self.last_raw_candidates = inst, raw
        candidates, repairs, legalizers = [], [], []
        for boxes in raw:
            out, info = repair_joint(inst, boxes, exact_contacts=self.exact_contacts)
            if out is None:
                out = scale_pack_legalize(Placement(boxes.astype(np.float64), inst),
                                          reshape=self.reshape, acceptance_objective=adapter.search_objective,
                                          relation_transform=adapter.repair_anchor_relations if self.anchor_repair else None).xywh
                legalizers.append(last_info())
                out = adapter.nonnegative_repack(inst, out)
                info["used_lp_fallback"] = True
            repairs.append(info)
            if adapter._valid(inst, out):
                candidates.append(out)
        shelf = adapter.shelf_fallback(inst)
        candidates.append(shelf)
        best = min(candidates, key=lambda b: adapter.search_objective(inst, b))
        used_shelf = best is shelf
        if self.exact_contacts:
            snapped = snap_contacts_preserving_anchors(inst, best)
            if adapter._valid(inst, snapped) and adapter.search_objective(inst, snapped) < adapter.search_objective(inst, best):
                best = snapped
        if not adapter._valid(inst, best):
            raise RuntimeError("No hard-feasible direct-repair candidate")
        self.calls += 1
        self.last_profile = {"block_count": inst.block_count, "initialize_seconds": generated - started,
                             "refine_seconds": refined - generated,
                             "legalize_seconds": time.perf_counter() - refined,
                             "process_cpu_seconds": time.process_time() - cpu_started,
                             "used_shelf_fallback": used_shelf, "legalizer": legalizers,
                             "direct_repairs": repairs, "case_seed": seed,
                             "input_wire_lower_bound": inst._search_wire_bound,
                             "candidate_objectives": [v if math.isfinite(v) else None
                                                      for v in (adapter.search_objective(inst, b) for b in candidates)]}
        path = os.environ.get("FLOORPLAN_PROFILE_PATH")
        if path:
            with Path(path).open("a", encoding="utf-8") as f:
                f.write(json.dumps(self.last_profile) + "\n")
        stages = os.environ.get("FLOORPLAN_STAGES_DIR")
        if stages:
            directory = Path(stages)
            directory.mkdir(parents=True, exist_ok=True)
            np.savez_compressed(directory / f"case_{self.calls:04d}_n{inst.block_count}.npz",
                                raw=raw, candidates=np.stack(candidates), selected=best,
                                target_positions=inst.target_positions, constraints=inst.constraints,
                                area_targets=inst.area_targets)
        return [tuple(float(x) for x in row) for row in best]


class MyOptimizer(DirectRepairMixin, adapter.TrinityModelOptimizer):
    """Learned initialization with direct convex repair and conditional fallback."""

"""Experimental current pipeline plus certified fixed-shape wire compaction."""
import json
import os
from pathlib import Path

import numpy as np

from solvers import joint_exact as _current
from solvers.wire_compaction import compact_wirelength


class MyOptimizer(_current.MyOptimizer):
    ordered_compaction = False

    def solve(self, *args, **kwargs):
        baseline = super().solve(*args, **kwargs)
        selected, info = compact_wirelength(self.last_instance, baseline, ordered=self.ordered_compaction)
        info["block_count"] = self.last_instance.block_count
        self.last_wire_baseline = baseline
        self.last_wire_info = info
        path = os.environ.get("FLOORPLAN_PROFILE_PATH")
        if path:
            with Path(path).with_name("wire_profiles.jsonl").open("a", encoding="utf-8") as f:
                f.write(json.dumps(info) + "\n")
        stages = os.environ.get("FLOORPLAN_STAGES_DIR")
        if stages:
            np.savez_compressed(Path(stages) / f"wire_case_{self.calls:04d}_n{self.last_instance.block_count}.npz",
                                baseline=np.asarray(baseline), selected=selected)
        return [tuple(float(x) for x in row) for row in selected]

"""Fixed, reproducible optimizer entrypoint for Intel's original evaluator.

Requires this workspace's solvers/, patched vendor sources, and released d192
checkpoint. No testcase, reference layout, or answer is loaded at initialization.
"""
import os
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "vendor/FloorSet/iccad2026contest"))
for name, relative in (("HF_HOME", ".cache/huggingface"), ("TORCH_HOME", ".cache/torch"),
                       ("MPLCONFIGDIR", ".cache/matplotlib")):
    os.environ.setdefault(name, str(ROOT / relative))
os.environ["WANDB_MODE"] = "disabled"

import numpy as np
import torch
from solvers import joint_exact as _selected


class MyOptimizer(_selected.MyOptimizer):
    def __init__(self, verbose=False):
        # This entrypoint fixes the validated configuration. Research variants
        # remain configurable through scripts/run_evaluation.py and solvers/.
        config = {
            "FLOORPLAN_SEED": "20261206", "FLOORPLAN_MODEL_DIR": str(ROOT / "models/Trinity/d192"),
            "FLOORPLAN_REFINE_STEPS": "0", "FLOORPLAN_SAMPLES": "1", "FLOORPLAN_SAMPLING_STEPS": "8",
            "FLOORPLAN_RESHAPE": "1", "FLOORPLAN_ANCHOR_REPAIR": "1", "FLOORPLAN_EXACT_CONTACTS": "1",
            "FLOORPLAN_REDUCE_RELATIONS": "1", "FLOORPLAN_TOPOLOGY_REPAIR": "1",
            "FLOORPLAN_TOPOLOGY_POLICY": "raw", "FLOORPLAN_SOCP_BACKEND": "native",
            "FLOORPLAN_POLISH_STEPS": "2", "FLOORPLAN_POLISH_MIN_V": "0.1",
            "FLOORPLAN_POLISH_MIN_AREA_RATIO": "1.01",
        }
        os.environ.update(config)
        random.seed(20261206)
        np.random.seed(20261206)
        torch.manual_seed(20261206)
        torch.set_num_threads(2)
        if torch.get_num_interop_threads() != 1:
            try:
                torch.set_num_interop_threads(1)
            except RuntimeError:
                # An embedding host may already have started its inter-op pool.
                pass
        super().__init__(verbose)

    def solve(self, block_count, area_targets, b2b_connectivity, p2b_connectivity,
              pins_pos, constraints, target_positions=None):
        return super().solve(block_count, area_targets, b2b_connectivity, p2b_connectivity,
                             pins_pos, constraints, target_positions)

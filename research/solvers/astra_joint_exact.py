"""Astra initializer with exactly the existing joint/exact-area solve method.

The model constructor is intentionally bypassed: no Trinity model or weights
are loaded. Its solve and acceptance logic are inherited without alteration.
"""
import importlib.util
import os
import sys
import time
from pathlib import Path

import numpy as np
import torch

from solvers import joint_exact as _exact
from solvers import trinity_adapter as _adapter
from solvers.joint_socp import initialize_backend
from solvers.trinity_joint import physical_metrics
from solvers.quality_bound import certified_quality_improvement
import json

ROOT = Path(__file__).resolve().parents[1]


class MyOptimizer(_exact.MyOptimizer):
    def __init__(self, verbose=False):
        _adapter.TrinityPriorOptimizer.__init__(self, verbose)
        initialize_backend()
        import cvxpy
        self.exact_contacts = os.environ.get("FLOORPLAN_EXACT_CONTACTS", "1") != "0"
        self.polish_steps = int(os.environ.get("FLOORPLAN_POLISH_STEPS", "2"))
        self.min_violation = float(os.environ.get("FLOORPLAN_POLISH_MIN_V", ".1"))
        self.min_area_ratio = float(os.environ.get("FLOORPLAN_POLISH_MIN_AREA_RATIO", "1.01"))
        sys.path.insert(0, str(ROOT / "tmp/research/related_site"))
        os.environ["NUMBA_CACHE_DIR"] = str(ROOT / ".cache/numba-related")
        source = ROOT / "tmp/research/public_baselines/astra/input_only_optimizer.py"
        spec = importlib.util.spec_from_file_location("related_astra_initializer", source)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        self.astra = module.MyOptimizer(verbose=verbose)

    def generate_raw(self, inst):
        _adapter._check_input_only(inst)
        # Preserve the exact official dtypes, padding and tensor values. Rebuilding
        # from FloorplanInstance and forcing float32 changes this sensitive solver.
        result = self.astra.solve(*self._official_args, **self._official_kwargs)
        return np.asarray(result, dtype=float)[None], time.perf_counter(), int(os.environ.get("FLOORPLAN_SEED", "20261206"))

    def solve(self, *args, **kwargs):
        self._official_args = tuple(v.clone() if hasattr(v, "clone") else v for v in args)
        self._official_kwargs = {k: v.clone() if hasattr(v, "clone") else v for k, v in kwargs.items()}
        try:
            refined = np.asarray(super().solve(*args, **kwargs), dtype=float)
        finally:
            self._official_args, self._official_kwargs = None, None
        inst, initial = self.last_instance, self.last_raw_candidates[0]
        metrics_initial, metrics_refined = physical_metrics(inst, initial), physical_metrics(inst, refined)
        use_refined = certified_quality_improvement(metrics_refined, metrics_initial)
        selected = refined if use_refined else initial
        if not _adapter._valid(inst, selected):
            raise ValueError("Astra incumbent or repaired candidate is infeasible")
        info = {"block_count": inst.block_count, "selected_repair": use_refined,
                "initial": metrics_initial, "refined": metrics_refined}
        profile = os.environ.get("FLOORPLAN_PROFILE_PATH")
        if profile:
            with Path(profile).with_name("incumbent_profiles.jsonl").open("a", encoding="utf-8") as stream:
                stream.write(json.dumps(info) + "\n")
        stages = os.environ.get("FLOORPLAN_STAGES_DIR")
        if stages:
            np.savez_compressed(Path(stages) / f"incumbent_case_{self.calls:04d}_n{inst.block_count}.npz",
                                initial=initial, refined=refined, selected=selected)
        return [tuple(float(v) for v in row) for row in selected]

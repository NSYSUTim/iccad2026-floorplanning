"""PARSAC serial staged worker; input-only JSON and weighted two-terminal nets."""
import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
os.environ["TORCH_EXTENSIONS_DIR"] = str(ROOT / ".cache/torch-extensions-linux")
os.environ["MAX_JOBS"] = "2"
os.environ["PATH"] = str(ROOT / ".venv-parsac/bin") + os.pathsep + os.environ["PATH"]
sys.path.insert(0, str(ROOT / "vendor/parsac"))
protocol = os.fdopen(os.dup(1), "w", buffering=1, encoding="utf-8")
os.dup2(2, 1)
print("Loading staged PARSAC worker", file=sys.stderr, flush=True)
import torch
from src.c_src import ca_sa
from src.sa_config import SAConfig

torch.set_num_threads(1)
config = SAConfig(ca_sa)
SCHEDULE = {0: 1e-3, 10: 5e-4, 30: 2e-4, 50: 1e-4,
            70: 5e-5, 90: 1e-5, 95: 1e-6}
protocol.write(json.dumps({"ready": True, "torch": torch.__version__,
                           "weighted": hasattr(ca_sa, "read_net_weights")}) + "\n")
for line in sys.stdin:
    try:
        request = json.loads(line)
        config.set_config({"alpha": .5, "T0": 1e-3, "ws_ratio": 0.,
                           "chip_ar": 1., "inverse": 0, "ar_search": False,
                           "ar_increment": .1, "ws_threshold": 10,
                           "beta": 1., "beta_cluster": 1.,
                           "beta_preplaced": 10., "fixing_prob": 1e-4})
        ca_sa.set_seed(request["seed"])
        ca_sa.reset_cost_normalization()
        ca_sa.set_floorplan_boundaries(0, 0, 0., False)
        ca_sa.read_nets(request["nets"])
        ca_sa.read_net_weights(request["weights"])
        ca_sa.read_terminals(request["pins"])
        ca_sa.read_blocks(request["blocks"], False)
        ca_sa.hard_preplace_constraints(True)
        ca_sa.initialize(1)
        passes = 1 if all(b[5] for b in request["blocks"]) else 2
        per_stage = max(10, request["steps"] // (100 * passes))
        start = time.perf_counter()
        for stage in range(100):
            if stage in SCHEDULE:
                ca_sa.set_T0(SCHEDULE[stage])
            for ar in range(passes):
                ca_sa.ar_search(bool(ar))
                ca_sa.clear_trajectory()
                ca_sa.set_step_limit(per_stage)
                ca_sa.sa_refine()
        ca_sa.go_to_min_cost_sol()
        protocol.write(json.dumps({"positions": ca_sa.get_bpos(),
                                   "seconds": time.perf_counter() - start,
                                   "steps": 100 * passes * per_stage}) + "\n")
    except Exception as error:
        protocol.write(json.dumps({"error": str(error)}) + "\n")

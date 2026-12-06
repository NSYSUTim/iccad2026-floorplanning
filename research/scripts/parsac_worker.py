"""Project-local persistent WSL worker. JSON inputs contain allowed fields only."""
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

# C++ cout must not corrupt the JSON protocol. Preserve a separate stdout handle.
protocol = os.fdopen(os.dup(1), "w", buffering=1, encoding="utf-8")
os.dup2(2, 1)

import torch
from src.c_src import ca_sa
from src.sa_config import SAConfig

torch.set_num_threads(1)
config = SAConfig(ca_sa)
protocol.write(json.dumps({"ready": True, "torch": torch.__version__, "weighted": hasattr(ca_sa, "read_net_weights")}) + "\n")
for line in sys.stdin:
    try:
        request = json.loads(line)
        config.set_config({"alpha": 0.5, "T0": 0.001, "ws_ratio": 0.0,
                           "chip_ar": 1.0, "inverse": 0, "ar_search": False,
                           "ar_increment": 0.1, "ws_threshold": 10,
                           "beta": 1.0, "beta_cluster": 10.0,
                           "beta_preplaced": 10.0, "fixing_prob": 0.0005})
        ca_sa.set_seed(request["seed"])
        ca_sa.reset_cost_normalization()
        ca_sa.set_floorplan_boundaries(0, 0, 0.0, False)
        ca_sa.read_nets(request["nets"])
        ca_sa.read_net_weights(request["weights"])
        ca_sa.read_terminals(request["pins"])
        ca_sa.read_blocks(request["blocks"], False)
        ca_sa.hard_preplace_constraints(True)
        ca_sa.initialize(1)
        ca_sa.clear_trajectory()
        start = time.perf_counter()
        ca_sa.set_step_limit(max(10, int(request["steps"] * 0.75)))
        ca_sa.sa_refine()
        ca_sa.go_to_min_cost_sol()
        if any(not b[5] for b in request["blocks"]):
            ca_sa.ar_search(True)
            ca_sa.set_step_limit(max(10, int(request["steps"] * 0.25)))
            ca_sa.sa_refine()
            ca_sa.go_to_min_cost_sol()
        result = {"positions": ca_sa.get_bpos(), "seconds": time.perf_counter() - start}
        protocol.write(json.dumps(result) + "\n")
    except Exception as error:
        protocol.write(json.dumps({"error": str(error)}) + "\n")

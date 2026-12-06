"""Diagnostic repair of solver-produced stages; official labels only score outputs."""
import argparse
import json
import os
import sys
import time
from dataclasses import asdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "vendor/FloorSet/iccad2026contest"))
os.environ["MPLCONFIGDIR"] = str(ROOT / ".cache/matplotlib")
os.environ["WANDB_MODE"] = "disabled"


def main():
    import numpy as np
    import torch
    from iccad2026_evaluate import ContestEvaluator, evaluate_solution, compute_cost
    from solvers.trinity_adapter import input_instance, search_objective
    from solvers.local_mip import repair_topology

    parser = argparse.ArgumentParser(__doc__)
    parser.add_argument("stage")
    parser.add_argument("--seconds", type=float, default=2)
    parser.add_argument("--output", required=True)
    parser.add_argument("--method", choices=["mip", "socp", "exact"], default="mip")
    parser.add_argument("--iterations", type=int, default=4)
    parser.add_argument("--socp-backend", choices=["cvxpy", "native"], default="cvxpy")
    parser.add_argument("--policy", choices=["raw", "boundary", "groups", "constraints"], default="raw")
    parser.add_argument("--trust", type=float, default=2.)
    parser.add_argument("--repair-topology", action="store_true")
    parser.add_argument("--relation-reduction", action="store_true")
    args = parser.parse_args()
    os.environ["FLOORPLAN_TOPOLOGY_REPAIR"] = "1" if args.repair_topology else "0"
    os.environ["FLOORPLAN_REDUCE_RELATIONS"] = "1" if args.relation_reduction else "0"
    torch.set_num_threads(2)
    saved = np.load(ROOT / args.stage)
    n = len(saved["area_targets"])
    folder = ROOT / "data/LiteTensorDataTest" / f"config_{n}"
    raw, b2b, p2b, pins = torch.load(folder / "litedata_1.pth")[0]
    instance = input_instance(n, saved["area_targets"], b2b, p2b, pins,
                              saved["constraints"], saved["target_positions"])
    start = time.perf_counter()
    if args.method == "exact":
        from solvers.exact_area import polish_exact_area
        candidate, info = polish_exact_area(instance, saved["selected"], iterations=args.iterations,
                                            seconds=args.seconds, trust=args.trust, policy=args.policy)
    elif args.method == "socp":
        from solvers.joint_socp import repair_joint
        candidate, info = repair_joint(instance, saved["raw"][0], seconds=args.seconds,
                                      trust=args.trust, backend=args.socp_backend, policy=args.policy)
    else:
        candidate, info = repair_topology(instance, saved["raw"][0], seconds=args.seconds,
                                          fallback=saved["selected"])
    info["diagnostic_total_seconds"] = time.perf_counter() - start
    info["diagnostic_configuration"] = vars(args)
    if candidate is not None:
        info["input_only_objective"] = search_objective(instance, candidate)
        # Labels are first loaded AFTER the optimization has returned.
        metrics, polygons = torch.load(folder / "litelabel_1.pth")[0]
        baseline, targets = ContestEvaluator(verbose=False)._extract_baseline(
            0, (polygons, metrics), b2b, p2b, pins, n)
        measured = evaluate_solution({"positions": [tuple(x) for x in candidate], "runtime": 1.0},
                                     baseline, raw[:n, 1:6], b2b, p2b, pins, raw[:n, 0], targets)
        info["official_local_metrics"] = asdict(measured)
        info["official_local_metrics"]["cost"] = compute_cost(
            measured.hpwl_gap, measured.area_gap, measured.violations_relative, 1.0, measured.is_feasible)
        if args.method == "exact":
            initial = evaluate_solution({"positions": [tuple(x) for x in saved["selected"]], "runtime": 1.0},
                                        baseline, raw[:n, 1:6], b2b, p2b, pins, raw[:n, 0], targets)
            initial.cost = compute_cost(initial.hpwl_gap, initial.area_gap, initial.violations_relative, 1.0, initial.is_feasible)
            info["baseline_official_local_metrics"] = asdict(initial)
        info["positions"] = candidate.tolist()
    destination = ROOT / args.output
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(json.dumps(info, indent=2), encoding="utf-8")
    print(json.dumps({k: v for k, v in info.items() if k != "positions"}, indent=2))


if __name__ == "__main__":
    main()

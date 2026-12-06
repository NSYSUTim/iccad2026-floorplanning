"""Paired backend-only microbenchmark, explicitly not a contest timing/score.

Preprocessing is identical for both backends. Call order alternates, and all
repetitions are retained. The full solve() remains separately timed by Intel.
"""
import argparse
import hashlib
import json
import os
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "vendor/FloorSet/iccad2026contest"))
os.environ["MPLCONFIGDIR"] = str(ROOT / ".cache/matplotlib")


def main():
    parser = argparse.ArgumentParser(__doc__)
    parser.add_argument("--stages", default="results/joint_direct_d192_val100/stages")
    parser.add_argument("--blocks", default="21,60,120")
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--include-reduced-native", action="store_true")
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    import cvxpy  # library import excluded, as in the contest optimizer constructor
    import numpy as np
    from solvers.trinity_adapter import input_instance
    from solvers.joint_socp import prepare_problem, solve_cvxpy
    from solvers.native_socp import solve_native
    from solvers.relation_reduction import reduce_relations

    measurements = []
    names = ["cvxpy", "native"] + (["native_reduced"] if args.include_reduced_native else [])
    for n in [int(v) for v in args.blocks.split(",")]:
        paths = list((ROOT / args.stages).glob(f"case_*_n{n}.npz"))
        if len(paths) != 1:
            raise ValueError(f"Expected one stage for n={n}")
        saved = np.load(paths[0])
        empty = np.empty((0, 3))
        instance = input_instance(n, saved["area_targets"], empty, empty, np.empty((0, 2)),
                                  saved["constraints"], saved["target_positions"])
        boxes, rel, abut, _ = prepare_problem(instance, saved["raw"][0])
        for repeat in range(args.repeats):
            pivot = repeat % len(names)
            order = names[pivot:] + names[:pivot]
            pair = []
            for name in order:
                wall, cpu = time.perf_counter(), time.process_time()
                active = reduce_relations(rel, n) if name == "native_reduced" else rel
                candidate, info = (solve_cvxpy if name == "cvxpy" else solve_native)(instance, boxes, active, abut)
                row = {"n": n, "repeat": repeat, "backend": name,
                       "wall_seconds": time.perf_counter() - wall, "cpu_seconds": time.process_time() - cpu,
                       "status": info["status"], "objective": info["objective"], "relations": len(active)}
                if candidate is None:
                    raise RuntimeError(f"Backend microbenchmark failed: {row}")
                measurements.append(row)
                pair.append(row)
            for row in pair[1:]:
                if abs(pair[0]["objective"] - row["objective"]) > 1e-5 * max(abs(pair[0]["objective"]), 1):
                    raise RuntimeError(f"Objective mismatch: {pair}")
    summaries = []
    for n in sorted({r["n"] for r in measurements}):
        row = {"n": n}
        for name in names:
            data = [r for r in measurements if r["n"] == n and r["backend"] == name]
            for clock in ("wall", "cpu"):
                row[f"{name}_median_{clock}_seconds"] = statistics.median(r[f"{clock}_seconds"] for r in data)
        row["backend_wall_speed_ratio"] = row["cvxpy_median_wall_seconds"] / row["native_median_wall_seconds"]
        if args.include_reduced_native:
            row["native_reduction_wall_speed_ratio"] = row["native_median_wall_seconds"] / row["native_reduced_median_wall_seconds"]
        summaries.append(row)
    report = {"scope": "Backend-only paired microbenchmark. Not official solve runtime or a competition score.",
              "arguments": vars(args), "sources_sha256": {name: hashlib.sha256((ROOT / "solvers" / name).read_bytes()).hexdigest()
                                                           for name in ("joint_socp.py", "native_socp.py")},
              "summary": summaries, "measurements": measurements}
    path = ROOT / args.output
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(summaries, indent=2))


if __name__ == "__main__":
    main()

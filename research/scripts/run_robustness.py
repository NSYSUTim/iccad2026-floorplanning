"""Independent synthetic geometry stress tests; these are NOT contest scores.

Inputs are generated here, without FloorSet files. A guillotine partition supplies
consistent immutable dimensions/poses and possible group/boundary constraints.
Only the masked seven-argument interface is passed to the optimizer.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "vendor/FloorSet/iccad2026contest"))


def synthetic_input(n, seed, scale=1.0, mode="mixed"):
    import numpy as np
    import torch

    rng = np.random.default_rng(seed)
    rectangles = [[0, 0, 128, 128]]
    while len(rectangles) < n:
        eligible = [i for i, r in enumerate(rectangles) if max(r[2:]) >= 8]
        if not eligible:
            raise RuntimeError("Synthetic partition exhausted")
        i = max(eligible, key=lambda j: rectangles[j][2] * rectangles[j][3] * rng.uniform(.7, 1.3))
        x, y, w, h = rectangles.pop(i)
        axis = 0 if w * rng.uniform(.7, 1.3) >= h else 1
        if (w, h)[axis] < 8:
            axis = 1 - axis
        length = (w, h)[axis]
        cut = int(rng.integers(4, length - 3))
        rectangles.extend([[x, y, cut, h], [x + cut, y, w - cut, h]] if axis == 0
                          else [[x, y, w, cut], [x, y + cut, w, h - cut]])
    layout = np.asarray(rectangles, dtype=np.float64)
    flags = np.zeros((n, 5), dtype=np.float32)
    order = rng.permutation(n)
    if mode == "preplaced":
        flags[:, 1] = 1
    elif mode == "fixed":
        flags[:, 0] = 1
    elif mode != "soft":
        flags[order[:max(1, n // 12)], 1] = 1
        flags[order[max(1, n // 12):n // 5], 0] = 1

    # Identical source dimensions make each chosen MIB group consistent.
    shapes = {}
    for i, row in enumerate(layout):
        shapes.setdefault(tuple(row[2:]), []).append(i)
    group = 1
    for members in shapes.values():
        if len(members) > 1 and group <= 3:
            flags[members[:4], 2] = group
            group += 1

    # Grouping targets are connected in the constructed partition.
    adjacent = [[] for _ in range(n)]
    for i in range(n):
        for j in range(i + 1, n):
            a, b = layout[i], layout[j]
            dx = min(a[0] + a[2], b[0] + b[2]) - max(a[0], b[0])
            dy = min(a[1] + a[3], b[1] + b[3]) - max(a[1], b[1])
            if (dx == 0 and dy > 0) or (dy == 0 and dx > 0):
                adjacent[i].append(j)
                adjacent[j].append(i)
    used = set()
    for group, start in enumerate(order[:3], 1):
        if int(start) in used:
            continue
        members, queue = [], [int(start)]
        while queue and len(members) < 5:
            i = queue.pop(0)
            if i in used:
                continue
            used.add(i)
            members.append(i)
            queue.extend(rng.permutation(adjacent[i]).tolist())
        flags[members, 3] = group
    for i, (x, y, w, h) in enumerate(layout):
        code = (1 if x == 0 else 0) + (2 if x + w == 128 else 0)
        code += (8 if y == 0 else 0) + (4 if y + h == 128 else 0)
        if rng.random() < .6:
            flags[i, 4] = code

    pins = rng.uniform(0, 128, size=(12, 2))
    pins[:6, 0] = 0
    pins[6:, 1] = 128
    i = rng.integers(0, n, size=3 * n)
    j = (i + rng.integers(1, n, size=3 * n)) % n
    b2b = np.column_stack((i, j, rng.uniform(.05, 1, size=3 * n)))
    p2b = np.column_stack((rng.integers(0, len(pins), size=n), rng.integers(0, n, size=n),
                          rng.uniform(.05, 1, size=n)))
    target = np.full((n, 4), -1.)
    layout *= scale
    preplaced = flags[:, 1] != 0
    fixed = (flags[:, 0] != 0) & ~preplaced
    target[preplaced] = layout[preplaced]
    target[fixed, 2:] = layout[fixed, 2:]
    tensor = lambda a: torch.as_tensor(a, dtype=torch.float32)
    return (n, tensor(np.prod(layout[:, 2:], axis=1)), tensor(b2b), tensor(p2b), tensor(pins * scale),
            tensor(flags), tensor(target))


def main():
    parser = argparse.ArgumentParser(__doc__)
    parser.add_argument("--name", required=True)
    parser.add_argument("--optimizer", default="solvers/trinity_joint.py")
    parser.add_argument("--model-dir", default="models/Trinity/d192")
    parser.add_argument("--relation-reduction", action="store_true")
    parser.add_argument("--socp-backend", choices=["cvxpy", "native"], default="cvxpy")
    parser.add_argument("--repair-topology", action="store_true")
    parser.add_argument("--topology-policy", choices=["raw", "boundary", "groups", "constraints"], default="raw")
    parser.add_argument("--polish-steps", type=int, default=2)
    parser.add_argument("--polish-min-violation", type=float, default=.1)
    parser.add_argument("--polish-min-area-ratio", type=float, default=1.01)
    args = parser.parse_args()
    folder = ROOT / "results" / args.name
    folder.mkdir(parents=True, exist_ok=False)
    os.environ.update(MPLCONFIGDIR=str(ROOT / ".cache/matplotlib"), WANDB_MODE="disabled",
                      HF_HOME=str(ROOT / ".cache/huggingface"),
                      FLOORPLAN_MODEL_DIR=str((ROOT / args.model_dir).resolve()),
                      FLOORPLAN_REFINE_STEPS="0", FLOORPLAN_SAMPLES="1", FLOORPLAN_SEED="20261206",
                      FLOORPLAN_EXACT_CONTACTS="1", FLOORPLAN_SAMPLING_STEPS="8",
                      FLOORPLAN_REDUCE_RELATIONS="1" if args.relation_reduction else "0",
                      FLOORPLAN_SOCP_BACKEND=args.socp_backend,
                      FLOORPLAN_TOPOLOGY_REPAIR="1" if args.repair_topology else "0",
                      FLOORPLAN_TOPOLOGY_POLICY=args.topology_policy,
                      FLOORPLAN_POLISH_STEPS=str(args.polish_steps),
                      FLOORPLAN_POLISH_MIN_V=str(args.polish_min_violation),
                      FLOORPLAN_POLISH_MIN_AREA_RATIO=str(args.polish_min_area_ratio),
                      FLOORPLAN_PROFILE_PATH=str(folder / "profiles.jsonl"))
    import numpy as np
    import torch
    from dataclasses import asdict
    from iccad2026_evaluate import evaluate_solution, ContestEvaluator

    torch.set_num_threads(2)
    torch.set_num_interop_threads(1)
    # This loads only the optimizer, never the official dataset.
    optimizer = ContestEvaluator(verbose=False)._load_optimizer(str(ROOT / args.optimizer))
    snapshot = folder / "source_snapshot"
    snapshot.mkdir()
    for path in (ROOT / "solvers").glob("*.py"):
        shutil.copy2(path, snapshot / path.name)
    shutil.copy2(__file__, snapshot / Path(__file__).name)
    for path in (ROOT / "vendor/Trinity/src/trinity/floorplan/legalize/pack_lp.py",
                 ROOT / "vendor/Trinity/src/trinity/floorplan/legalize/scale_pack.py"):
        dest = snapshot / path.relative_to(ROOT)
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, dest)
    settings = [(n, seed, 1., "mixed") for seed in (6001, 6002, 6003) for n in (21, 40, 60, 80, 100, 120)]
    settings += [(120, 6004, .1, "mixed"), (120, 6005, 10., "mixed"),
                 (60, 6006, 1., "soft"), (60, 6007, 1., "fixed"), (60, 6008, 1., "preplaced")]
    rows = []
    for n, seed, scale, mode in settings:
        inputs = synthetic_input(n, seed, scale, mode)
        preserved = [t.clone() for t in inputs[1:]]
        started = time.perf_counter()
        positions = optimizer.solve(*inputs)
        elapsed = time.perf_counter() - started
        m = evaluate_solution({"positions": positions, "runtime": elapsed}, {}, inputs[5], inputs[2],
                              inputs[3], inputs[4], inputs[1], inputs[6])
        metrics = asdict(m)
        # No synthetic quality score or contest rank: references are not provided.
        for key in ("cost", "hpwl_baseline", "hpwl_gap", "bbox_area_baseline", "area_gap"):
            metrics.pop(key)
        row = {"n": n, "seed": seed, "scale": scale, "mode": mode,
               "input_unchanged": all(torch.equal(a, b) for a, b in zip(inputs[1:], preserved)),
               "nonnegative_finite": bool(np.isfinite(positions).all() and np.min(np.asarray(positions)[:, :2]) >= -1e-9),
               "metrics": metrics, "positions": positions}
        rows.append(row)
        with (folder / "cases.jsonl").open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(row) + "\n")
        print(json.dumps({k: row[k] for k in ("n", "seed", "scale", "mode", "input_unchanged", "nonnegative_finite")}
                         | {"feasible": m.is_feasible, "seconds": elapsed}), flush=True)
    report = {"benchmark": "Independent synthetic guillotine-partition stress test; not contest data/scores",
              "settings": vars(args), "cases": len(rows),
              "hard_feasible": sum(r["metrics"]["is_feasible"] for r in rows),
              "nonnegative_finite": sum(r["nonnegative_finite"] for r in rows),
              "unchanged_inputs": sum(r["input_unchanged"] for r in rows),
              "total_solve_seconds": sum(r["metrics"]["runtime_seconds"] for r in rows)}
    (folder / "summary.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2), flush=True)
    if report["hard_feasible"] != len(rows) or report["nonnegative_finite"] != len(rows) or report["unchanged_inputs"] != len(rows):
        raise SystemExit(1)


if __name__ == "__main__":
    main()

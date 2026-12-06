"""Official geometry re-evaluation of cached public-baseline outputs.

No inference is rerun, so this is NOT an end-to-end timing benchmark. Only the
negative layouts receive the shared input-only nonnegative LP/fallback. Labels
are used by the original evaluator after repair, never by the repair function.
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "vendor/FloorSet/iccad2026contest"))
import numpy as np
import torch
from iccad2026_evaluate import ContestEvaluator, evaluate_solution, compute_cost, compute_total_score
from solvers.trinity_adapter import input_instance, nonnegative_repack, _valid


def main():
    torch.set_num_threads(2)
    evaluator = ContestEvaluator(str(ROOT / "data"), verbose=False)
    evaluator._load_dataset()
    summaries = {}
    for label, name in (("alpha", "related_alpha_contest_val100"),
                        ("opc", "related_opc_input_only_v3_val100")):
        source = ROOT / "results" / name / "official_result.json"
        raw = json.loads(source.read_text())
        rows, changes = [], []
        folder = ROOT / "results" / (name + "_nonnegative_topology_audit")
        folder.mkdir(parents=True, exist_ok=True)
        for previous in raw["test_results"]:
            idx, n = previous["test_id"], previous["block_count"]
            sample = evaluator.dataset[idx]
            areas, b2b, p2b, pins, flags = sample["input"]
            baseline, target = evaluator._extract_baseline(idx, sample["label"], b2b, p2b, pins, n)
            allowed = torch.full((n, 4), -1.)
            for i in range(n):
                if flags[i, 1] != 0:
                    allowed[i] = torch.tensor(target[i])
                elif flags[i, 0] != 0:
                    allowed[i, 2:] = torch.tensor(target[i][2:])
            inst = input_instance(n, areas, b2b, p2b, pins, flags, allowed)
            boxes = np.asarray(previous["positions"], dtype=float)
            repair = bool((boxes[:, :2] < -1e-9).any())
            fixed = nonnegative_repack(inst, boxes, repair_topology=True) if repair else boxes
            if not _valid(inst, fixed):
                raise ValueError(f"Repair failed: {label}, {idx}")
            # This call is evaluation only. Neither baseline nor target is
            # supplied to nonnegative_repack above.
            metrics = evaluate_solution({"positions": fixed.tolist(), "runtime": 0.},
                                        baseline, flags, b2b, p2b, pins, areas, target, median_runtime=1.)
            cost = compute_cost(metrics.hpwl_gap, metrics.area_gap, metrics.violations_relative, 1., metrics.is_feasible)
            if not repair and abs(cost - previous["cost"]) > 1e-10:
                raise ValueError(f"Unchanged-layout evaluation differs: {label}, {idx}")
            row = {"test_id": idx, "block_count": n, "repaired": repair,
                   "is_feasible": metrics.is_feasible, "nonnegative": bool((fixed[:, :2] >= -1e-9).all()),
                   "cost": cost, "hpwl_gap": metrics.hpwl_gap, "area_gap": metrics.area_gap,
                   "violations_relative": metrics.violations_relative, "positions": fixed.tolist()}
            rows.append(row)
            if repair:
                changes.append({"test_id": idx, "block_count": n, "before": previous["cost"], "after": cost})
                np.savez_compressed(folder / f"repair_n{n}.npz", before=boxes, selected=fixed,
                                    constraints=inst.constraints, target_positions=inst.target_positions,
                                    area_targets=inst.area_targets)
        result = {"kind": "Offline official geometry re-evaluation; no new inference or timing claim",
                  "source": str(source.relative_to(ROOT)), "runtime_factor": 1.,
                  "repair": "Common input-only nonnegative LP with anchor/path relation repair and shelf fallback; only negative layouts",
                  "total_score": compute_total_score([r["cost"] for r in rows], [r["block_count"] for r in rows]),
                  "cases": len(rows), "feasible": sum(r["is_feasible"] for r in rows),
                  "nonnegative": sum(r["nonnegative"] for r in rows), "changed": changes, "test_results": rows}
        (folder / "quality_audit.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
        summaries[label] = {k: v for k, v in result.items() if k != "test_results"}
    print(json.dumps(summaries, indent=2))


if __name__ == "__main__":
    main()

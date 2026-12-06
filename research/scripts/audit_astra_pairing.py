"""Re-evaluate the actual Astra starts from the same guarded-hybrid run.

Across separate processes Astra starts are not assumed identical. This audit
compares each saved start with that call's guarded result, using labels only in
the original evaluator after the reference-free inference selection is done.
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "vendor/FloorSet/iccad2026contest"))
import numpy as np
import torch
from iccad2026_evaluate import ContestEvaluator, evaluate_solution, compute_cost, compute_total_score


def main():
    torch.set_num_threads(2)
    folder = ROOT / "results/related_astra_guarded_common_val100"
    result = json.loads((folder / "official_result.json").read_text())
    earlier = json.loads((ROOT / "results/related_astra_input_only_val100/official_result.json").read_text())
    previous = {r["test_id"]: r for r in earlier["test_results"]}
    evaluator = ContestEvaluator(str(ROOT / "data"), verbose=False)
    evaluator._load_dataset()
    stages = {int(path.stem.split("_n")[-1]): path for path in (folder / "stages").glob("incumbent_case_*.npz")}
    rows, exact_previous, exact_selected = [], 0, 0
    for row in result["test_results"]:
        idx, n = row["test_id"], row["block_count"]
        values = np.load(stages[n])
        start = values["initial"]
        exact_previous += int(np.array_equal(start, np.asarray(previous[idx]["positions"])))
        exact_selected += int(np.array_equal(values["selected"], np.asarray(row["positions"])))
        sample = evaluator.dataset[idx]
        area, b2b, p2b, pins, flags = sample["input"]
        baseline, target = evaluator._extract_baseline(idx, sample["label"], b2b, p2b, pins, n)
        metrics = evaluate_solution({"positions": start.tolist(), "runtime": 0.}, baseline,
                                    flags, b2b, p2b, pins, area, target, median_runtime=1.)
        initial_cost = compute_cost(metrics.hpwl_gap, metrics.area_gap, metrics.violations_relative, 1., metrics.is_feasible)
        if row["cost"] > initial_cost + 1e-8:
            raise ValueError(f"Guard worsened official quality: {idx}")
        rows.append({"test_id": idx, "block_count": n, "initial_cost": initial_cost,
                     "selected_cost": row["cost"], "initial_feasible": metrics.is_feasible})
    summary = {"kind": "Paired quality audit using starts saved in this same inference run",
               "cases": len(rows), "initial_feasible": sum(r["initial_feasible"] for r in rows),
               "initial_weighted_cost": compute_total_score([r["initial_cost"] for r in rows], [r["block_count"] for r in rows]),
               "selected_weighted_cost": result["total_score"],
               "better": sum(r["selected_cost"] < r["initial_cost"] - 1e-7 for r in rows),
               "equal": sum(abs(r["selected_cost"] - r["initial_cost"]) <= 1e-7 for r in rows),
               "worse": sum(r["selected_cost"] > r["initial_cost"] + 1e-7 for r in rows),
               "selected_stage_matches_official": exact_selected,
               "exact_start_matches_earlier_separate_astra_run": exact_previous,
               "cross_run_limit": "Separate-process Astra starts differ; do not ascribe that difference solely to repair or precision.",
               "test_results": rows}
    (folder / "paired_start_audit.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(json.dumps({k: v for k, v in summary.items() if k != "test_results"}, indent=2))


if __name__ == "__main__":
    main()

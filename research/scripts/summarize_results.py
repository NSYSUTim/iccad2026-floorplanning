"""Collect results computed by Intel's evaluator; never recompute or change scores."""
import csv
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main():
    rows = []
    for path in sorted((ROOT / "results").glob("*/official_result.json")):
        if (path.parent / "INVALID_RUN.json").exists():
            continue
        result = json.loads(path.read_text(encoding="utf-8"))
        tests = result["test_results"]
        case_ids = sorted(t["test_id"] for t in tests)
        rows.append({"experiment": path.parent.name, "num_tests": len(tests),
                     "case_set_id": hashlib.sha256(json.dumps(case_ids).encode()).hexdigest()[:12],
                     "feasible": sum(t["is_feasible"] for t in tests),
                     "official_local_score": result["total_score"],
                     "total_solve_seconds": sum(t["runtime_seconds"] for t in tests),
                     "mean_hpwl_gap": sum(t["hpwl_gap"] for t in tests) / len(tests),
                     "mean_area_gap": sum(t["area_gap"] for t in tests) / len(tests),
                     "mean_soft_violation": sum(t["violations_relative"] for t in tests) / len(tests),
                     "errors": sum(bool(t["error"]) for t in tests)})
    if rows:
        with (ROOT / "results/experiment_comparison.csv").open("w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)
        (ROOT / "results/experiment_index.json").write_text(
            json.dumps({"scoring": "Original Intel local evaluator, RuntimeFactor=1. Only compare matching case_set_id.",
                        "experiments": rows}, indent=2), encoding="utf-8")
    print(json.dumps(rows, indent=2))


if __name__ == "__main__":
    main()

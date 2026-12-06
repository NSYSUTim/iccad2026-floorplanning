"""Analyze saved official results without replacing or redefining their scores."""
from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def read_jsonl(path):
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


def mean(values):
    return sum(values) / len(values) if values else None


def main():
    parser = argparse.ArgumentParser(__doc__)
    parser.add_argument("name")
    parser.add_argument("--compare")
    args = parser.parse_args()
    folder = ROOT / "results" / args.name
    result = json.loads((folder / "official_result.json").read_text(encoding="utf-8"))
    cases = result["test_results"]
    profiles = read_jsonl(folder / "profiles.jsonl")
    joint = read_jsonl(folder / "joint_profiles.jsonl")
    retries = read_jsonl(folder / "retry_profiles.jsonl")
    exact = read_jsonl(folder / "exact_profiles.jsonl")
    report = {"experiment": args.name, "official_local_score": result["total_score"],
              "num_cases": len(cases), "feasible": sum(c["is_feasible"] for c in cases),
              "errors": sum(bool(c["error"]) for c in cases),
              "total_solve_seconds": sum(c["runtime_seconds"] for c in cases),
              "mean_hpwl_gap": mean([c["hpwl_gap"] for c in cases]),
              "mean_area_gap": mean([c["area_gap"] for c in cases]),
              "mean_soft_violation": mean([c["violations_relative"] for c in cases]),
              "zero_soft_violation_cases": sum(c["violations_relative"] == 0 for c in cases),
              "cases_cost_at_most_1_1": sum(c["cost"] <= 1.1 for c in cases),
              "cases_cost_above_2": sum(c["cost"] > 2 for c in cases),
              "worst_cost_cases": sorted([{k: c[k] for k in (
                  "test_id", "block_count", "cost", "hpwl_gap", "area_gap", "violations_relative")}
                  for c in cases], key=lambda c: -c["cost"])[:12]}
    if profiles:
        report["stage_seconds"] = {key: sum(p[key] for p in profiles) for key in (
            "initialize_seconds", "refine_seconds", "legalize_seconds")}
        report["shelf_fallback_cases"] = sum(p["used_shelf_fallback"] for p in profiles)
        report["legalizer_rungs"] = dict(Counter(str(info.get("rung"))
                                                for p in profiles for info in p["legalizer"]))
        direct = [info for p in profiles for info in p.get("direct_repairs", [])]
        if direct:
            report["direct"] = {"statuses": dict(Counter(info["status"] for info in direct)),
                                "lp_fallbacks": sum(info.get("used_lp_fallback", False) for info in direct)}
    if joint:
        report["joint"] = {"accepted_cases": sum(p["accepted"] for p in joint),
                           "extra_seconds": sum(p["extra_seconds"] for p in joint),
                           "statuses": dict(Counter(info["status"] for p in joint for info in p["repairs"])),
                           "pareto_regressions": [p["block_count"] for p in joint
                               if any(a > b + 1e-7 * max(abs(b), 1) for a, b in zip(p["after"], p["before"]))]}
    if retries:
        report["retry"] = {"attempts": len(retries),
                           "accepted_cases": sum(p["repair"]["accepted"] for p in retries),
                           "extra_seconds": sum(p["extra_seconds"] for p in retries),
                           "statuses": dict(Counter(p["repair"]["status"] for p in retries))}
    if exact:
        report["exact_area"] = {"attempts": len(exact), "accepted_cases": sum(p["accepted"] for p in exact),
                                "extra_seconds": sum(p["seconds"] for p in exact),
                                "statuses": dict(Counter(r["status"] for p in exact for r in p["history"])),
                                "quality_bounds_above_1": [p["block_count"] for p in exact if p["quality_ratio_bound"] > 1 + 1e-9]}
    if args.compare:
        other = json.loads((ROOT / "results" / args.compare / "official_result.json").read_text(encoding="utf-8"))
        previous = {c["test_id"]: c for c in other["test_results"]}
        pairs = [(c, previous[c["test_id"]]) for c in cases if c["test_id"] in previous]
        report["comparison"] = {"experiment": args.compare, "shared_cases": len(pairs),
                                "same_complete_case_set": set(previous) == {c["test_id"] for c in cases},
                                "previous_official_local_score": other["total_score"],
                                "cost_better": sum(a["cost"] < b["cost"] - 1e-7 for a, b in pairs),
                                "cost_worse": sum(a["cost"] > b["cost"] + 1e-7 for a, b in pairs),
                                "cost_equal": sum(abs(a["cost"] - b["cost"]) <= 1e-7 for a, b in pairs)}
    (folder / "analysis.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()

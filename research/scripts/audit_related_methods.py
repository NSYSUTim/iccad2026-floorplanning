"""Summarize source-pinned method comparisons without changing official scores.

Run after the related_* evaluations. No solver is called by this analysis.
"""
from __future__ import annotations

import hashlib
import json
import math
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "vendor/FloorSet/iccad2026contest"))
NAMES = {
    "d192_lp": "related_d192_lp_zero_refine_val100",
    "before_exact_area": "joint_native_reduced_path_val100",
    "current": "joint_exact_native_val100",
    "official_replay": "official_entrypoint_val100",
    "current_frozen_replay": "related_current_frozen_val100",
    "opc_input_only": "related_opc_input_only_v3_val100",
    "astra": "related_astra_input_only_val100",
    "astra_common_backend": "related_astra_guarded_common_val100",
    "alpha": "related_alpha_contest_val100",
    "parsac_staged": "related_parsac_staged2k_val100",
    "wire_weight1": "related_wire_weight1_val100",
    "wire_pareto": "related_wire_pareto_v2_val100",
    "wire_ordered": "related_wire_ordered_val100",
}


def read_result(name):
    folder = ROOT / "results" / name
    if (folder / "INVALID_RUN.md").exists() or (folder / "INVALID_RUN.json").exists():
        raise ValueError(f"Invalid run excluded: {name}")
    path = folder / "official_result.json"
    if not path.exists():
        return None
    result = json.loads(path.read_text(encoding="utf-8"))
    rows = result["test_results"]
    weights = np.exp(np.array([r["block_count"] for r in rows]) / 12)
    weights /= weights.sum()
    recomputed = float(weights @ np.array([r["cost"] for r in rows]))
    if not math.isclose(recomputed, result["total_score"], rel_tol=1e-12, abs_tol=1e-12):
        raise ValueError(f"Weighted score mismatch: {name}")
    summary = {
        "experiment": name,
        "cases": len(rows),
        "feasible": sum(r["is_feasible"] for r in rows),
        "errors": sum(bool(r["error"]) for r in rows),
        "weighted_cost": result["total_score"],
        "unweighted_mean_cost": float(np.mean([r["cost"] for r in rows])),
        "zero_soft_violation_cases": sum(r["violations_relative"] == 0 for r in rows),
        "total_solve_seconds": sum(r["runtime_seconds"] for r in rows),
        "coordinate_audit": {
            "finite": all(np.isfinite(np.asarray(r["positions"])).all() for r in rows if r["positions"]),
            "nonnegative": all((np.asarray(r["positions"])[:, :2] >= -1e-9).all()
                               for r in rows if r["positions"]),
            "nonnegative_cases": sum(bool((np.asarray(r["positions"])[:, :2] >= -1e-9).all())
                                     for r in rows if r["positions"]),
            "negative_cases": [
                {"test_id": r["test_id"], "blocks": r["block_count"],
                 "min_coordinate": float(np.asarray(r["positions"])[:, :2].min())}
                for r in rows if r["positions"] and (np.asarray(r["positions"])[:, :2] < -1e-9).any()
            ],
        },
        "weighted_excess_top_cases": sorted([
            {"test_id": r["test_id"], "blocks": r["block_count"], "cost": r["cost"],
             "contribution_above_one": float(w * (r["cost"] - 1))}
            for r, w in zip(rows, weights)
        ], key=lambda x: -x["contribution_above_one"])[:10],
    }
    return result, summary


def paired(new, old):
    previous = {r["test_id"]: r for r in old["test_results"]}
    rows = new["test_results"]
    if set(previous) != {r["test_id"] for r in rows}:
        raise ValueError("Case sets do not match")
    deltas = [r["cost"] - previous[r["test_id"]]["cost"] for r in rows]
    return {
        "shared_cases": len(rows),
        "better": sum(d < -1e-7 for d in deltas),
        "equal": sum(abs(d) <= 1e-7 for d in deltas),
        "worse": sum(d > 1e-7 for d in deltas),
        "weighted_relative_reduction": 1 - new["total_score"] / old["total_score"],
        "changed_cases": [
            {"test_id": r["test_id"], "blocks": r["block_count"],
             "before": previous[r["test_id"]]["cost"], "after": r["cost"]}
            for r, d in zip(rows, deltas) if abs(d) > 1e-7
        ],
    }


def audit_soft_components(available, output):
    """Use only saved allowed constraints; compare reconstructed V to official V."""
    from trinity.floorplan.scoring.soft import check_soft
    from trinity.floorplan.types import FloorplanInstance, Placement

    instances = {}
    stage_dir = ROOT / "results" / NAMES["d192_lp"] / "stages"
    for path in sorted(stage_dir.glob("case_*.npz")):
        with np.load(path) as values:
            n = len(values["area_targets"])
            instances[n] = FloorplanInstance(
                n, values["area_targets"].copy(), values["constraints"].copy(),
                np.empty((0, 3)), np.empty((0, 3)), np.empty((0, 2)),
                values["target_positions"].copy(),
            )
    report = {}
    for key in ("d192_lp", "before_exact_area", "current", "astra", "opc_input_only",
                "alpha", "parsac_staged", "wire_weight1", "wire_pareto", "wire_ordered", "astra_common_backend"):
        if key not in available:
            continue
        rows = available[key][0]["test_results"]
        counts = {k: 0 for k in ("boundary", "grouping", "mib")}
        cases_with = counts.copy()
        matches = 0
        for row in rows:
            if row["error"]:
                continue
            soft = check_soft(Placement(np.asarray(row["positions"], dtype=float),
                                        instances[row["block_count"]]))
            if not math.isclose(soft.v_rel, row["violations_relative"], abs_tol=1e-12):
                raise ValueError(f"Soft-checker mismatch: {key}, {row['test_id']}")
            matches += 1
            for component in counts:
                value = int(getattr(soft, component))
                counts[component] += value
                cases_with[component] += int(value > 0)
        report[NAMES[key]] = {"violation_counts": counts, "cases_with_violation": cases_with,
                              "official_v_matches": matches, "cases": len(rows)}
    (output / "soft_components.json").write_text(json.dumps(report, indent=2), encoding="utf-8")


def audit_gain_concentration(current, previous, output):
    total_gain = previous["total_score"] - current["total_score"]
    baseline = {r["test_id"]: r for r in previous["test_results"]}
    normalizer = sum(math.exp(r["block_count"] / 12) for r in current["test_results"])
    gains = []
    for row in current["test_results"]:
        gain = (baseline[row["test_id"]]["cost"] - row["cost"]) * math.exp(row["block_count"] / 12) / normalizer
        if abs(gain) > 1e-12:
            gains.append({"test_id": row["test_id"], "blocks": row["block_count"],
                          "weighted_gain": gain, "fraction_total_gain": gain / total_gain})
    if not math.isclose(sum(r["weighted_gain"] for r in gains), total_gain, abs_tol=1e-12):
        raise ValueError("Weighted gain decomposition mismatch")
    (output / "exact_area_gain_concentration.json").write_text(json.dumps(gains, indent=2), encoding="utf-8")


def audit_contact_semantics(output):
    """Source-predicate calculation; this is not a native PARSAC execution."""
    from solvers.trinity_adapter import input_instance
    from solvers.trinity_joint import physical_metrics

    flags = np.zeros((2, 5))
    flags[:, 3] = 1
    inst = input_instance(2, np.ones(2), np.empty((0, 3)), np.empty((0, 3)),
                          np.empty((0, 2)), flags)
    rows = []
    for label, coordinate in (("positive_length_edge", (1., 0.)),
                              ("corner_only", (1., 1.)), ("separated", (1.1, 0.))):
        boxes = np.array([[0., 0., 1., 1.], [*coordinate, 1., 1.]])
        a, b = boxes
        # Native BlocksTouching uses inclusive endpoint comparisons.
        inclusive = all((b[d] <= a[d] <= b[d]+b[d+2]) or
                        (b[d] <= a[d]+a[d+2] <= b[d]+b[d+2]) for d in (0, 1))
        rows.append({"case": label, "source_predicate_connects": bool(inclusive),
                     "official_grouping_v_relative": physical_metrics(inst, boxes)[2]})
    source = ROOT / "vendor/parsac/src/c_src/ca_sa.cpp"
    payload = {"note": "Calculated source predicate versus original official geometry checker; no native call.",
               "source": str(source.relative_to(ROOT)),
               "source_sha256": hashlib.sha256(source.read_bytes()).hexdigest(), "cases": rows}
    (output / "contact_semantics.json").write_text(json.dumps(payload, indent=2), encoding="utf-8")


def audit_wire_study(available, output):
    report = {}
    base = available["current"][0]
    base_positions = {r["block_count"]: np.asarray(r["positions"]) for r in base["test_results"]}
    for key in ("wire_weight1", "wire_pareto", "wire_ordered"):
        if key not in available:
            continue
        folder = ROOT / "results" / NAMES[key]
        row = {"paired_against_current": paired(available[key][0], base)}
        profiles = folder / "wire_profiles.jsonl"
        if profiles.exists():
            values = [json.loads(line) for line in profiles.read_text().splitlines()]
            row.update(accepted=sum(r["accepted"] for r in values),
                       status_counts={str(s): sum(r["status"] == s for r in values) for s in set(r["status"] for r in values)},
                       total_added_lp_seconds=sum(r["seconds"] for r in values),
                       median_added_lp_seconds=float(np.median([r["seconds"] for r in values])),
                       max_added_lp_seconds=max(r["seconds"] for r in values),
                       max_variables=max((r["variables"] for r in values if "variables" in r), default=None))
            matches = []
            for path in sorted((folder / "stages").glob("wire_case_*.npz")):
                with np.load(path) as data:
                    boxes = data["baseline"]
                    matches.append(bool(np.array_equal(boxes, base_positions[len(boxes)])))
            row["incumbent_identity"] = {"paired": len(matches), "exact_matches": sum(matches)}
        report[key] = row
    (output / "wire_study.json").write_text(json.dumps(report, indent=2), encoding="utf-8")


def main():
    output = ROOT / "results" / "related_methods_review"
    output.mkdir(parents=True, exist_ok=True)
    loaded = {key: read_result(name) for key, name in NAMES.items()}
    available = {key: value for key, value in loaded.items() if value is not None}
    report = {
        "date": "2026-12-06 Asia/Taipei",
        "protocol": "Unmodified Intel public validation 100; RuntimeFactor=1. Lower is better.",
        "runtime_limit": "Desktop study runs, some concurrent, with software-specific core usage. No equal-budget frontier or speed claim.",
        "experiments": {key: value[1] for key, value in available.items()},
        "pending_runs": [key for key, value in loaded.items() if value is None],
    }
    current = available["current"][0]
    report["paired_current_against"] = {
        key: paired(current, value[0]) for key, value in available.items()
        if key not in ("current", "official_replay", "current_frozen_replay") and value[1]["errors"] == 0
    }
    if "current_frozen_replay" in available:
        replay = available["current_frozen_replay"][0]
        previous = {r["test_id"]: r for r in current["test_results"]}
        report["frozen_replay_identity"] = {
            "cases": len(replay["test_results"]),
            "exact_cost_matches": sum(r["cost"] == previous[r["test_id"]]["cost"]
                                      for r in replay["test_results"]),
            "exact_position_matches": sum(r["positions"] == previous[r["test_id"]]["positions"]
                                          for r in replay["test_results"]),
        }
    left = ROOT / "results" / NAMES["d192_lp"] / "stages"
    right = ROOT / "results" / NAMES["current"] / "stages"
    raw_matches = []
    for path in sorted(left.glob("case_*.npz")):
        other = right / path.name
        if other.exists():
            with np.load(path) as a, np.load(other) as b:
                raw_matches.append(bool(np.array_equal(a["raw"], b["raw"])))
    report["raw_candidate_pairing"] = {"paired": len(raw_matches), "exact_matches": sum(raw_matches)}
    before_matches = []
    before_dir = ROOT / "results" / NAMES["before_exact_area"] / "stages"
    for path in sorted(before_dir.glob("case_*.npz")):
        other = right / path.name
        if other.exists():
            with np.load(path) as a, np.load(other) as b:
                before_matches.append(bool(np.array_equal(a["raw"], b["raw"])))
    report["raw_before_exact_pairing"] = {
        "paired": len(before_matches), "exact_matches": sum(before_matches)
    }
    report["wire_experiment_raw_pairing"] = {}
    for key in ("wire_weight1", "wire_pareto", "wire_ordered"):
        if key not in available:
            continue
        folder = ROOT / "results" / NAMES[key] / "stages"
        matches = []
        for path in sorted(right.glob("case_*.npz")):
            other = folder / path.name
            if other.exists():
                with np.load(path) as a, np.load(other) as b:
                    matches.append(bool(np.array_equal(a["raw"], b["raw"])))
        report["wire_experiment_raw_pairing"][key] = {
            "paired": len(matches), "exact_matches": sum(matches)}
    if "wire_pareto" in available:
        selected = available["wire_pareto"][0]
        report["paired_wire_pareto_against"] = {
            key: paired(selected, value[0]) for key, value in available.items()
            if key != "wire_pareto" and len(value[0]["test_results"]) == 100
        }
        base_by_n = {r["block_count"]: np.asarray(r["positions"]) for r in current["test_results"]}
        matches = []
        for path in sorted((ROOT / "results" / NAMES["wire_pareto"] / "stages").glob("wire_case_*.npz")):
            with np.load(path) as values:
                boxes = values["baseline"]
                matches.append(bool(np.array_equal(boxes, base_by_n[len(boxes)])))
        report["wire_pareto_incumbent_identity"] = {"paired": len(matches), "exact_matches": sum(matches)}
    n = np.arange(21, 121)
    weights = np.exp(n / 12)
    report["weight_on_100_to_120_blocks"] = float(weights[n >= 100].sum() / weights.sum())
    report["official_source_sha256"] = {
        str(p.relative_to(ROOT)): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in (ROOT / "vendor/FloorSet/iccad2026contest/iccad2026_evaluate.py",
                  ROOT / "vendor/FloorSet/iccad2026contest/optimizer_template.py")
    }
    (output / "audit.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    audit_soft_components(available, output)
    audit_gain_concentration(current, available["before_exact_area"][0], output)
    audit_contact_semantics(output)
    audit_wire_study(available, output)

    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    names = ["d192_lp", "before_exact_area", "current"]
    labels = ["Same Trinity small model + LP", "+ joint geometry / topology repair", "+ conditional exact-area repair"]
    values = [available[key][1]["weighted_cost"] for key in names]
    fig, ax = plt.subplots(figsize=(9, 3.6), layout="constrained")
    bars = ax.barh(labels[::-1], values[::-1], color=["#176d70", "#6b9da0", "#a9bbc2"])
    for bar, value in zip(bars, values[::-1]):
        ax.text(value + .015, bar.get_y() + bar.get_height() / 2, f"{value:.6f}", va="center")
    ax.set_xlim(0, max(values) * 1.13)
    ax.set_xlabel("Official local weighted cost, R=1 (lower is better)")
    ax.set_title("Same model, same raw candidates on all 100 development cases")
    ax.spines[["top", "right"]].set_visible(False)
    fig.savefig(output / "controlled_geometry_comparison.png", dpi=170)
    plt.close(fig)
    wire_keys = ["current", "wire_weight1", "wire_pareto", "wire_ordered"]
    if all(key in available for key in wire_keys):
        labels = ["Frozen pipeline C", "C with HPWL in joint objective", "C + full fixed-shape LP",
                  "C + ordered-center LP"]
        costs = [available[key][1]["weighted_cost"] for key in wire_keys]
        fig, ax = plt.subplots(figsize=(9, 3.3), layout="constrained")
        ax.axvline(costs[0], color="#9ba7ad", linewidth=1, linestyle="--")
        ax.scatter(costs, range(4), s=65, c=["#677780", "#b04740", "#176d70", "#568f91"])
        for y, cost in enumerate(costs):
            ax.annotate(f"{cost:.6f}", (cost, y), xytext=(7, 0), textcoords="offset points", va="center")
        ax.set_yticks(range(4), labels)
        ax.invert_yaxis()
        ax.set_xlim(min(costs)-.004, max(costs)+.013)
        ax.set_xlabel("Official local weighted cost, R=1 (lower is better)")
        ax.set_title("Same Trinity samples on 100 development cases; quality only")
        ax.spines[["top", "right"]].set_visible(False)
        fig.savefig(output / "wire_objective_ablation.png", dpi=170)
        plt.close(fig)
    print(json.dumps({"output": str(output / "audit.json"),
                      "scores": {key: value[1]["weighted_cost"] for key, value in available.items()},
                      "raw_pairing": report["raw_candidate_pairing"],
                      "current_vs_lp": {k: v for k, v in report["paired_current_against"]["d192_lp"].items()
                                        if k != "changed_cases"},
                      "pending": report["pending_runs"]}, indent=2))


if __name__ == "__main__":
    main()

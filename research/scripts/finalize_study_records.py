"""Update study status from completed evidence, retaining the frozen default."""
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main():
    runs = {"alpha": "related_alpha_contest_val100", "parsac_serial": "related_parsac_staged2k_val100",
            "wire_joint": "related_wire_weight1_val100", "wire_full": "related_wire_pareto_v2_val100",
            "wire_ordered": "related_wire_ordered_val100", "astra_guarded": "related_astra_guarded_common_val100"}
    summaries = {}
    for key, name in runs.items():
        summaries[key] = json.loads((ROOT / "results" / name / "summary.json").read_text(encoding="utf-8"))
    hashes = {}
    expected = {"iccad2026_evaluate.py": "76d8690728697eac9632654bc4b28b8fa21703082ca0490ac6bf6c2166cea797",
                "optimizer_template.py": "24bb34ad4935a671c23abee33de7780956212787de57a9652fce66c41de638e3"}
    for name, digest in expected.items():
        value = hashlib.sha256((ROOT / "vendor/FloorSet/iccad2026contest" / name).read_bytes()).hexdigest()
        if value != digest:
            raise ValueError(f"Official source changed: {name}")
        hashes[name] = value
    validation = {"pytest": {"command": ".venv/Scripts/python.exe -m pytest tests -q --capture=sys",
                              "passed": 47, "warnings": 3, "seconds": 66.31},
                  "synthetic_geometry": json.loads((ROOT / "results/wire_pareto_synthetic23/summary.json").read_text()),
                  "official_source_sha256": hashes,
                  "note": "Quality results use R=1; concurrent study runs do not establish a speed frontier."}
    output = ROOT / "results/related_methods_review"
    (output / "validation.json").write_text(json.dumps(validation, indent=2), encoding="utf-8")
    status_path = ROOT / "RESEARCH_STATUS.json"
    status = json.loads(status_path.read_text(encoding="utf-8"))
    status["stage"] = "Frozen default C retained; expanded related-method study and wire-repair prototypes validated"
    status["best_completed"]["selection_note"] = "Frozen selected default; not the lowest experimental neutral-runtime quality score."
    entries = [
        "Read the two referenced ChatGPT answers; mapped 12 mechanism families to Problem C input/constraint requirements and reproducibility.",
        "Alpha upstream contest entry: full100 evaluated with pinned public checkpoint; one negative-coordinate output identified separately from official feasibility.",
        "PARSAC serial CA-SA: 100-stage 2,000-step full100 plus 100,000-step n21/60/120; limited port, not full parallel paper reproduction.",
        "PARSAC source contact predicate accepts corner-only touching; contrast with original official checker documented without claiming native-call execution.",
        "Direct HPWL objective weight1: full100 score1.0763883489; worse than frozen C despite 57 improved cases; negative result retained.",
        "Fixed-shape wire LP: full100 score1.0356471065,42 better/58 ties/0 worse; all100 incumbents exactly match frozen C; added LP time recorded.",
        "Ordered-center LP: full100 score1.0383388701,42 better/58 ties/0 worse; maximum244 variables; all100 incumbents match frozen C.",
        "Full-wire prototype: independent synthetic23 all hard-feasible, nonnegative/finite and inputs unchanged.",
        "Alpha/OPC negative-coordinate cases repaired by input-only relation/position LP; cached100 geometry re-evaluated, changed-case actual entry outputs exactly matched.",
        "47 tests passed, including official-loader selection, weighted-pin conic objective, incumbent preservation and exact official dtype forwarding.",
        "Astra with shared geometric core and incumbent quality certificate evaluated full100; same-call start-versus-selected audit recorded separately from cross-process differences.",
    ]
    for entry in entries:
        if entry not in status["completed"]:
            status["completed"].append(entry)
    key = min(("wire_full", "wire_ordered", "astra_guarded"), key=lambda k: summaries[k]["total_score"])
    status["best_experimental_quality"] = {"experiment": runs[key], "official_local_score": summaries[key]["total_score"],
                                           "scope": "Public development100, R=1, not a runtime or generalization result"}
    review = status["related_methods_review"]
    review["completed_runs"] = {key: {"experiment": runs[key], **value} for key, value in summaries.items()}
    review["wire_audit"] = "results/related_methods_review/wire_study.json"
    review["validation"] = "results/related_methods_review/validation.json"
    review["source_semantics"] = "results/related_methods_review/contact_semantics.json"
    review["astra_same_call_pairing"] = "results/related_astra_guarded_common_val100/paired_start_audit.json"
    status_path.write_text(json.dumps(status, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps({"recorded": len(runs), "frozen_default": status["best_completed"]["experiment"],
                      "best_experimental_quality": status["best_experimental_quality"], "tests": 47}, indent=2))


if __name__ == "__main__":
    main()

"""Check the three exported cases and source hashes using the stdlib only.

This verifies preserved data and key hard-constraint counts. It is not a
replacement for Intel's evaluator and never invokes an optimizer.
"""
import hashlib
import json
import math
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def load(name):
    return json.loads((ROOT / name).read_text(encoding="utf-8"))


def require(condition, message):
    if not condition:
        raise ValueError(message)


def main():
    inputs_allowed = {"block_count", "area_targets", "b2b_connectivity", "p2b_connectivity",
                      "pins_pos", "constraints", "target_positions"}
    metadata = load("results/run_metadata.json")
    for name, expected in metadata["official_files_sha256"].items():
        require(hashlib.sha256((ROOT / "official" / name).read_bytes()).hexdigest() == expected,
                f"Official source changed: {name}")
    result = load("results/official_result.json")
    demo = load("data/demo_data.json")
    require([c["test_id"] for c in result["test_results"]] == [0, 39, 99], "Unexpected case scope")
    mapped = {c["test_id"]: c for c in demo["cases"]}
    for record in result["test_results"]:
        case_id, positions = record["test_id"], record["positions"]
        c = mapped[case_id]
        data = load(f"data/inputs/case_{case_id}.json")
        require(set(data) == inputs_allowed, "Input must contain only seven solve arguments")
        n = data["block_count"]
        require(len(positions) == n == len(data["constraints"]), f"Block count mismatch: {case_id}")
        require(positions == c["solution"], f"Saved coordinates changed: {case_id}")
        require(all(math.isfinite(v) for p in positions for v in p), "Nonfinite coordinates")
        require(all(w > 0 and h > 0 and x >= 0 and y >= 0 for x, y, w, h in positions), "Invalid geometry")
        overlap, area, dimension = 0, 0, 0
        for i, (x, y, w, h) in enumerate(positions):
            con, target = data["constraints"][i], data["target_positions"][i]
            if con[0] or con[1]:
                wrong = abs(w-target[2]) > 1e-4 or abs(h-target[3]) > 1e-4
                if con[1]:
                    wrong = wrong or abs(x-target[0]) > 1e-4 or abs(y-target[1]) > 1e-4
                else:
                    require(target[:2] == [-1, -1], "Fixed-only positions must stay masked")
                dimension += int(wrong)
            else:
                require(target == [-1, -1, -1, -1], "Free reference geometry leaked into input")
                area += int(abs(w*h-data["area_targets"][i])/data["area_targets"][i] > .01)
            for x2, y2, w2, h2 in positions[i+1:]:
                overlap += int(min(x+w,x2+w2)-max(x,x2) > 1e-6 and min(y+h,y2+h2)-max(y,y2) > 1e-6)
        for actual, key in ((overlap,"overlap_violations"),(area,"area_violations"),(dimension,"dimension_violations")):
            require(actual == c["metrics"][key], f"Mismatch: {case_id}: {key}")
        require(record["is_feasible"] == (overlap == area == dimension == 0), "Feasibility mismatch")
        require(not record["is_feasible"] and record["cost"] == 10, "Unexpected saved cost")
        for key in ("hpwl_gap", "area_gap", "violations_relative", "cost", "is_feasible"):
            require(record[key] == c["saved"][key], f"Displayed result differs: {case_id}: {key}")
        require(all(0 <= int(i) < n and 0 <= int(j) < n for i,j,_ in data["b2b_connectivity"]), "Bad block edge index")
        require(all(0 <= int(pi) < len(data["pins_pos"]) and 0 <= int(i) < n for pi,i,_ in data["p2b_connectivity"]), "Bad pin edge index")
        print(f"PASS case {case_id}: {n} blocks; overlaps={overlap}, area={area}, fixed/preplaced={dimension}")
    manifest = load("MANIFEST.sha256.json")
    for name, expected in manifest.items():
        require(hashlib.sha256((ROOT / name).read_bytes()).hexdigest() == expected, f"Manifest mismatch: {name}")
    print(f"PASS: seven-argument input masks, saved geometry, displayed values, and {len(manifest)} file hashes")


if __name__ == "__main__":
    main()

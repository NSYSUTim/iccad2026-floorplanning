"""Assemble an allowlisted, baseline-only GitHub teaching repository."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import shutil

ROOT = Path(__file__).resolve().parents[1]
DEST = ROOT / "exports/iccad2026-floorplanning-baseline-guide"


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")


def main():
    source = ROOT / "results/official_template_visualization"
    original = ROOT / "results/official_template_smoke"
    data = json.loads((source / "demo_data.json").read_text(encoding="utf-8"))
    metadata = json.loads((original / "metadata.json").read_text(encoding="utf-8"))
    for folder in ("data/inputs", "data/references", "results", "figures", "official", "scripts", "docs"):
        (DEST / folder).mkdir(parents=True, exist_ok=True)
    data["source"] = "results/official_result.json"
    for c in data["cases"]:
        n = c["block_count"]
        targets = [[-1.0] * 4 for _ in range(n)]
        for i, con in enumerate(c["constraints"]):
            if con[1]:
                targets[i] = c["reference"][i].copy()
            elif con[0]:
                targets[i][2:] = c["reference"][i][2:]
        input_data = {
            "block_count": n,
            "area_targets": c["area_targets"],
            "b2b_connectivity": c["b2b"],
            "p2b_connectivity": c["p2b"],
            "pins_pos": c["pins"],
            "constraints": c["constraints"],
            "target_positions": targets,
        }
        write_json(DEST / f"data/inputs/case_{c['test_id']}.json", input_data)
        write_json(DEST / f"data/references/case_{c['test_id']}.json", {
            "case_id": c["test_id"], "reference_positions": c["reference"],
            "official_reference_metrics": c["baseline"],
            "drawn_reference_hpwl": c["reference_drawn_hpwl"],
            "drawn_reference_bbox_area": c["reference_drawn_area"],
            "usage": "Offline evaluation and illustration only; not a solver input.",
        })
        shutil.copy2(source / f"case_{c['test_id']}_comparison.png", DEST / f"figures/case_{c['test_id']}_comparison.png")
    write_json(DEST / "data/demo_data.json", data)
    for name in ("official_result.json", "per_case.csv", "summary.json"):
        shutil.copy2(original / name, DEST / "results" / name)
    upstream = ROOT / "vendor/FloorSet"
    for name in ("optimizer_template.py", "iccad2026_evaluate.py"):
        shutil.copy2(upstream / "iccad2026contest" / name, DEST / "official" / name)
    shutil.copy2(upstream / "LICENSE", DEST / "official/LICENSE")
    write_json(DEST / "results/run_metadata.json", {
        "started_utc": metadata["started_utc"], "seed": metadata["arguments"]["seed"],
        "case_ids": [0, 39, 99], "torch_threads": metadata["arguments"]["threads"],
        "python": metadata["python"], "platform": metadata["platform"],
        "torch": metadata["torch"], "cuda_available": metadata["cuda_available"],
        "scoring": metadata["scoring"], "timing_context": metadata["timing_context"],
        "upstream_repository": "https://github.com/IntelLabs/FloorSet",
        "upstream_commit": metadata["vendor_revisions"]["FloorSet"],
        "official_files_sha256": {Path(k.replace('\\', '/')).name: v for k, v in metadata["official_files_sha256"].items()},
        "input_export": "JSON uses the seven allowed solve arguments. Padding rows were removed; all edge weights and coordinates retain their stored precision.",
        "visualization": "Saved final coordinates; no SA trajectory was recorded. Original raw result JSON is preserved byte-for-byte.",
        "verification": "The original official evaluator reproduced feasibility, HPWL gap, area gap, soft violation rate and cost for all three saved cases. Per-block diagnostic counts also matched.",
    })
    template = (ROOT / "scripts/baseline_layouts.fragment.html").read_text(encoding="utf-8")
    compact = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    (DEST / "demo.fragment.html").write_text(template.replace("__BASELINE_DATA__", compact.replace("</", "<\\/")), encoding="utf-8")
    manifest = {}
    for path in DEST.rglob('*'):
        if (path.is_file() and '.git' not in path.parts and '__pycache__' not in path.parts
                and path.suffix != '.pyc' and path.name != "MANIFEST.sha256.json"):
            manifest[path.relative_to(DEST).as_posix()] = hashlib.sha256(path.read_bytes()).hexdigest()
    write_json(DEST / "MANIFEST.sha256.json", manifest)
    print(json.dumps({"directory": str(DEST), "exported_cases": [0, 39, 99], "files": len(manifest)}, ensure_ascii=True))


if __name__ == "__main__":
    main()

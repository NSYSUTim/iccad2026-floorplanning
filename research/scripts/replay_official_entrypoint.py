"""Run Intel's original validation/CLI directly, preserving its unmodified report."""
import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OFFICIAL = ROOT / "vendor/FloorSet/iccad2026contest/iccad2026_evaluate.py"


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    parser = argparse.ArgumentParser(__doc__)
    parser.add_argument("--name", required=True)
    parser.add_argument("--optimizer", default="optimizer.py")
    parser.add_argument("--reference", default="results/joint_exact_native_val100/official_result.json")
    args = parser.parse_args()
    folder = ROOT / "results" / args.name
    folder.mkdir(parents=True, exist_ok=False)
    optimizer = ROOT / args.optimizer
    watched = [OFFICIAL, ROOT / "vendor/FloorSet/iccad2026contest/optimizer_template.py"]
    hashes = {str(p.relative_to(ROOT)): digest(p) for p in watched}
    sources = list((ROOT / "solvers").glob("*.py")) + [optimizer, Path(__file__), ROOT / "requirements.lock.txt",
                ROOT / "vendor/Trinity/src/trinity/floorplan/legalize/pack_lp.py",
                ROOT / "vendor/Trinity/src/trinity/floorplan/legalize/scale_pack.py"]
    for source in sources:
        target = folder / "source_snapshot" / source.relative_to(ROOT)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target)
    metadata = {"started_utc": datetime.now(timezone.utc).isoformat(), "arguments": vars(args),
                "official_files_sha256": hashes,
                "mode": "Original Intel --validate (including dummy solve), then original Intel --evaluate CLI",
                "model_sha256": digest(ROOT / "models/Trinity/d192/model.safetensors"),
                "model_revision": (ROOT / "models/Trinity/d192/hub_revision.txt").read_text().strip()}
    (folder / "metadata.json").write_text(json.dumps(metadata, indent=2), encoding="utf-8")
    environment = dict(os.environ, PYTHONUTF8="1")
    jobs = [("validation.log", ["--validate", str(optimizer)]),
            ("console.log", ["--evaluate", str(optimizer), "--data-path", str(ROOT / "data"),
                             "--output", str(folder / "official_result.json")])]
    for log_name, arguments in jobs:
        print(f"Running original official CLI: {arguments[0]}", flush=True)
        with (folder / log_name).open("w", encoding="utf-8") as stream:
            subprocess.run([sys.executable, str(OFFICIAL), *arguments], cwd=ROOT, env=environment,
                           stdout=stream, stderr=subprocess.STDOUT, check=True)
    for path, expected in hashes.items():
        if digest(ROOT / path) != expected:
            raise RuntimeError(f"Official source changed: {path}")
    result = json.loads((folder / "official_result.json").read_text(encoding="utf-8"))
    cases = result["test_results"]
    report = {"official_local_score": result["total_score"], "num_tests": len(cases),
              "feasible": sum(c["is_feasible"] for c in cases), "errors": sum(bool(c["error"]) for c in cases),
              "total_solve_seconds": sum(c["runtime_seconds"] for c in cases),
              "official_source_unchanged": True}
    # Reference output is first opened AFTER the independent original-CLI run.
    reference = ROOT / args.reference
    if reference.exists():
        previous = json.loads(reference.read_text(encoding="utf-8"))
        prior = {c["test_id"]: c for c in previous["test_results"]}
        deltas = [abs(c["cost"] - prior[c["test_id"]]["cost"]) for c in cases if c["test_id"] in prior]
        report.update(reference_score=previous["total_score"],
                      score_absolute_delta=abs(result["total_score"] - previous["total_score"]),
                      shared_cases=len(deltas), max_case_cost_delta=max(deltas, default=None))
    (folder / "verification.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2), flush=True)
    if report["feasible"] != len(cases) or report["errors"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()

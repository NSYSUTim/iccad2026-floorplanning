"""Verify extracted source hashes and replay a case in an independent environment."""
import argparse
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(__doc__)
    parser.add_argument("--bundle", default="artifacts/standalone_v1")
    parser.add_argument("--python", default=".venv-bundle/Scripts/python.exe")
    parser.add_argument("--test-id", type=int, default=90)
    parser.add_argument("--name", default="standalone_bundle_case111")
    args = parser.parse_args()
    bundle, interpreter = (ROOT / args.bundle).resolve(), (ROOT / args.python).resolve()
    folder = ROOT / "results" / args.name
    folder.mkdir(parents=True, exist_ok=False)
    manifest = json.loads((bundle / "MANIFEST.json").read_text())
    for name, expected in manifest["files"].items():
        if hashlib.sha256((bundle / name).read_bytes()).hexdigest() != expected["sha256"]:
            raise RuntimeError(f"Packaged source changed: {name}")
    env = dict(os.environ, PYTHONUTF8="1", PYTHONNOUSERSITE="1", PYTHONPATH="",
               HF_HUB_OFFLINE="1", WANDB_MODE="disabled", MPLCONFIGDIR=str(bundle / ".cache/matplotlib"),
               HF_HOME=str(bundle / ".cache/huggingface"), TORCH_HOME=str(bundle / ".cache/torch"))
    probe = ("import json,sys,optimizer,solvers,trinity,torch; "
             "print(json.dumps({'python':sys.executable,'torch':torch.__version__,"
             "'optimizer':optimizer.__file__,'solvers':solvers.__file__,'trinity':trinity.__file__}))")
    origins = json.loads(subprocess.check_output([str(interpreter), "-c", probe], cwd=bundle, env=env, text=True))
    for name in ("optimizer", "solvers", "trinity"):
        if not Path(origins[name]).resolve().is_relative_to(bundle):
            raise RuntimeError(f"Imported original workspace instead of extracted bundle: {origins}")
    with (folder / "console.log").open("w", encoding="utf-8") as log:
        subprocess.run([str(interpreter), str(bundle / "vendor/FloorSet/iccad2026contest/iccad2026_evaluate.py"),
                        "--evaluate", str(bundle / "optimizer.py"), "--data-path", str(ROOT / "data"),
                        "--test-id", str(args.test_id), "--output", str(folder / "official_result.json")],
                       cwd=bundle, env=env, stdout=log, stderr=subprocess.STDOUT, check=True)
    # Only now read the original workspace output for a post-hoc comparison.
    result = json.loads((folder / "official_result.json").read_text(encoding="utf-8"))
    previous = json.loads((ROOT / "results/official_entrypoint_val100/official_result.json").read_text(encoding="utf-8"))
    old = next(c for c in previous["test_results"] if c["test_id"] == args.test_id)
    case = result["test_results"][0]
    report = {"scope": "Independent venv + extracted bundle, selected difficult case; not a new leaderboard score",
              "file_hashes_verified": len(manifest["files"]), "benchmark_data_in_bundle": False,
              "module_origins": origins, "test_id": args.test_id, "block_count": case["block_count"],
              "hard_feasible": case["is_feasible"], "official_local_cost": case["cost"],
              "workspace_case_cost": old["cost"], "cost_absolute_delta": abs(case["cost"] - old["cost"]),
              "error": case["error"]}
    (folder / "verification.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2), flush=True)
    if not case["is_feasible"] or case["error"] or report["cost_absolute_delta"] > 1e-8:
        raise SystemExit(1)


if __name__ == "__main__":
    main()

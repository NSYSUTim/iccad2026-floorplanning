"""Run Intel's unmodified ContestEvaluator with reproducible experiment settings."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import platform
import random
import shutil
import sys
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OFFICIAL = ROOT / "vendor" / "FloorSet" / "iccad2026contest"
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(OFFICIAL))


def main() -> int:
    parser = argparse.ArgumentParser(__doc__)
    parser.add_argument("--optimizer", required=True)
    parser.add_argument("--name", required=True)
    parser.add_argument("--cases", default="all", help="all, or comma-separated zero-based case IDs")
    parser.add_argument("--seed", type=int, default=20261206)
    parser.add_argument("--threads", type=int, default=2)
    parser.add_argument("--samples", type=int, default=1)
    parser.add_argument("--refine-steps", type=int, default=100)
    parser.add_argument("--model-dir", default="models/Trinity/d192")
    parser.add_argument("--sampling-steps", type=int, default=8)
    parser.add_argument("--socp-backend", choices=["cvxpy", "native"], default="cvxpy")
    parser.add_argument("--repair-topology", action="store_true")
    parser.add_argument("--topology-policy", choices=["raw", "boundary", "groups", "constraints"], default="raw")
    parser.add_argument("--polish-steps", type=int, default=2)
    parser.add_argument("--polish-min-violation", type=float, default=.1)
    parser.add_argument("--polish-min-area-ratio", type=float, default=1.01)
    parser.add_argument("--save-stages", action="store_true")
    parser.add_argument("--no-reshape", action="store_true")
    parser.add_argument("--no-anchor-repair", action="store_true")
    parser.add_argument("--no-contact-snap", action="store_true")
    parser.add_argument("--no-relation-reduction", action="store_true")
    parser.add_argument("--relation-reduction", action="store_true", help="Experimental; off by default")
    parser.add_argument("--parsac-steps", type=int, default=1000)
    parser.add_argument("--wire-weight", type=float, default=0., help="Experimental conic HPWL term; off by default")
    args = parser.parse_args()

    for name, path in {
        "HF_HOME": ROOT / ".cache/huggingface",
        "TORCH_HOME": ROOT / ".cache/torch",
        "MPLCONFIGDIR": ROOT / ".cache/matplotlib",
    }.items():
        os.environ[name] = str(path)
    os.environ["WANDB_MODE"] = "disabled"
    os.environ["FLOORPLAN_SAMPLES"] = str(args.samples)
    os.environ["FLOORPLAN_SEED"] = str(args.seed)
    os.environ["FLOORPLAN_RESHAPE"] = "0" if args.no_reshape else "1"
    os.environ["FLOORPLAN_ANCHOR_REPAIR"] = "0" if args.no_anchor_repair else "1"
    os.environ["FLOORPLAN_EXACT_CONTACTS"] = "0" if args.no_contact_snap else "1"
    if args.relation_reduction and args.no_relation_reduction:
        parser.error("Choose only one relation-reduction option")
    os.environ["FLOORPLAN_REDUCE_RELATIONS"] = "1" if args.relation_reduction else "0"
    os.environ["FLOORPLAN_PARSAC_STEPS"] = str(args.parsac_steps)
    os.environ["FLOORPLAN_WIRE_WEIGHT"] = str(args.wire_weight)
    os.environ["FLOORPLAN_REFINE_STEPS"] = str(args.refine_steps)
    os.environ["FLOORPLAN_SAMPLING_STEPS"] = str(args.sampling_steps)
    os.environ["FLOORPLAN_SOCP_BACKEND"] = args.socp_backend
    os.environ["FLOORPLAN_TOPOLOGY_REPAIR"] = "1" if args.repair_topology else "0"
    os.environ["FLOORPLAN_TOPOLOGY_POLICY"] = args.topology_policy
    os.environ["FLOORPLAN_POLISH_STEPS"] = str(args.polish_steps)
    os.environ["FLOORPLAN_POLISH_MIN_V"] = str(args.polish_min_violation)
    os.environ["FLOORPLAN_POLISH_MIN_AREA_RATIO"] = str(args.polish_min_area_ratio)
    os.environ["FLOORPLAN_MODEL_DIR"] = str((ROOT / args.model_dir).resolve())

    import numpy as np
    import torch
    from iccad2026_evaluate import ContestEvaluator

    random.seed(args.seed)
    np.random.seed(args.seed)
    torch.manual_seed(args.seed)
    torch.set_num_threads(args.threads)
    torch.set_num_interop_threads(1)
    ids = None if args.cases == "all" else [int(x) for x in args.cases.split(",")]
    optimizer = (ROOT / args.optimizer).resolve()
    result_dir = ROOT / "results" / args.name
    if (result_dir / "official_result.json").exists():
        raise FileExistsError(f"Use a new experiment name; preserving existing result: {result_dir}")
    result_dir.mkdir(parents=True, exist_ok=True)
    os.environ["FLOORPLAN_PROFILE_PATH"] = str(result_dir / "profiles.jsonl")
    if args.save_stages:
        os.environ["FLOORPLAN_STAGES_DIR"] = str(result_dir / "stages")
    for source in list((ROOT / "solvers").glob("*.py")) + [Path(__file__), ROOT / "requirements.lock.txt",
                                                          ROOT / "vendor/Trinity/src/trinity/floorplan/legalize/pack_lp.py"]:
        destination = result_dir / "source_snapshot" / source.relative_to(ROOT)
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, destination)
    upstream_stage = ROOT / "vendor/Trinity/src/trinity/floorplan/legalize/scale_pack.py"
    stage_destination = result_dir / "source_snapshot" / upstream_stage.relative_to(ROOT)
    stage_destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(upstream_stage, stage_destination)
    for source in (ROOT / "scripts/parsac_worker.py",
                   ROOT / "scripts/parsac_staged_worker.py",
                   ROOT / "vendor/parsac/src/c_src/__init__.py",
                   ROOT / "vendor/parsac/src/c_src/ca_sa.cpp"):
        dest = result_dir / "source_snapshot" / source.relative_to(ROOT)
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, dest)

    watched = [OFFICIAL / "iccad2026_evaluate.py", OFFICIAL / "optimizer_template.py"]
    hashes = {str(p.relative_to(ROOT)): hashlib.sha256(p.read_bytes()).hexdigest() for p in watched}
    metadata = {
        "started_utc": datetime.now(timezone.utc).isoformat(),
        "arguments": vars(args),
        "python": sys.version,
        "platform": platform.platform(),
        "torch": torch.__version__,
        "cuda_available": torch.cuda.is_available(),
        "official_files_sha256": hashes,
        "scoring": "Unmodified Intel ContestEvaluator; official local RuntimeFactor=1.0",
        "solver_inputs": "Only the seven official solve() arguments; no reference layout or metrics",
        "timing_context": "CPU desktop measurement; comparable only to isolated same-machine runs, not A100 contest times",
        "vendor_revisions": {"FloorSet": "62734a5c14fc50c963dfb994a02e6d4a67695aa1",
                             "Trinity": "51334c5701945fd31f7b7f6797c85f2cb7098a6a",
                             "PARSAC": "bff459ba7cc4b71d3d78f016e146f9a71f5b62ab"},
    }
    (result_dir / "metadata.json").write_text(json.dumps(metadata, indent=2), encoding="utf-8")
    print(json.dumps({"experiment": args.name, "cases": args.cases, "seed": args.seed,
                      "torch": torch.__version__, "cuda": torch.cuda.is_available()}), flush=True)
    result = ContestEvaluator(str(ROOT / "data"), verbose=True).evaluate(str(optimizer), ids)
    payload = asdict(result)
    (result_dir / "official_result.json").write_text(json.dumps(payload, indent=2), encoding="utf-8")
    fields = ["test_id", "block_count", "is_feasible", "hpwl_gap", "area_gap",
              "violations_relative", "runtime_seconds", "cost", "error"]
    with (result_dir / "per_case.csv").open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        for case in payload["test_results"]:
            writer.writerow({key: case.get(key) for key in fields})
    for path, expected in hashes.items():
        if hashlib.sha256((ROOT / path).read_bytes()).hexdigest() != expected:
            raise RuntimeError(f"Official source changed during evaluation: {path}")
    summary = {"total_score": result.total_score, **result.summary,
               "total_solve_seconds": sum(r.runtime_seconds for r in result.test_results),
               "errors": sum(r.error is not None for r in result.test_results)}
    (result_dir / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(json.dumps(summary, indent=2), flush=True)
    return 1 if summary["errors"] else 0


if __name__ == "__main__":
    raise SystemExit(main())


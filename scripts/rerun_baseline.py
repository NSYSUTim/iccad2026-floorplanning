"""Optionally run Intel's unchanged baseline on exported legal inputs.

This does not read reference geometry, saved answers, or dataset IDs in solve().
An upstream FloorSet checkout provides shared import dependencies, not answers.
"""
import argparse
import hashlib
import importlib.util
import json
from pathlib import Path
import random
import sys
import time

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(__doc__)
    parser.add_argument("--floorset", required=True, type=Path)
    parser.add_argument("--cases", default="0,39,99")
    parser.add_argument("--seed", type=int, default=20261206)
    parser.add_argument("--output", type=Path, default=Path("rerun_results.json"))
    parser.add_argument("--check-imports", action="store_true", help="Validate imports and inputs without solving")
    args = parser.parse_args()
    if args.output.exists() and not args.check_imports:
        parser.error("Output exists; use a new name to preserve evidence")
    source = args.floorset.resolve()
    if not (source / "lite_dataset_test.py").is_file():
        parser.error("--floorset must point to an upstream FloorSet checkout")
    metadata = json.loads((ROOT / "results/run_metadata.json").read_text(encoding="utf-8"))
    for name, expected in metadata["official_files_sha256"].items():
        actual = hashlib.sha256((ROOT / "official" / name).read_bytes()).hexdigest()
        if actual != expected:
            raise ValueError(f"Official snapshot changed: {name}")
    sys.path.insert(0, str(source))
    sys.path.insert(0, str(source / "iccad2026contest"))
    import numpy as np
    import torch
    random.seed(args.seed)
    np.random.seed(args.seed)
    torch.manual_seed(args.seed)
    torch.set_num_threads(2)
    torch.set_num_interop_threads(1)
    spec = importlib.util.spec_from_file_location("unchanged_official_baseline", ROOT / "official/optimizer_template.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    optimizer = module.MyOptimizer(verbose=False)
    records = []
    for case_id in map(int, args.cases.split(',')):
        if case_id not in (0, 39, 99):
            parser.error("This repo exports only cases 0, 39, 99")
        data = json.loads((ROOT / f"data/inputs/case_{case_id}.json").read_text(encoding="utf-8"))
        kwargs = {name: torch.tensor(value, dtype=torch.float32) if name != "block_count" else value
                  for name, value in data.items()}
        if args.check_imports:
            print(f"PASS imports and seven input arguments: case {case_id}")
            continue
        print(f"Solving case {case_id}: {data['block_count']} blocks...", flush=True)
        start = time.perf_counter()
        positions = optimizer.solve(**kwargs)
        elapsed = time.perf_counter() - start
        records.append({"case_id": case_id, "block_count": data["block_count"],
                        "positions": positions, "runtime_seconds": elapsed})
        print(f"Finished case {case_id}: {elapsed:.2f} s", flush=True)
    if not args.check_imports:
        args.output.write_text(json.dumps({"seed":args.seed,"results":records}, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()

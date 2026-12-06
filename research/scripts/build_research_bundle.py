"""Package the fixed solver, public weights, sources and licenses; no answers/data."""
import argparse
import hashlib
import json
import zipfile
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def sha(data):
    return hashlib.sha256(data).hexdigest()


def main():
    parser = argparse.ArgumentParser(__doc__)
    parser.add_argument("--output", default="artifacts/floorset_solver_v1.zip")
    parser.add_argument("--extract", help="Optional new workspace subdirectory for a clean replay")
    args = parser.parse_args()
    output = (ROOT / args.output).resolve()
    if not output.is_relative_to(ROOT) or output.exists():
        raise ValueError("Choose a new archive inside this workspace")
    files = [ROOT / "optimizer.py", ROOT / "patches/trinity_competition_adapter.patch"]
    solver_names = ("__init__", "trinity_adapter", "contact_snap", "relation_reduction", "topology_repair",
                    "native_socp", "joint_socp", "quality_bound", "trinity_joint", "joint_direct", "exact_area", "joint_exact")
    files.extend(ROOT / "solvers" / f"{name}.py" for name in solver_names)
    for path in (ROOT / "vendor/Trinity/src").rglob("*"):
        if path.is_file() and "__pycache__" not in path.parts and not any(p.endswith(".egg-info") for p in path.parts):
            if path.suffix not in (".pyc", ".pyo", ".pth", ".npz"):
                files.append(path)
    files.extend(ROOT / "vendor/Trinity" / name for name in ("pyproject.toml", "README.md", "LICENSE", "NOTICE"))
    files.extend((ROOT / "vendor/FloorSet").glob("*.py"))
    files.extend((ROOT / "vendor/FloorSet/iccad2026contest").glob("*.py"))
    files.extend(ROOT / "vendor/FloorSet" / name for name in ("README.md", "LICENSE"))
    files.extend(ROOT / "models/Trinity/d192" / name for name in ("config.json", "model.safetensors", "hub_revision.txt"))
    payload = {}
    for path in sorted(set(files)):
        if not path.resolve().is_relative_to(ROOT):
            raise ValueError(f"Source escapes workspace: {path}")
        name = path.relative_to(ROOT).as_posix()
        if name.startswith(("data/", "results/")) or path.suffix in (".pth", ".npz", ".gz"):
            raise ValueError(f"Do not package benchmark data or saved answers: {name}")
        payload[name] = path.read_bytes()
    lines = (ROOT / "requirements.lock.txt").read_text(encoding="utf-8").splitlines()
    payload["requirements.lock.txt"] = ("\n".join("-e ./vendor/Trinity" if line.startswith("-e ") else line
                                                    for line in lines) + "\n").encode()
    payload["RUNNING.txt"] = b"""FloorSet research solver snapshot

No benchmark inputs, reference layouts, saved answers, or result caches are included.
The public Trinity d192 checkpoint and original upstream license/notice files are included.
Python >=3.13 is required by the upstream model. The lock records the tested CPU environment.
Install the dependencies in a virtual environment from this directory:
    python -m pip install -r requirements.lock.txt

Run the ORIGINAL Intel validator and evaluator:
    python vendor/FloorSet/iccad2026contest/iccad2026_evaluate.py --validate optimizer.py
    python vendor/FloorSet/iccad2026contest/iccad2026_evaluate.py --evaluate optimizer.py --data-path PATH_TO_DATA --output result.json
PATH_TO_DATA must contain LiteTensorDataTest/ from the public validation archive.

Verified original-CLI public validation: 100/100 hard-feasible, local score 1.0409669612436605.
Intel's local evaluator uses RuntimeFactor=1. These are not hidden-set leaderboard results.
All problem-specific optimization is performed inside solve(). No per-case answers are loaded.
The fixed entrypoint uses the released model, native SOCP, hard-path repair, transitive
constraint reduction, and conditional exact-area majorization with a quality acceptance bound.

Sources:
https://github.com/IntelLabs/FloorSet
https://github.com/Kohaku-Lab/Trinity
https://huggingface.co/KBlueLeaf/Trinity
https://clarabel.org/stable/python/getting_started_py/
"""
    manifest = {"created_utc": datetime.now(timezone.utc).isoformat(), "format_version": 1,
                "entrypoint": "optimizer.py", "benchmark_data_included": False,
                "official_public_local_score": 1.0409669612436605,
                "revisions": {"FloorSet": "62734a5c14fc50c963dfb994a02e6d4a67695aa1",
                              "Trinity": "51334c5701945fd31f7b7f6797c85f2cb7098a6a",
                              "Trinity_weights": (ROOT / "models/Trinity/d192/hub_revision.txt").read_text().strip()},
                "files": {name: {"bytes": len(data), "sha256": sha(data)} for name, data in sorted(payload.items())}}
    payload["MANIFEST.json"] = json.dumps(manifest, indent=2).encode()
    output.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(output, "x", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
        for name, data in sorted(payload.items()):
            archive.writestr(name, data)
    archive_hash = sha(output.read_bytes())
    output.with_suffix(".sha256").write_text(f"{archive_hash}  {output.name}\n", encoding="ascii")
    if args.extract:
        target = (ROOT / args.extract).resolve()
        if not target.is_relative_to(ROOT) or target.exists():
            raise ValueError("Extraction target must be a new directory inside this workspace")
        with zipfile.ZipFile(output) as archive:
            for entry in archive.infolist():
                if not (target / entry.filename).resolve().is_relative_to(target):
                    raise ValueError("Unsafe archive path")
            archive.extractall(target)
        for name, entry in manifest["files"].items():
            if sha((target / name).read_bytes()) != entry["sha256"]:
                raise RuntimeError(f"Extracted file hash mismatch: {name}")
    print(json.dumps({"archive": str(output), "bytes": output.stat().st_size,
                      "sha256": archive_hash, "files": len(payload), "data_or_answers_included": False}, indent=2))


if __name__ == "__main__":
    main()

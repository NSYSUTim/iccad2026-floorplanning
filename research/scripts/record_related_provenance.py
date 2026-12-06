"""Record pinned external-baseline sources after the official runs finish."""
import hashlib
import json
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main():
    source = ROOT / "tmp/research/public_baselines/alpha"
    model_record = json.loads((source / "provenance.json").read_text())
    for name in ("related_alpha_contest_smoke", "related_alpha_contest_val100"):
        folder = ROOT / "results" / name
        if not (folder / "official_result.json").exists():
            raise FileNotFoundError(f"Evaluation not complete: {name}")
        snapshot = folder / "source_snapshot/third_party/alpha"
        snapshot.mkdir(parents=True, exist_ok=True)
        hashes = {}
        for filename in ("op_src.py", "input_only_optimizer.py", "README.md", "LICENSE", "provenance.json"):
            path = source / filename
            shutil.copy2(path, snapshot / filename)
            hashes[filename] = hashlib.sha256(path.read_bytes()).hexdigest()
        record = {**model_record, "method": "Alpha-FloorPlan upstream contest entry",
                  "checkpoints": 1, "adam_steps": 400, "threads": 1,
                  "algorithm_changes": [], "interface_changes": ["Clone tensors to protect caller inputs"],
                  "reference_inputs": "No ground truth or reference metrics; unchanged upstream dummy normalization",
                  "source_sha256": hashes, "timing": "Concurrent study run; not a speed comparison"}
        (folder / "public_baseline_provenance.json").write_text(json.dumps(record, indent=2), encoding="utf-8")
    for name, steps in (("related_parsac_staged100k_smoke", 100000),
                        ("related_parsac_staged2k_val100", 2000)):
        folder = ROOT / "results" / name
        if not (folder / "official_result.json").exists():
            raise FileNotFoundError(f"Evaluation not complete: {name}")
        record = {"upstream": "https://github.com/IntelLabs/parsac/tree/bff459ba7cc4b71d3d78f016e146f9a71f5b62ab",
                  "steps": steps, "workers": 1, "stages": 100, "seed_source": "Input hash",
                  "geometry": "Integer native geometry, exact floating-area conversion and common joint repair",
                  "changes": ["Weighted nets and per-instance normalization reset", "No fixed outline",
                              "Compatible MIB dimensions shared and locked", "100-stage cooling schedule"],
                  "limitations": ["Not the paper's parallel configuration", "No synchronized MIB shape moves",
                                  "Native corner-contact definition differs from official edge connectivity",
                                  "Common backend differs from standalone original PARSAC"],
                  "timing": "Concurrent study run; not a speed comparison"}
        (folder / "public_baseline_provenance.json").write_text(json.dumps(record, indent=2), encoding="utf-8")
    astra_folder = ROOT / "results/related_astra_guarded_common_val100"
    if (astra_folder / "official_result.json").exists():
        source = ROOT / "tmp/research/public_baselines/astra"
        snapshot = astra_folder / "source_snapshot/third_party/astra"
        snapshot.mkdir(parents=True, exist_ok=True)
        for filename in ("op_wrapper.py", "input_only_optimizer.py"):
            shutil.copy2(source / filename, snapshot / filename)
        record = {"upstream_revision": "b29f75112e2833b482db86175cb18c8234a6cd5d",
                  "initializer": "Astra upstream input-only solver", "Trinity_model_loaded": False,
                  "backend": "Inherited joint_exact.MyOptimizer.solve; same joint/exact-area settings as C",
                  "input_contract": "Exact copies of seven official arguments; dtypes and padding retained",
                  "incumbent_acceptance": "Keep original Astra unless repaired geometry has a reference-free quality certificate",
                  "selection_limit": "Evaluates this common-backend port; does not establish the best possible Astra hybrid",
                  "timing": "Concurrent study run; not a speed comparison"}
        (astra_folder / "public_baseline_provenance.json").write_text(json.dumps(record, indent=2), encoding="utf-8")
    print("Recorded external-baseline provenance; weights identified by revision and SHA256.")


if __name__ == "__main__":
    main()

"""Prepare a reviewable source/evidence snapshot; never publishes or copies datasets."""
import base64
import hashlib
import json
import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEST = ROOT / "exports/iccad2026-floorplanning-baseline-guide"
PAYLOAD = ROOT / "tmp/research/github_snapshot_payload.json"


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    if not DEST.is_relative_to(ROOT) or not (DEST / ".git").is_dir():
        raise RuntimeError("Use the existing, verified export checkout")
    copied = set()

    def copy(source, target):
        source, target = ROOT / source, DEST / target
        if not source.resolve().is_relative_to(ROOT) or not target.resolve().is_relative_to(DEST):
            raise ValueError("Snapshot path escapes workspace")
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)
        copied.add(target.relative_to(DEST).as_posix())

    # Replace an unreadable legacy workspace README with the reviewed UTF-8 text.
    current_readme = (ROOT / "docs/README.current.md").read_text(encoding="utf-8")
    (ROOT / "README.md").write_text(current_readme.replace("../RESEARCH_BRIEF.md", "RESEARCH_BRIEF.md"), encoding="utf-8")
    copy("docs/README.current.md", "research/README.md")
    copy("RESEARCH_BRIEF.md", "RESEARCH_BRIEF.md")
    for name in ["optimizer.py", "RESEARCH_STATUS.json", ".gitignore"]:
        copy(name, "research/" + name)
    lock = (ROOT / "requirements.lock.txt").read_text(encoding="utf-8").splitlines()
    (DEST / "research/requirements.lock.txt").write_text("\n".join("-e ./vendor/Trinity" if line.startswith("-e ") else line for line in lock) + "\n", encoding="utf-8")
    copied.add("research/requirements.lock.txt")
    for directory, extensions in [("solvers", {".py"}), ("scripts", {".py", ".sh"}),
                                   ("tests", {".py"}), ("patches", {".patch"})]:
        for path in (ROOT / directory).glob("*"):
            if path.is_file() and path.suffix in extensions:
                relative = path.relative_to(ROOT).as_posix()
                copy(relative, "research/" + relative)

    experiments = ["trinity_flagship_v3_val100", "trinity_joint_d192_zero_refine_val100",
                   "trinity_joint_d192_contacts_val100", "joint_direct_d192_val100",
                   "joint_direct_native_d192_val100", "joint_native_reduced_path_val100",
                   "joint_exact_native_val100", "joint_direct_graph_val100"]
    for experiment in experiments:
        for name in ["summary.json", "metadata.json", "analysis.json", "per_case.csv"]:
            path = ROOT / "results" / experiment / name
            if path.exists():
                copy(path.relative_to(ROOT).as_posix(), f"research/results/{experiment}/{name}")
    for experiment in ["joint_native_reduced_path_val100", "joint_exact_native_val100"]:
        for name in ["official_result.json", "profiles.jsonl", "exact_profiles.jsonl"]:
            path = ROOT / "results" / experiment / name
            if path.exists():
                copy(path.relative_to(ROOT).as_posix(), f"research/results/{experiment}/{name}")
    for directory, names in {
        "official_entrypoint_val100": ["verification.json", "metadata.json", "analysis.json", "validation.log"],
        "joint_exact_native_synthetic23": ["summary.json"],
        "standalone_bundle_case111": ["verification.json"],
    }.items():
        for name in names:
            path = ROOT / "results" / directory / name
            if path.exists():
                copy(path.relative_to(ROOT).as_posix(), f"research/results/{directory}/{name}")
    for name in ["experiment_index.json", "experiment_comparison.csv", "tests_exact_pipeline.log",
                 "socp_backend_paired_benchmark.json", "socp_backend_reduction_paired_benchmark.json",
                 "area_projection111.json", "diagnostic84_geometry.json"]:
        copy("results/" + name, "research/results/" + name)
    for name in ["exact_area_ablation.png", "layout111_exact_area.png"]:
        copy("results/figures/" + name, "research/results/figures/" + name)
    copy("tmp/research/floorset_worked_expected.json", "research/examples/official_toy_results.json")
    copy("vendor/FloorSet/iccad2026contest/iccad2026_evaluate.py", "research/official/iccad2026_evaluate.py")
    for vendor, names in {"FloorSet": ["LICENSE"], "Trinity": ["LICENSE", "NOTICE"], "parsac": ["LICENSE"]}.items():
        for name in names:
            if (ROOT / "vendor" / vendor / name).exists():
                copy(f"vendor/{vendor}/{name}", f"research/licenses/{vendor}.{name}")

    old_readme = subprocess.run(["git", "-C", str(DEST), "show", "d5909d8a0504471dc51e1a82b7ecf85c43947b65:README.md"], check=True, capture_output=True).stdout.decode("utf-8")
    prefix = """# ICCAD 2026 Problem C：研究現況與題目導讀

**最新研究快照（2026-12-06）**：請先讀 [研究摘要／給其他 AI 的審查說明](RESEARCH_BRIEF.md)，再看 [最新程式與重跑說明](research/README.md)。

- 最新固定求解器：[optimizer.py](research/optimizer.py)；模型沿用 Trinity d192，新增幾何最佳化與修補，沒有重訓模型。
- 公開驗證 100/100 硬限制合法，官方本機成本 **1.0409669612436605**；51 題軟限制全滿足，49 題仍有違規。
- 相同模型的精確面積修補對照：**1.082592 → 1.040967**，5 題改善、95 題相同、0 題退步。
- [官方入口驗證](research/results/official_entrypoint_val100/verification.json)、[完整逐題結果](research/results/joint_exact_native_val100/official_result.json)、[對照圖](research/results/figures/layout111_exact_area.png)。
- **尚未證明追平或超越競賽前三名。** 目前是公開驗證集、CPU、本機 R=1；前三名是隱藏測試集、官方 A100、正式時間因子。總分與總時間不能還原逐題中位數。
- 官方提供 1M 訓練、100 公開驗證與 100 隱藏測試；目前主要評估範圍是公開 100 題，不是資料總共只有 100 題。

以下保留早期官方 SA 三題導讀，與上面的最新研究成果分開閱讀。

---

"""
    (DEST / "README.md").write_text(prefix + old_readme, encoding="utf-8")
    copied.add("README.md")
    provenance = {
        "date": "2026-12-06", "entrypoint": "research/optimizer.py",
        "official_evaluator_modified": False, "datasets_or_weights_included": False,
        "scope": "Research snapshot; original three-case public teaching data remain in the legacy guide",
        "revisions": {"FloorSet": "62734a5c14fc50c963dfb994a02e6d4a67695aa1", "Trinity": "51334c5701945fd31f7b7f6797c85f2cb7098a6a", "weights": "06efa43c080bca1bf9712083ba7c2aee3863a1dd"},
        "files": {name: digest(DEST / name) for name in sorted(copied) if name.startswith("research/")},
    }
    (DEST / "research/MANIFEST.json").write_text(json.dumps(provenance, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    copied.add("research/MANIFEST.json")
    whole_manifest = {}
    for path in sorted(DEST.rglob("*")):
        if path.is_file() and not any(part in {".git", "__pycache__", ".pytest_cache"} for part in path.relative_to(DEST).parts) and path.name != "MANIFEST.sha256.json":
            whole_manifest[path.relative_to(DEST).as_posix()] = digest(path)
    (DEST / "MANIFEST.sha256.json").write_text(json.dumps(whole_manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    copied.add("MANIFEST.sha256.json")

    text_entries, binary_entries = [], []
    for name in sorted(copied):
        content = (DEST / name).read_bytes()
        try:
            decoded = content.decode("utf-8")
            text_entries.append({"path": name, "mode": "100644", "type": "blob", "content": decoded})
        except UnicodeDecodeError:
            binary_entries.append({"path": name, "content": base64.b64encode(content).decode("ascii")})
    payload = {"text": text_entries, "binary": binary_entries}
    PAYLOAD.parent.mkdir(parents=True, exist_ok=True)
    encoded = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    PAYLOAD.write_text(encoded, encoding="utf-8")
    for i, start in enumerate(range(0, len(encoded), 25000)):
        PAYLOAD.with_name(f"github_snapshot_part_{i:03d}.txt").write_text(encoded[start:start+25000], encoding="utf-8")
    print(json.dumps({"files": len(copied), "text_entries": len(text_entries), "binary_entries": len(binary_entries), "transport_parts": (len(encoded)+24999)//25000, "payload_characters": len(encoded), "snapshot_bytes": sum((DEST / n).stat().st_size for n in copied)}, indent=2))


if __name__ == "__main__":
    main()

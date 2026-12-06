"""Prepare source and complete review evidence in the existing export checkout.

Does not publish. Large upstream datasets, checkpoints, environments and private
conversation/search caches are excluded. Historical stages/sources are archived.
"""
import hashlib
import json
import shutil
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEST = ROOT / "exports/iccad2026-floorplanning-baseline-guide"


def main():
    assert DEST.resolve().is_relative_to(ROOT.resolve()) and (DEST / ".git").is_dir()
    touched = set()

    def copy(source, target):
        target = DEST / target
        assert target.resolve().is_relative_to(DEST.resolve())
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)
        touched.add(target.relative_to(DEST).as_posix())

    for name in ["README.md", "RESEARCH_BRIEF.md", "RESEARCH_STATUS.json", "optimizer.py", ".gitignore"]:
        copy(ROOT / name, "research/" + name)
    lock = (ROOT / "requirements.lock.txt").read_text(encoding="utf-8")
    lock = "\n".join("-e ./vendor/Trinity" if line.startswith("-e ") else line for line in lock.splitlines()) + "\n"
    (DEST / "research/requirements.lock.txt").write_text(lock, encoding="utf-8")
    touched.add("research/requirements.lock.txt")
    for folder, extensions in [("docs", {".md", ".json", ".png"}), ("scripts", {".py", ".sh"}),
                               ("solvers", {".py"}), ("tests", {".py"}), ("patches", {".patch"})]:
        for source in (ROOT / folder).rglob("*"):
            if source.is_file() and source.suffix in extensions and "__pycache__" not in source.parts and source.name != "AI_REVIEW_START_HERE.md":
                copy(source, "research/" + source.relative_to(ROOT).as_posix())
    archives = []
    for source in (ROOT / "results").rglob("*"):
        if not source.is_file() or "__pycache__" in source.parts:
            continue
        relative = source.relative_to(ROOT / "results")
        if any(p in {"stages", "source_snapshot"} for p in relative.parts):
            continue
        if source.suffix.lower() in {".json", ".jsonl", ".csv", ".md", ".log", ".png", ".html", ".txt"}:
            copy(source, "research/results/" + relative.as_posix())
    for experiment in (ROOT / "results").iterdir():
        if not experiment.is_dir():
            continue
        files = [p for directory in (experiment / "stages", experiment / "source_snapshot")
                 if directory.is_dir() for p in directory.rglob("*")
                 if p.is_file() and "__pycache__" not in p.parts and p.suffix != ".pyc"]
        if not files:
            continue
        target = DEST / "research/results" / experiment.name / "evidence.zip"
        target.parent.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
            for source in sorted(files):
                archive.write(source, source.relative_to(experiment).as_posix())
        touched.add(target.relative_to(DEST).as_posix())
        archives.append({"experiment": experiment.name, "path": target.relative_to(DEST).as_posix(),
                         "files": len(files), "bytes": target.stat().st_size})
    for name in ("alpha", "astra", "opc"):
        for source in (ROOT / "tmp/research/public_baselines" / name).glob("*"):
            if source.is_file() and (source.suffix in {".py", ".md", ".json", ".txt"} or source.name == "LICENSE"):
                copy(source, "research/" + source.relative_to(ROOT).as_posix())
    pins = ROOT / "tmp/research/related_work_sources/repo_pins.json"
    copy(pins, "research/tmp/research/related_work_sources/repo_pins.json")
    for name in ("config.json", "hub_revision.txt"):
        copy(ROOT / "models/Trinity/d192" / name, "research/models/Trinity/d192/" + name)
    # Actual patched upstream files supplement the patches and per-run archives.
    for name in ("pack_lp.py", "scale_pack.py"):
        copy(ROOT / "vendor/Trinity/src/trinity/floorplan/legalize" / name,
             "research/upstream_overrides/Trinity/src/trinity/floorplan/legalize/" + name)
    for name in ("ca_sa.cpp", "__init__.py"):
        copy(ROOT / "vendor/parsac/src/c_src" / name, "research/upstream_overrides/parsac/src/c_src/" + name)
    index = DEST / "research/EVIDENCE_ARCHIVES.json"
    index.write_text(json.dumps(archives, indent=2), encoding="utf-8")
    touched.add(index.relative_to(DEST).as_posix())
    # Keep the legacy root guide, but make the new review entry visible first.
    readme = DEST / "README.md"
    original = readme.read_text(encoding="utf-8")
    banner = "# 最新研究與 AI 審查入口（2026-12-06）\n\n請先閱讀 [AI_REVIEW_START_HERE.md](AI_REVIEW_START_HERE.md)，內含完整文獻研究、結果索引、失敗紀錄、重現方法及待核對事項。固定入口成本 1.040967；實驗性線長精修 1.035647，均為公開開發集 R=1，不能當成正式競賽排名。\n\n---\n\n"
    if not original.startswith("# 最新研究與 AI 審查入口"):
        readme.write_text(banner + original, encoding="utf-8")
    touched.add("README.md")
    # Root brief retains its historical URL; fix its links for the new full copy.
    brief = (ROOT / "RESEARCH_BRIEF.md").read_text(encoding="utf-8")
    for prefix in ("docs/", "results/", "solvers/", "scripts/"):
        brief = brief.replace("](" + prefix, "](research/" + prefix)
    (DEST / "RESEARCH_BRIEF.md").write_text(brief, encoding="utf-8")
    touched.add("RESEARCH_BRIEF.md")
    for name in ("AI_REVIEW_START_HERE.md",):
        copy(ROOT / "docs" / name, name)
    duplicate = DEST / "research/docs/AI_REVIEW_START_HERE.md"
    if duplicate.exists():
        duplicate.unlink()
    research_manifest = {"date": "2026-12-06 Asia/Taipei", "entrypoint": "research/optimizer.py",
                         "official_evaluator_modified": False, "datasets_or_weights_included": False,
                         "review_entry": "AI_REVIEW_START_HERE.md", "tests_passed": 47,
                         "files": {name: hashlib.sha256((DEST/name).read_bytes()).hexdigest()
                                   for name in sorted(touched) if name.startswith("research/") and not name.endswith("MANIFEST.json")}}
    (DEST / "research/MANIFEST.json").write_text(json.dumps(research_manifest, indent=2), encoding="utf-8")
    touched.add("research/MANIFEST.json")
    manifest = {p.relative_to(DEST).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
                for p in sorted(DEST.rglob("*")) if p.is_file()
                and not any(x in {".git", "__pycache__"} for x in p.relative_to(DEST).parts)
                and p.name != "MANIFEST.sha256.json"}
    (DEST / "MANIFEST.sha256.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    touched.add("MANIFEST.sha256.json")
    records = []
    for name in sorted(touched):
        data = (DEST / name).read_bytes()
        records.append({"path": name, "bytes": len(data),
                        "git_sha": hashlib.sha1(b"blob " + str(len(data)).encode() + b"\0" + data).hexdigest()})
    (ROOT / "tmp/research/publish_records.json").write_text(json.dumps(records), encoding="utf-8")
    print(json.dumps({"files": len(records), "bytes": sum(x["bytes"] for x in records),
                      "archives": len(archives), "largest": sorted(records, key=lambda r:-r["bytes"])[:3]}, indent=2))


if __name__ == "__main__":
    main()

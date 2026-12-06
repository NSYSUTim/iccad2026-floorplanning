"""Prepare source and complete review evidence in the existing export checkout.

Does not publish. Large upstream datasets, checkpoints, environments and private
conversation/search caches are excluded. Historical stages/sources are archived.
"""
import hashlib
import json
import re
import shutil
import zipfile
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
DEST = ROOT / "exports/iccad2026-floorplanning-baseline-guide"


def main():
    assert DEST.resolve().is_relative_to(ROOT.resolve()) and (DEST / ".git").is_dir()
    snapshot_date = datetime.now(ZoneInfo("Asia/Taipei")).strftime("%Y-%m-%d")
    controlled_path = ROOT / "results/fair_comparison/analysis.json"
    controlled = json.loads(controlled_path.read_text(encoding="utf-8")) if controlled_path.exists() else None
    linux_log = ROOT / "results/fair_comparison/setup/validation.log"
    linux_validation = None
    if linux_log.exists():
        match = re.search(r"(\d+) passed", linux_log.read_text(encoding="utf-8"))
        linux_validation = {"passed": int(match.group(1)) if match else None,
                            "log_sha256": hashlib.sha256(linux_log.read_bytes()).hexdigest(),
                            "log": "results/fair_comparison/setup/validation.log"}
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
    for folder, extensions in [("docs", {".md", ".json", ".png"}), ("scripts", {".py", ".sh", ".mjs"}),
                               ("solvers", {".py"}), ("tests", {".py"}), ("patches", {".patch"})]:
        for source in (ROOT / folder).rglob("*"):
            if source.is_file() and source.suffix in extensions and "__pycache__" not in source.parts and source.name != "AI_REVIEW_START_HERE.md":
                copy(source, "research/" + source.relative_to(ROOT).as_posix())
    archives = []
    for source in (ROOT / "results").rglob("*"):
        if not source.is_file() or "__pycache__" in source.parts:
            continue
        relative = source.relative_to(ROOT / "results")
        if any(p in {"stages", "source_snapshot", "pilot_source_snapshot"} for p in relative.parts):
            continue
        if relative.parts[0] == "fair_comparison" and source.name in {"native_python.txt", "host_monitor_pid.txt", "monitor.stop"}:
            continue
        if source.suffix.lower() in {".json", ".jsonl", ".csv", ".md", ".log", ".png", ".html", ".txt"}:
            copy(source, "research/results/" + relative.as_posix())
    for experiment in (ROOT / "results").iterdir():
        if not experiment.is_dir():
            continue
        files = [p for directory in (experiment / "stages", experiment / "source_snapshot", experiment / "pilot_source_snapshot")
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
    for project in ("FloorSet", "Trinity", "parsac"):
        for source in (ROOT / "vendor" / project).iterdir():
            if source.is_file() and source.name.lower().startswith(("license", "copying", "notice")):
                copy(source, "research/upstream_licenses/" + project + "/" + source.name)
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
    banner = (f"# 最新研究與 AI 審查入口（{snapshot_date}）\n\n"
              "請先閱讀 [AI_REVIEW_START_HERE.md](AI_REVIEW_START_HERE.md)。"
              "新的[資源控制比較報告](research/results/fair_comparison/REPORT.md)列出原公開 100 題的品質與實測時間；"
              "[比較協定](research/docs/FAIR_COMPARISON_PROTOCOL.md)說明設定選擇、計時範圍及解讀。"
              "品質為本機 R=1，並非正式競賽排名。\n\n---\n\n")
    if original.startswith("# 最新研究與 AI 審查入口") and "\n---\n\n" in original:
        original = original.split("\n---\n\n", 1)[1]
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
    research_manifest = {"date": snapshot_date + " Asia/Taipei", "entrypoint": "research/optimizer.py",
                         "official_evaluator_modified": False, "upstream_datasets_or_model_weights_included": False,
                         "allowed_input_audit_arrays_and_constructed_fixtures_included": True,
                         "review_entry": "AI_REVIEW_START_HERE.md",
                         "historical_windows_full_suite_passed": 47,
                         "controlled_linux_validation": linux_validation,
                         "controlled_comparison": {"status": "complete" if controlled else "running",
                             "completed_runs": controlled.get("completed_runs") if controlled else None,
                             "protocol_sha256": controlled.get("protocol_sha256") if controlled else None},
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

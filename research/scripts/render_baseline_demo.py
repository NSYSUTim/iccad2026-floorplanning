"""Visualize saved official B*-tree SA results; never invoke an optimizer.

Reference labels are used only for this offline comparison and diagnostics.
The original result JSON and official evaluator/optimizer are read-only.
"""
from __future__ import annotations

import argparse
from dataclasses import asdict
import hashlib
import json
import math
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
OFFICIAL = ROOT / "vendor/FloorSet/iccad2026contest"
os.environ.setdefault("MPLCONFIGDIR", str(ROOT / ".cache/matplotlib"))
sys.path.insert(0, str(OFFICIAL))


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def diagnose(positions, targets, constraints, areas, metrics):
    """Attribute violations to blocks, then reconcile with Intel's counts."""
    import iccad2026_evaluate as official
    from shapely.geometry import box
    from shapely.ops import unary_union

    n = len(positions)
    hard = [[] for _ in positions]
    soft = [[] for _ in positions]
    overlaps = []
    dimension_ids, area_ids, boundary_ids = [], [], []
    for i, (x, y, w, h) in enumerate(positions):
        con = constraints[i]
        if official.check_dimension_hard_constraints(
            [positions[i]], [targets[i]], constraints[i:i+1], 1
        ):
            dimension_ids.append(i)
            tx, ty, tw, th = targets[i]
            if abs(w - tw) > 1e-4 or abs(h - th) > 1e-4:
                hard[i].append("固定寬高不符")
            if con[1] and (abs(x - tx) > 1e-4 or abs(y - ty) > 1e-4):
                hard[i].append("預放位置不符")
        if not (con[0] or con[1]) and official.check_area_tolerance(
            [positions[i]], areas[i:i+1]
        ):
            area_ids.append(i)
            hard[i].append("面積誤差超過 1%")
        for j in range(i + 1, n):
            if official.check_overlap([positions[i], positions[j]]):
                overlaps.append([i, j])
                hard[i].append(f"與 #{j} 重疊")
                hard[j].append(f"與 #{i} 重疊")

    bounds = [min(p[0] for p in positions), min(p[1] for p in positions),
              max(p[0] + p[2] for p in positions), max(p[1] + p[3] for p in positions)]
    for i, (x, y, w, h) in enumerate(positions):
        code = int(constraints[i, 4])
        touch = {1: abs(x - bounds[0]) < 1e-6, 2: abs(x + w - bounds[2]) < 1e-6,
                 4: abs(y + h - bounds[3]) < 1e-6, 8: abs(y - bounds[1]) < 1e-6}
        if any(code & b and not touch[b] for b in touch):
            boundary_ids.append(i)
            soft[i].append("未貼指定邊界")
    grouping, mib = [], []
    for column, output in ((3, grouping), (2, mib)):
        group_ids = sorted({int(c[column]) for c in constraints if c[column] > 0})
        for group_id in group_ids:
            ids = [i for i in range(n) if int(constraints[i, column]) == group_id]
            if column == 3:
                geom = unary_union([box(x, y, x+w, y+h) for x, y, w, h in
                                    (positions[i] for i in ids)])
                violation = len(geom.geoms) - 1 if geom.geom_type == "MultiPolygon" else 0
                message = f"群組 {group_id} 未連成一塊"
            else:
                violation = len({(round(positions[i][2], 4), round(positions[i][3], 4))
                                 for i in ids}) - 1
                message = f"MIB {group_id} 寬高不一致"
            output.append({"id": group_id, "blocks": ids, "violations": violation})
            if violation:
                for i in ids:
                    soft[i].append(message)
    observed = {"overlap_violations": len(overlaps), "area_violations": len(area_ids),
                "dimension_violations": len(dimension_ids), "boundary_violations": len(boundary_ids),
                "grouping_violations": sum(g["violations"] for g in grouping),
                "mib_violations": sum(g["violations"] for g in mib)}
    for key, value in observed.items():
        if value != metrics[key]:
            raise ValueError(f"Diagnostic attribution mismatch: {key}: {value} != {metrics[key]}")
    return {"hard": hard, "soft": soft, "overlaps": overlaps, "bounds": bounds,
            "dimension_ids": dimension_ids, "area_ids": area_ids,
            "boundary_ids": boundary_ids, "grouping": grouping, "mib": mib}


def plot_case(case, output):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.patches import Rectangle, Patch
    from matplotlib import font_manager

    available = {font.name for font in font_manager.fontManager.ttflist}
    for name in ("Microsoft JhengHei", "Noto Sans CJK TC", "Microsoft YaHei"):
        if name in available:
            plt.rcParams["font.family"] = [name, "DejaVu Sans"]
            break
    plt.rcParams["axes.unicode_minus"] = False
    fig, axes = plt.subplots(1, 2, figsize=(13, 7.2))
    fig.subplots_adjust(left=.065, right=.98, bottom=.17, top=.81, wspace=.18)
    pts = case["reference"] + case["solution"]
    xmin = min(0, min(p[0] for p in pts))
    ymin = min(0, min(p[1] for p in pts))
    xmax = max(p[0]+p[2] for p in pts)
    ymax = max(p[1]+p[3] for p in pts)
    span = max(xmax-xmin, ymax-ymin)
    hard = case["diagnostics"]["hard"]
    preplaced = {i for i, con in enumerate(case["constraints"]) if con[1]}
    for ax, positions, title, is_sa in zip(axes, (case["reference"], case["solution"]),
                                         ("資料集參考布局", "官方 B*-Tree + SA 實跑結果"), (False, True)):
        for i, (x, y, w, h) in enumerate(positions):
            bad = is_sa and bool(hard[i])
            con = case["constraints"][i]
            ax.add_patch(Rectangle((x, y), w, h, facecolor="#dce8f1",
                                  edgecolor="#b42318" if bad else "#51616d",
                                  linewidth=1.5 if bad else .55,
                                  hatch="///" if con[1] else None))
            ax.text(x+w/2, y+h/2, str(i), ha="center", va="center",
                    fontsize=8 if case["block_count"] < 60 else 6, color="#152536")
        if is_sa:
            for i in preplaced:
                x, y, w, h = case["reference"][i]
                ax.add_patch(Rectangle((x, y), w, h, fill=False, edgecolor="#9c4f00",
                                      linestyle="--", linewidth=1.3))
        x0, y0 = min(p[0] for p in positions), min(p[1] for p in positions)
        x1, y1 = max(p[0]+p[2] for p in positions), max(p[1]+p[3] for p in positions)
        ax.add_patch(Rectangle((x0, y0), x1-x0, y1-y0, fill=False,
                              edgecolor="#6c7680", linestyle=":", linewidth=1))
        ax.set_xlim(xmin - span*.035, xmax + span*.035)
        ax.set_ylim(ymin - span*.035, ymax + span*.035)
        ax.set_aspect("equal", adjustable="box")
        ax.set_title(title, fontsize=12, pad=12)
        ax.set_xlabel("X（資料座標）")
        ax.set_ylabel("Y（資料座標）")
        ax.spines[["top", "right"]].set_visible(False)
    m = case["metrics"]
    fig.suptitle(f"驗證題 {case['test_id']} · {case['block_count']} 個模組 · 同一座標比例", fontsize=15, y=.96)
    fig.text(.5, .886, f"相對官方參考值：線長 {case['saved']['hpwl_gap']:+.1%}　"
             f"包圍面積 {case['saved']['area_gap']:+.1%}　單題 cost {case['saved']['cost']:.0f}（不可行）",
             ha="center", fontsize=11)
    fig.legend(handles=[Patch(facecolor="#dce8f1", edgecolor="#51616d", label="模組；數字為模組 ID"),
                        Patch(facecolor="#dce8f1", edgecolor="#b42318", label="硬限制違規"),
                        Patch(facecolor="#dce8f1", hatch="///", label="預放模組"),
                        Patch(facecolor="none", edgecolor="#9c4f00", linestyle="--", label="預放模組應在的位置")],
               loc="lower center", bbox_to_anchor=(.5, .075), ncol=4, fontsize=9, frameon=False)
    fig.text(.5, .045, f"官方檢查：重疊 {m['overlap_violations']} 對；面積超標 {m['area_violations']} 個；"
             f"固定尺寸／預放位置不符 {m['dimension_violations']} 個。圖為已保存的最終布局。",
             ha="center", fontsize=10)
    fig.savefig(output, dpi=165)
    plt.close(fig)


def main():
    parser = argparse.ArgumentParser(__doc__)
    parser.add_argument("--result", type=Path, default=ROOT / "results/official_template_smoke/official_result.json")
    parser.add_argument("--output-dir", type=Path, default=ROOT / "results/official_template_visualization")
    parser.add_argument("--fragment", type=Path)
    args = parser.parse_args()
    import torch
    import iccad2026_evaluate as official
    torch.set_num_threads(2)
    torch.set_num_interop_threads(1)
    watched = [args.result, OFFICIAL / "optimizer_template.py", OFFICIAL / "iccad2026_evaluate.py"]
    hashes = {str(p): digest(p) for p in watched}
    args.output_dir.mkdir(parents=True, exist_ok=True)
    saved = json.loads(args.result.read_text(encoding="utf-8"))
    evaluator = official.ContestEvaluator(str(ROOT / "data"), verbose=False)
    # Load only the local validation files; the optimizer loader is never called.
    if not (ROOT / "data/LiteTensorDataTest/config_100").is_dir():
        raise FileNotFoundError("Local validation dataset is required; downloads are disabled here")
    dataset = official.FloorplanDatasetLiteTest(str(ROOT / "data"))
    cases = []
    for record in saved["test_results"]:
        case_id, n = record["test_id"], record["block_count"]
        sample = dataset[case_id]
        areas, b2b, p2b, pins, constraints = sample["input"]
        baseline, reference = evaluator._extract_baseline(case_id, sample["label"], b2b, p2b, pins, n)
        positions = record["positions"]
        if len(reference) != n or len(positions) != n:
            raise ValueError(f"Wrong block count for case {case_id}")
        metrics = asdict(official.evaluate_solution(
            {"positions": positions, "runtime": record["runtime_seconds"]}, baseline,
            constraints, b2b, p2b, pins, areas, reference, median_runtime=record["runtime_seconds"]))
        for key in ("is_feasible", "hpwl_gap", "area_gap", "violations_relative", "cost"):
            if not math.isclose(float(metrics[key]), float(record[key]), rel_tol=1e-9, abs_tol=1e-9):
                raise ValueError(f"Saved-result mismatch for case {case_id}: {key}")
        diagnostics = diagnose(positions, reference, constraints[:n], areas, metrics)
        case = {"test_id": case_id, "block_count": n, "reference": reference,
                "solution": positions, "area_targets": areas[:n].tolist(),
                "constraints": constraints[:n].tolist(),
                "pins": pins[pins[:, 0] != -1].tolist(),
                "b2b": b2b[b2b[:, 0] != -1].tolist(), "p2b": p2b[p2b[:, 0] != -1].tolist(),
                "baseline": baseline, "metrics": metrics, "diagnostics": diagnostics,
                "reference_drawn_hpwl": official.calculate_hpwl_b2b(reference, b2b) + official.calculate_hpwl_p2b(reference, p2b, pins),
                "reference_drawn_area": official.calculate_bbox_area(reference),
                "saved": {k: v for k, v in record.items() if k != "positions"}}
        plot_case(case, args.output_dir / f"case_{case_id}_comparison.png")
        cases.append(case)
        print(json.dumps({"test_id": case_id, "hard": {k: metrics[k] for k in
              ("overlap_violations", "area_violations", "dimension_violations")},
              "soft": {k: metrics[k] for k in
              ("boundary_violations", "grouping_violations", "mib_violations")},
              "metrics_match_saved": True}), flush=True)
    payload = {"source": str(args.result), "history_available": False,
               "coordinate_units": "資料座標；未指定物理單位", "cases": cases}
    data = json.dumps(payload, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    (args.output_dir / "demo_data.json").write_text(data, encoding="utf-8")
    if args.fragment:
        template = (Path(__file__).parent / "baseline_layouts.fragment.html").read_text(encoding="utf-8")
        if template.count("__BASELINE_DATA__") != 1:
            raise ValueError("Expected exactly one data placeholder")
        args.fragment.parent.mkdir(parents=True, exist_ok=True)
        args.fragment.write_text(template.replace("__BASELINE_DATA__", data.replace("</", "<\\/")), encoding="utf-8")
        if args.fragment.stat().st_size >= 1_000_000:
            raise ValueError("Fragment exceeds visualization size limit")
    for path in watched:
        if hashes[str(path)] != digest(path):
            raise RuntimeError(f"Read-only source changed: {path}")
    (args.output_dir / "verification.json").write_text(json.dumps({
        "read_only_sources_sha256": hashes, "optimizer_executed": False,
        "all_saved_metrics_reproduced": True, "diagnostic_counts_match_official": True,
        "test_ids": [c["test_id"] for c in cases]}, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()

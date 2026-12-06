"""Inspect convex area slack and intended contact gaps without reference labels."""
import argparse
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "vendor/FloorSet/iccad2026contest"))
os.environ["MPLCONFIGDIR"] = str(ROOT / ".cache/matplotlib")


def main():
    parser = argparse.ArgumentParser(__doc__)
    parser.add_argument("stage")
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    import numpy as np
    from solvers.trinity_adapter import input_instance
    from solvers.joint_socp import prepare_problem
    from solvers.native_socp import solve_native
    from trinity.floorplan.legalize.pack_relations import restore

    os.environ["FLOORPLAN_REDUCE_RELATIONS"] = "1"
    os.environ["FLOORPLAN_TOPOLOGY_REPAIR"] = "1"
    saved, empty = np.load(ROOT / args.stage), np.empty((0, 3))
    n = len(saved["area_targets"])
    inst = input_instance(n, saved["area_targets"], empty, empty, np.empty((0, 2)),
                          saved["constraints"], saved["target_positions"])
    boxes, rel, abut, _ = prepare_problem(inst, saved["raw"][0], policy="raw")
    capacity, info = solve_native(inst, boxes, rel, abut)
    if capacity is None:
        raise RuntimeError(info)
    projected = capacity.copy()
    soft = inst.is_soft
    ratios = np.prod(capacity[soft, 2:], axis=1) / inst.area_targets[soft]
    factor = np.minimum(1., np.sqrt(1. / ratios))
    projected[soft, 2:] *= factor[:, None]
    projected = restore(inst, projected)

    def contact_summary(layout):
        gaps, overlaps = [], []
        for d, lo, hi in abut:
            other = 1 - d
            gaps.append(float(layout[hi, d] - layout[lo, d] - layout[lo, d + 2]))
            overlaps.append(float(min(layout[lo, other] + layout[lo, other + 2],
                                      layout[hi, other] + layout[hi, other + 2])
                                  - max(layout[lo, other], layout[hi, other])))
        return {"edges": len(gaps), "gap_above_1e_5": sum(abs(g) > 1e-5 for g in gaps),
                "orthogonal_overlap_missing": sum(g <= 1e-6 for g in overlaps),
                "gaps": gaps, "overlaps": overlaps}

    report = {"stage": args.stage, "core": info, "area_ratio_max": float(ratios.max()),
              "area_ratio_mean": float(ratios.mean()), "area_ratio_above_1_01": int((ratios > 1.01).sum()),
              "capacity_contacts": contact_summary(capacity), "projected_contacts": contact_summary(projected)}
    (ROOT / args.output).write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps({k: v if not k.endswith("contacts") else {x: y for x, y in v.items() if x not in ("gaps", "overlaps")}
                      for k, v in report.items()}, indent=2))


if __name__ == "__main__":
    main()

"""Audit numerical group contacts in solver outputs, using no reference answers."""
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
    import numpy as np
    import torch
    from iccad2026_evaluate import evaluate_solution
    from solvers.trinity_adapter import input_instance, _valid
    from trinity.floorplan.legalize.pack_relations import relations, abut_tree, snap_contacts

    parser = argparse.ArgumentParser(__doc__)
    parser.add_argument("experiment")
    args = parser.parse_args()
    folder = ROOT / "results" / args.experiment
    rows = []
    empty = np.empty((0, 3))
    for path in sorted((folder / "stages").glob("case_*.npz")):
        saved = np.load(path)
        joint = folder / "stages" / ("joint_" + path.name)
        boxes = np.load(joint)["selected"] if joint.exists() else saved["selected"]
        n = len(boxes)
        inst = input_instance(n, saved["area_targets"], empty, empty, np.empty((0, 2)),
                              saved["constraints"], saved["target_positions"])

        def counts(layout):
            m = evaluate_solution({"positions": [tuple(r) for r in layout], "runtime": 1}, {},
                                  torch.tensor(inst.constraints), torch.tensor(empty), torch.tensor(empty),
                                  torch.empty((0, 2)), torch.tensor(inst.area_targets), inst.target_positions)
            return {"boundary": m.boundary_violations, "grouping": m.grouping_violations,
                    "mib": m.mib_violations, "hard_feasible": m.is_feasible}

        rel = relations(boxes, inst.is_preplaced)
        abut = abut_tree(inst, boxes, rel, 1e-3)
        snapped = snap_contacts(boxes, abut)
        # Audit only: upstream snap may move a preplaced high endpoint. Preserve it.
        snapped[inst.is_preplaced] = inst.target_positions[inst.is_preplaced]
        rows.append({"n": n, "before": counts(boxes), "snapped": counts(snapped),
                     "snapped_valid": bool(_valid(inst, snapped)),
                     "max_coordinate_change": float(np.max(np.abs(snapped[:, :2] - boxes[:, :2])))})
    report = {"experiment": args.experiment, "cases": rows,
              "before_totals": {k: sum(row["before"][k] for row in rows) for k in ("boundary", "grouping", "mib")},
              "snapped_totals": {k: sum(row["snapped"][k] for row in rows) for k in ("boundary", "grouping", "mib")},
              "invalid_snapped_cases": [row["n"] for row in rows if not row["snapped_valid"]]}
    (folder / "contact_audit.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps({k: v for k, v in report.items() if k != "cases"}, indent=2))


if __name__ == "__main__":
    main()

"""Explain input-only hard contradictions in a saved raw topology/trust region."""
import argparse
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "vendor/FloorSet/iccad2026contest"))
os.environ["MPLCONFIGDIR"] = str(ROOT / ".cache/matplotlib")
os.environ["WANDB_MODE"] = "disabled"


def main():
    parser = argparse.ArgumentParser(__doc__)
    parser.add_argument("stage")
    parser.add_argument("--trust", type=float, default=2.)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    import numpy as np
    from solvers.trinity_adapter import input_instance
    from solvers.joint_socp import prepare_problem

    saved = np.load(ROOT / args.stage)
    n = len(saved["area_targets"])
    empty = np.empty((0, 3))
    inst = input_instance(n, saved["area_targets"], empty, empty, np.empty((0, 2)),
                          saved["constraints"], saved["target_positions"])
    boxes, rel, _, _ = prepare_problem(inst, saved["raw"][0], args.trust)
    bad = []
    for axis, lo, hi in rel.values():
        if inst.is_preplaced[hi] and inst.is_fixed[lo] and not inst.is_preplaced[lo]:
            if boxes[hi, axis] < boxes[lo, axis + 2] - 1e-8:
                bad.append({"axis": int(axis), "fixed_block": int(lo), "anchor": int(hi),
                            "available": float(boxes[hi, axis]), "fixed_size": float(boxes[lo, axis + 2])})
    conflicts = []
    for group in np.unique(inst.mib_id[inst.mib_id > 0]):
        members = np.nonzero(inst.mib_id == group)[0]
        locked = members[~inst.is_soft[members]]
        if len(locked):
            shape = inst.target_positions[locked[0], 2:]
            soft = members[inst.is_soft[members]]
            outside = [int(i) for i in soft if np.any(shape < boxes[i, 2:] / args.trust - 1e-8)
                       or np.any(shape > boxes[i, 2:] * args.trust + 1e-8)]
            if outside:
                conflicts.append({"group": int(group), "outside_trust": outside})
    minimum = boxes[:, 2:].copy()
    minimum[inst.is_soft] /= args.trust
    paths = []
    for axis in (0, 1):
        earliest = np.zeros(n)
        earliest[inst.is_preplaced] = boxes[inst.is_preplaced, axis]
        predecessor = [None] * n
        found = None
        for iteration in range(n):
            changed = None
            for d, lo, hi in rel.values():
                if d != axis:
                    continue
                required = earliest[lo] + minimum[lo, axis]
                if required > earliest[hi] + 1e-8:
                    predecessor[hi] = int(lo)
                    if inst.is_preplaced[hi] and required > boxes[hi, axis] + 1e-8:
                        found = {"axis": axis, "kind": "path_exceeds_anchor", "last_node": int(hi),
                                 "minimum_position": float(required), "anchor_position": float(boxes[hi, axis])}
                        break
                    earliest[hi] = required
                    changed = int(hi)
            if found or changed is None:
                break
        if found is None and changed is not None:
            found = {"axis": axis, "kind": "positive_cycle", "last_node": changed}
        if found:
            path, seen, node = [], set(), found["last_node"]
            while node is not None and node not in seen:
                seen.add(node)
                path.append(int(node))
                node = predecessor[node]
            if node is not None:
                path.append(int(node))
            found["predecessor_path_reverse"] = path
            paths.append(found)
    report = {"stage": args.stage, "trust": args.trust, "block_count": n,
              "impossible_fixed_anchor_relations": bad, "locked_mib_trust_conflicts": conflicts,
              "necessary_path_conflicts": paths}
    path = ROOT / args.output
    path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()

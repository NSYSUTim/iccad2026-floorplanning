"""Realize intended group edge contacts exactly after floating-point LP solves."""
import numpy as np

from trinity.floorplan.geometry import cand_overlaps_any
from trinity.floorplan.legalize.pack_relations import abut_tree, relations


def snap_contacts_preserving_anchors(inst, boxes, abut=None, tolerance=1e-6):
    """Close only numerical contact gaps; preserve every preplaced coordinate.

    The upstream snap can move a preplaced high endpoint. Here the movable low
    endpoint is used in that case. Shapes, areas and true topology stay unchanged.
    No overlap is introduced to make Shapely count connectivity.
    """
    out = np.asarray(boxes, dtype=np.float64).copy()
    if abut is None:
        abut = abut_tree(inst, out, relations(out, inst.is_preplaced), 1e-3)
    for _ in range(3):
        moved = False
        for axis, lo, hi in abut:
            target = out[lo, axis] + out[lo, axis + 2]
            if out[hi, axis] == target or abs(out[hi, axis] - target) > tolerance:
                continue
            if not inst.is_preplaced[hi]:
                index, value = hi, target
            elif not inst.is_preplaced[lo]:
                index, value = lo, out[hi, axis] - out[lo, axis + 2]
            else:
                continue
            candidate = out[index].copy()
            candidate[axis] = value
            if value >= 0 and not cand_overlaps_any(candidate, out, exclude={index}):
                out[index] = candidate
                moved = True
        if not moved:
            break
    return out

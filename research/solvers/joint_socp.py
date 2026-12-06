"""Joint position/shape repair using rotated second-order area cones.

Positive widths/heights satisfy w*h >= target area in the convex solve. Afterwards
soft rectangles are shrunk INSIDE those rectangles to exact target area, and a
fixed-shape LP restores contacts where possible. Intel checks the final geometry.
No reference geometry, baseline metrics or dataset access is used here.
"""
from __future__ import annotations

import os
import time
import numpy as np

from trinity.floorplan.legalize.pack_relations import restore, relations, abut_tree, clear_outside, clear_between
from trinity.floorplan.legalize.pack_lp import solve_lp, pinned_code_blocked
from solvers.trinity_adapter import _check_input_only, _valid, search_objective
from solvers.contact_snap import snap_contacts_preserving_anchors
from solvers.native_socp import solve_native
from solvers.topology_repair import repair_relations


def initialize_backend():
    backend = os.environ.get("FLOORPLAN_SOCP_BACKEND", "cvxpy")
    if backend == "cvxpy":
        import cvxpy as cp
        if "CLARABEL" not in cp.installed_solvers():
            raise RuntimeError("Install the project CLARABEL dependency first")
    elif backend != "native":
        raise ValueError(f"Unknown SOCP backend: {backend}")
    # The native Clarabel library is already imported with this module. Avoid
    # probing optional CVXPY solvers when they will never be used.


def solve_cvxpy(inst, boxes, model_rel, abut, seconds=3.0, trust=2.0, wire_weight=0.):
    """Reference expression model, retained for independent matrix validation."""
    import cvxpy as cp

    start = time.perf_counter()
    s = inst.s
    n = inst.block_count
    x, y = cp.Variable(n), cp.Variable(n)
    w, h = cp.Variable(n, nonneg=True), cp.Variable(n, nonneg=True)
    L, R, B, T = cp.Variable(4)
    c = [x >= 0, y >= 0, L >= 0, B >= 0, x >= L, y >= B, x + w <= R, y + h <= T]
    normalized = boxes / s
    locked = np.nonzero(inst.is_fixed | inst.is_preplaced)[0]
    pinned = np.nonzero(inst.is_preplaced)[0]
    free = np.nonzero(inst.is_soft)[0]
    if len(locked):
        c += [w[locked] == inst.target_positions[locked, 2] / s,
              h[locked] == inst.target_positions[locked, 3] / s]
    if len(pinned):
        c += [x[pinned] == inst.target_positions[pinned, 0] / s,
              y[pinned] == inst.target_positions[pinned, 1] / s]
    if len(free):
        area = inst.area_targets[free] / (s * s)
        c += [cp.SOC(w[free] + h[free], cp.vstack([2 * np.sqrt(area), w[free] - h[free]]), axis=0),
              w[free] >= normalized[free, 2] / trust, w[free] <= normalized[free, 2] * trust,
              h[free] >= normalized[free, 3] / trust, h[free] <= normalized[free, 3] * trust]
    for axis in (0, 1):
        selected = [(lo, hi) for d, lo, hi in model_rel.values() if d == axis]
        if selected:
            low, high = np.asarray(selected, dtype=int).T
            pos, size = (x, w) if axis == 0 else (y, h)
            c += [pos[low] + size[low] <= pos[high]]
    for group in np.unique(inst.mib_id[inst.mib_id > 0]):
        members = np.nonzero(inst.mib_id == group)[0]
        # Enforce a shared shape only when the input areas are truly compatible.
        if len(members) > 1 and np.ptp(inst.area_targets[members]) < 1e-8:
            c += [w[members] == w[members[0]], h[members] == h[members[0]]]
    penalty = 0
    for i in np.nonzero(inst.boundary_code)[0]:
        code = int(inst.boundary_code[i])
        for bit, expression in ((1, x[i] - L), (2, x[i] + w[i] - R),
                                (8, y[i] - B), (4, y[i] + h[i] - T)):
            if code & bit and not (inst.is_preplaced[i] and pinned_code_blocked(boxes, pinned, i, bit)):
                penalty += cp.abs(expression)
    for axis, lo, hi in abut:
        p, q = (x, y) if axis == 0 else (y, x)
        size, other = (w, h) if axis == 0 else (h, w)
        penalty += cp.abs(p[lo] + size[lo] - p[hi])
        penalty += cp.pos(q[lo] - q[hi] - other[hi] + 1e-5)
        penalty += cp.pos(q[hi] - q[lo] - other[lo] + 1e-5)
    span = np.maximum(np.ptp(normalized[:, :2], axis=0) + normalized[:, 2:].max(0), 1e-3)
    displacement = (cp.norm1(x - normalized[:, 0]) + cp.norm1(y - normalized[:, 1])) / n
    shape_deviation = (cp.norm1(w - normalized[:, 2]) + cp.norm1(h - normalized[:, 3])) / n
    wire_term = 0.
    if wire_weight:
        from solvers.wire_objective import wire_scale_for
        wire_scale = wire_scale_for(inst, boxes)
        for i, j, weight in inst.b2b:
            i, j = int(i), int(j)
            wire_term += weight * (cp.abs(x[i] + w[i]/2 - x[j] - w[j]/2)
                                   + cp.abs(y[i] + h[i]/2 - y[j] - h[j]/2))
        for pin, block, weight in inst.p2b:
            pin, block = int(pin), int(block)
            wire_term += weight * (cp.abs(x[block] + w[block]/2 - inst.pins_pos[pin, 0]/s)
                                   + cp.abs(y[block] + h[block]/2 - inst.pins_pos[pin, 1]/s))
        wire_term *= wire_weight / wire_scale
    problem = cp.Problem(cp.Minimize((R - L) / span[0] + (T - B) / span[1]
                                     + 10 * penalty + 0.5 * displacement + 0.1 * shape_deviation
                                     + wire_term), c)
    try:
        problem.solve(solver="CLARABEL", max_iter=150, time_limit=float(seconds),
                      tol_gap_abs=1e-8, tol_feas=1e-8, tol_gap_rel=1e-8,
                      max_threads=int(os.environ.get("FLOORPLAN_SOLVER_THREADS", "0")))
    except cp.SolverError as error:
        return None, {"status": "solver_error", "error": str(error), "seconds": time.perf_counter() - start}
    info = {"status": problem.status, "backend": "cvxpy", "seconds": time.perf_counter() - start,
            "solve_seconds": problem.solver_stats.solve_time,
            "objective": float(problem.value) if problem.value is not None and np.isfinite(problem.value) else None}
    if problem.status not in (cp.OPTIMAL, cp.OPTIMAL_INACCURATE):
        return None, info
    out = np.column_stack((x.value, y.value, w.value, h.value)) * s
    return out, info


def prepare_problem(inst, prediction, trust=2.0, policy=None):
    _check_input_only(inst)
    boxes = restore(inst, prediction)
    rel = relations(boxes, inst.is_preplaced)
    minimum_size = boxes[:, 2:].copy()
    minimum_size[inst.is_soft] /= trust
    # Repair only a relation that cannot fit between the origin and an anchor
    # even at the smallest permitted shape in the trust region.
    for key, (axis, lo, hi) in list(rel.items()):
        if inst.is_preplaced[hi] and not inst.is_preplaced[lo]:
            if boxes[hi, axis] < minimum_size[lo, axis] - 1e-9:
                alternatives = []
                for d in (0, 1):
                    alternatives.append((max(0.0, boxes[hi, d] + boxes[hi, d + 2] - boxes[lo, d]), (d, hi, lo)))
                    if boxes[hi, d] >= minimum_size[lo, d]:
                        alternatives.append((max(0.0, boxes[lo, d] + boxes[lo, d + 2] - boxes[hi, d]), (d, lo, hi)))
                rel[key] = min(alternatives, key=lambda q: q[0])[1]
    policy = policy or os.environ.get("FLOORPLAN_TOPOLOGY_POLICY", "raw")
    if policy not in ("raw", "boundary", "groups", "constraints"):
        raise ValueError(f"Unknown topology policy: {policy}")
    if policy in ("boundary", "constraints"):
        rel = clear_outside(rel, inst, boxes)
    if policy in ("groups", "constraints"):
        requested = abut_tree(inst, boxes, rel, 1e-3)
        rel = clear_between(rel, requested, boxes, inst.is_preplaced)
    if os.environ.get("FLOORPLAN_TOPOLOGY_REPAIR", "0") == "1":
        rel, inst._topology_repair_info = repair_relations(inst, boxes, rel, trust)
    else:
        inst.__dict__.pop("_topology_repair_info", None)
    model_rel = getattr(inst, "relation_reducer", lambda r, n: r)(rel, inst.block_count)
    abut = abut_tree(inst, boxes, rel, 1e-3)
    return boxes, model_rel, abut, len(rel)


def repair_joint(inst, prediction, seconds=3.0, trust=2.0, exact_contacts=True, backend=None, policy=None):
    start = time.perf_counter()
    wire_weight = float(os.environ.get("FLOORPLAN_WIRE_WEIGHT", "0"))
    if not np.isfinite(wire_weight) or wire_weight < 0:
        raise ValueError("Wirelength weight must be finite and nonnegative")
    boxes, model_rel, abut, relation_count = prepare_problem(inst, prediction, trust, policy)
    backend = backend or os.environ.get("FLOORPLAN_SOCP_BACKEND", "cvxpy")
    if backend == "cvxpy":
        out, info = solve_cvxpy(inst, boxes, model_rel, abut, seconds, trust, wire_weight)
    elif backend == "native":
        out, info = solve_native(inst, boxes, model_rel, abut, trust, seconds, wire_weight)
    else:
        raise ValueError(f"Unknown SOCP backend: {backend}")
    info.update(original_relations=relation_count, active_relations=len(model_rel))
    info["topology_policy"] = policy or os.environ.get("FLOORPLAN_TOPOLOGY_POLICY", "raw")
    if hasattr(inst, "_topology_repair_info"):
        info["hard_topology"] = inst._topology_repair_info
    if out is None:
        info["seconds"] = time.perf_counter() - start
        return None, info
    if np.any(inst.is_soft):
        ratios = np.prod(out[inst.is_soft, 2:], axis=1) / inst.area_targets[inst.is_soft]
        info["cone_area_ratio_max"] = float(ratios.max())
        info["cone_area_ratio_mean"] = float(ratios.mean())
    candidates = postprocess_shapes(inst, out, model_rel, abut, exact_contacts)
    info["valid_candidates"] = len(candidates)
    if not candidates:
        return None, info
    best = min(candidates, key=lambda b: search_objective(inst, b))
    info["seconds"] = time.perf_counter() - start
    return best, info


def postprocess_shapes(inst, out, model_rel, abut, exact_contacts=True):
    out = np.asarray(out, dtype=np.float64).copy()
    # Shrinking about the lower-left corner preserves non-overlap. Restore writes
    # immutable geometry back exactly; the following LP handles numerical contacts.
    idx = np.nonzero(inst.is_soft)[0]
    factor = np.minimum(1.0, np.sqrt(inst.area_targets[idx] / np.prod(out[idx, 2:], axis=1)))
    out[idx, 2:] *= factor[:, None]
    out = restore(inst, out)
    out[:, :2] = np.maximum(out[:, :2], 0)
    out[inst.is_preplaced] = inst.target_positions[inst.is_preplaced]
    candidates = [out] if _valid(inst, out) else []
    for amode, bmode in (("hard", "hard"), ("soft", "soft")):
        packed, _ = solve_lp(inst, out, model_rel, abut, amode, bmode, 0.5, 10.0, 1e-3)
        if packed is not None and _valid(inst, packed):
            candidates.append(packed)
    if exact_contacts:
        for candidate in list(candidates):
            snapped = snap_contacts_preserving_anchors(inst, candidate, abut)
            if _valid(inst, snapped):
                candidates.append(snapped)
    return candidates

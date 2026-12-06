"""Exact-area log-width packing with convex majorants of contact penalties.

For soft blocks actual sizes are exp(u), A*exp(-u), so area is exact. Convex
epigraphs enforce packing; contact gaps use upper affine tangents and are updated
iteratively. Every returned change must pass a reference-free official-quality
bound. References, labels and dataset identifiers are never available.
"""
import time
import os

import numpy as np

from solvers.trinity_adapter import _check_input_only, _valid
from solvers.joint_socp import prepare_problem, postprocess_shapes
from solvers.trinity_joint import physical_metrics
from solvers.quality_bound import certified_quality_improvement, uncapped_quality_ratio_bound
from trinity.floorplan.legalize.pack_lp import pinned_code_blocked


def polish_exact_area(inst, prediction, iterations=4, seconds=3., trust=2., policy="constraints"):
    import cvxpy as cp

    _check_input_only(inst)
    if not _valid(inst, prediction):
        raise ValueError("Exact-area polishing requires a hard-feasible incumbent")
    started = time.perf_counter()
    n, s = inst.block_count, inst.s
    best = np.asarray(prediction, dtype=np.float64).copy()
    before = best_metrics = physical_metrics(inst, best)
    boxes, rel, abut, _ = prepare_problem(inst, best, trust, policy)
    initial = boxes / s
    area = inst.area_targets / (s * s)
    free = np.nonzero(inst.is_soft)[0]
    locked = np.nonzero(~inst.is_soft)[0]
    pinned = np.nonzero(inst.is_preplaced)[0]
    initial_u = np.log(initial[:, 2])
    center = cp.Parameter(n)
    kw, bw, kh, bh = [cp.Parameter(n) for _ in range(4)]
    x, y, u = cp.Variable(n), cp.Variable(n), cp.Variable(n)
    w, h = cp.Variable(n, nonneg=True), cp.Variable(n, nonneg=True)
    L, R, B, T = cp.Variable(4)
    c = [x >= 0, y >= 0, L >= 0, B >= 0, x >= L, y >= B, x + w <= R, y + h <= T]
    if len(free):
        c += [cp.exp(u[free]) <= w[free], cp.multiply(area[free], cp.exp(-u[free])) <= h[free],
              u[free] >= initial_u[free] - np.log(trust),
              u[free] <= initial_u[free] + np.log(trust),
              u[free] >= center[free] - np.log(1.5), u[free] <= center[free] + np.log(1.5)]
    if len(locked):
        c += [w[locked] == inst.target_positions[locked, 2] / s,
              h[locked] == inst.target_positions[locked, 3] / s, u[locked] == initial_u[locked]]
    if len(pinned):
        c += [x[pinned] == inst.target_positions[pinned, 0] / s,
              y[pinned] == inst.target_positions[pinned, 1] / s]
    for axis in (0, 1):
        selected = [(lo, hi) for d, lo, hi in rel.values() if d == axis]
        if selected:
            lo, hi = np.asarray(selected, dtype=int).T
            pos, size = (x, w) if axis == 0 else (y, h)
            c += [pos[lo] + size[lo] <= pos[hi]]
    for group in np.unique(inst.mib_id[inst.mib_id > 0]):
        members = np.nonzero(inst.mib_id == group)[0]
        if len(members) > 1 and np.ptp(inst.area_targets[members]) < 1e-8:
            c += [u[members] == u[members[0]]]
    linear_w, linear_h = cp.multiply(kw, u) + bw, cp.multiply(kh, u) + bh
    penalty = 0
    for i in np.nonzero(inst.boundary_code)[0]:
        sides = ((1, x[i] - L), (2, R - x[i] - linear_w[i]),
                 (8, y[i] - B), (4, T - y[i] - linear_h[i]))
        for bit, expression in sides:
            if int(inst.boundary_code[i]) & bit and not (
                    inst.is_preplaced[i] and pinned_code_blocked(boxes, pinned, i, bit)):
                penalty += expression
    for axis, lo, hi in abut:
        p, q = (x, y) if axis == 0 else (y, x)
        size, other = (linear_w, linear_h) if axis == 0 else (linear_h, linear_w)
        penalty += p[hi] - p[lo] - size[lo]
        penalty += cp.pos(q[lo] - q[hi] - other[hi] + 1e-5)
        penalty += cp.pos(q[hi] - q[lo] - other[lo] + 1e-5)
    span = np.maximum(np.ptp(initial[:, :2], axis=0) + initial[:, 2:].max(0), 1e-3)
    displacement = (cp.norm1(x - initial[:, 0]) + cp.norm1(y - initial[:, 1])) / n
    shape = cp.norm1(u - initial_u) / n
    problem = cp.Problem(cp.Minimize((R - L) / span[0] + (T - B) / span[1]
                                     + 10 * penalty + .5 * displacement + .01 * shape), c)
    current_u, history = initial_u.copy(), []
    for step in range(iterations):
        widths, heights = np.exp(current_u), area / np.exp(current_u)
        widths[locked], heights[locked] = initial[locked, 2], initial[locked, 3]
        aw, ah = np.zeros(n), np.zeros(n)
        aw[free], ah[free] = widths[free], -heights[free]
        center.value = current_u
        kw.value, kh.value = aw, ah
        bw.value, bh.value = widths - aw * current_u, heights - ah * current_u
        try:
            problem.solve(solver="CLARABEL", warm_start=True, max_iter=150, time_limit=float(seconds),
                          tol_gap_abs=1e-8, tol_gap_rel=1e-8, tol_feas=1e-8,
                          max_threads=int(os.environ.get("FLOORPLAN_SOLVER_THREADS", "0")))
        except cp.SolverError as error:
            history.append({"status": "solver_error", "error": str(error)})
            break
        row = {"step": step, "status": problem.status, "solve_seconds": problem.solver_stats.solve_time}
        history.append(row)
        if problem.status not in (cp.OPTIMAL, cp.OPTIMAL_INACCURATE):
            break
        next_u = np.asarray(u.value).copy()
        next_u[locked] = initial_u[locked]
        actual_w = np.exp(next_u)
        out = np.column_stack((x.value, y.value, actual_w, area / actual_w)) * s
        out[locked, 2:] = inst.target_positions[locked, 2:]
        candidates = postprocess_shapes(inst, out, rel, abut)
        accepted = 0
        for candidate in candidates:
            metrics = physical_metrics(inst, candidate)
            if certified_quality_improvement(metrics, best_metrics):
                best, best_metrics = candidate, metrics
                accepted += 1
        row.update(valid_candidates=len(candidates), accepted_candidates=accepted,
                   objective=float(problem.value), metrics=best_metrics,
                   shape_step=float(np.max(np.abs(next_u - current_u))))
        current_u = next_u
        if accepted and best_metrics[2] == 0:
            break
        if row["shape_step"] < 1e-5:
            break
    info = {"method": "exact_area_log_width_majorization", "policy": policy,
            "before": before, "after": best_metrics, "accepted": before != best_metrics,
            "quality_ratio_bound": uncapped_quality_ratio_bound(best_metrics, before),
            "seconds": time.perf_counter() - started, "history": history}
    return best, info

"""Sparse Clarabel formulation equivalent to the CVXPY joint-repair model.

Only matrix assembly changes: constraints, area cones, objective, immutable geometry
and solve tolerances match the reference formulation. No instance work is cached.
Clarabel interface: https://clarabel.org/stable/python/getting_started_py/
"""
import time
import os

import clarabel
import numpy as np
from scipy import sparse
from trinity.floorplan.legalize.pack_lp import pinned_code_blocked


class ConeModel:
    def __init__(self, variable_count):
        self.q = [0.] * variable_count
        self.equalities = []
        self.inequalities = []
        self.area_cones = []

    def variable(self, cost=0.):
        index = len(self.q)
        self.q.append(float(cost))
        return index

    def le(self, terms, rhs=0.):
        self.inequalities.append((terms, float(rhs)))

    def eq(self, terms, rhs=0.):
        self.equalities.append((terms, float(rhs)))

    def absolute(self, terms, target, cost):
        t = self.variable(cost)
        for sign in (1., -1.):
            row = {i: sign * c for i, c in terms.items()}
            row[t] = -1.
            self.le(row, sign * target)

    def positive(self, terms, target, cost):
        t = self.variable(cost)
        row = dict(terms)
        row[t] = -1.
        self.le(row, target)
        self.le({t: -1.})

    def solve(self, seconds):
        rows, cones = [], []
        if self.equalities:
            rows.extend(self.equalities)
            cones.append(clarabel.ZeroConeT(len(self.equalities)))
        rows.extend(self.inequalities)
        cones.append(clarabel.NonnegativeConeT(len(self.inequalities)))
        for cone in self.area_cones:
            rows.extend(cone)
            cones.append(clarabel.SecondOrderConeT(3))
        row_index, col_index, values, rhs = [], [], [], []
        for r, (terms, b) in enumerate(rows):
            rhs.append(b)
            for i, coefficient in terms.items():
                if coefficient:
                    row_index.append(r)
                    col_index.append(int(i))
                    values.append(float(coefficient))
        count = len(self.q)
        A = sparse.coo_matrix((values, (row_index, col_index)), shape=(len(rows), count)).tocsc()
        P = sparse.csc_matrix((count, count))
        settings = clarabel.DefaultSettings()
        settings.verbose = False
        settings.max_iter = 150
        settings.max_threads = int(os.environ.get("FLOORPLAN_SOLVER_THREADS", "0"))
        settings.time_limit = float(seconds)
        settings.tol_gap_abs = settings.tol_gap_rel = settings.tol_feas = 1e-8
        solver = clarabel.DefaultSolver(P, np.asarray(self.q), A, np.asarray(rhs), cones, settings)
        return solver.solve(), {"variables": count, "rows": len(rows), "matrix_nonzeros": A.nnz}


def solve_native(inst, boxes, model_rel, abut, trust=2., seconds=3., wire_weight=0.):
    start = time.perf_counter()
    n, s = inst.block_count, inst.s
    initial = boxes / s
    X, Y, W, H = [np.arange(k * n, (k + 1) * n) for k in range(4)]
    L, R, B, T = range(4 * n, 4 * n + 4)
    model = ConeModel(4 * n + 4)
    for i in range(n):
        for column in (X[i], Y[i], W[i], H[i]):
            model.le({column: -1.})
        model.le({L: 1., X[i]: -1.})
        model.le({X[i]: 1., W[i]: 1., R: -1.})
        model.le({B: 1., Y[i]: -1.})
        model.le({Y[i]: 1., H[i]: 1., T: -1.})
        if inst.is_fixed[i] or inst.is_preplaced[i]:
            model.eq({W[i]: 1.}, inst.target_positions[i, 2] / s)
            model.eq({H[i]: 1.}, inst.target_positions[i, 3] / s)
        else:
            area = inst.area_targets[i] / (s * s)
            # b-Az = [w+h, 2sqrt(area), w-h] is a second-order cone.
            model.area_cones.append([({W[i]: -1., H[i]: -1.}, 0.),
                                     ({}, float(2 * np.sqrt(area))),
                                     ({W[i]: -1., H[i]: 1.}, 0.)])
            for column, original in ((W[i], initial[i, 2]), (H[i], initial[i, 3])):
                model.le({column: -1.}, -original / trust)
                model.le({column: 1.}, original * trust)
        if inst.is_preplaced[i]:
            model.eq({X[i]: 1.}, inst.target_positions[i, 0] / s)
            model.eq({Y[i]: 1.}, inst.target_positions[i, 1] / s)
    model.le({L: -1.})
    model.le({B: -1.})
    for axis, lo, hi in model_rel.values():
        pos, size = (X, W) if axis == 0 else (Y, H)
        model.le({pos[lo]: 1., size[lo]: 1., pos[hi]: -1.})
    for group in np.unique(inst.mib_id[inst.mib_id > 0]):
        members = np.nonzero(inst.mib_id == group)[0]
        if len(members) > 1 and np.ptp(inst.area_targets[members]) < 1e-8:
            first = members[0]
            for member in members[1:]:
                model.eq({W[member]: 1., W[first]: -1.})
                model.eq({H[member]: 1., H[first]: -1.})
    pinned = np.nonzero(inst.is_preplaced)[0]
    for i in np.nonzero(inst.boundary_code)[0]:
        sides = ((1, {X[i]: 1., L: -1.}),
                 (2, {X[i]: 1., W[i]: 1., R: -1.}),
                 (8, {Y[i]: 1., B: -1.}),
                 (4, {Y[i]: 1., H[i]: 1., T: -1.}))
        for bit, expression in sides:
            if int(inst.boundary_code[i]) & bit and not (
                    inst.is_preplaced[i] and pinned_code_blocked(boxes, pinned, i, bit)):
                model.absolute(expression, 0., 10.)
    for axis, lo, hi in abut:
        p, q = (X, Y) if axis == 0 else (Y, X)
        size, other = (W, H) if axis == 0 else (H, W)
        model.absolute({p[lo]: 1., size[lo]: 1., p[hi]: -1.}, 0., 10.)
        model.positive({q[lo]: 1., q[hi]: -1., other[hi]: -1.}, -1e-5, 10.)
        model.positive({q[hi]: 1., q[lo]: -1., other[lo]: -1.}, -1e-5, 10.)
    span = np.maximum(np.ptp(initial[:, :2], axis=0) + initial[:, 2:].max(0), 1e-3)
    model.q[R], model.q[L] = 1 / span[0], -1 / span[0]
    model.q[T], model.q[B] = 1 / span[1], -1 / span[1]
    for i in range(n):
        for column, value in ((X[i], initial[i, 0]), (Y[i], initial[i, 1])):
            model.absolute({column: 1.}, value, .5 / n)
        for column, value in ((W[i], initial[i, 2]), (H[i], initial[i, 3])):
            model.absolute({column: 1.}, value, .1 / n)
    # Two-terminal nets make the official weighted HPWL a sum of absolute
    # center differences. The scale is this input-only candidate's wirelength;
    # no reference geometry or evaluator metric enters the conic model.
    wire_scale = None
    if wire_weight:
        from solvers.wire_objective import wire_scale_for
        wire_scale = wire_scale_for(inst, boxes)
        for i, j, weight in inst.b2b:
            i, j = int(i), int(j)
            if i == j or weight <= 0:
                continue
            for pos, size in ((X, W), (Y, H)):
                model.absolute({pos[i]: 1., size[i]: .5, pos[j]: -1., size[j]: -.5},
                               0., wire_weight * weight / wire_scale)
        for pin, block, weight in inst.p2b:
            pin, block = int(pin), int(block)
            if weight <= 0:
                continue
            for axis, (pos, size) in enumerate(((X, W), (Y, H))):
                model.absolute({pos[block]: 1., size[block]: .5},
                               inst.pins_pos[pin, axis] / s,
                               wire_weight * weight / wire_scale)
    built = time.perf_counter()
    solution, dimensions = model.solve(seconds)
    status = str(solution.status)
    info = {"backend": "clarabel_native", "native_status": status,
            "status": {"Solved": "optimal", "AlmostSolved": "optimal_inaccurate"}.get(status, status),
            "seconds": time.perf_counter() - start,
            "build_expression_seconds": built - start,
            "solve_seconds": float(solution.solve_time),
            "objective": float(solution.obj_val) if np.isfinite(solution.obj_val) else None, **dimensions}
    info.update(wire_weight=float(wire_weight), wire_normalizer=wire_scale)
    if status not in ("Solved", "AlmostSolved"):
        return None, info
    primal = np.asarray(solution.x)
    return np.column_stack((primal[X], primal[Y], primal[W], primal[H])) * s, info

"""Fixed-shape weighted-HPWL LP inside an incumbent's bounding rectangle.

Keep the incumbent's non-overlap orders, existing group contacts, boundary
contacts and immutable geometry. Accept only an input-checkable physical Pareto
improvement. The certificate concerns quality; solve time is still charged.
"""
import time

import numpy as np
from ortools.linear_solver import pywraplp

from solvers.trinity_adapter import _check_input_only, _valid
from solvers.trinity_joint import physical_metrics
from solvers.quality_bound import certified_quality_improvement
from solvers.contact_snap import snap_contacts_preserving_anchors
from trinity.floorplan.geometry import bounding_box
from trinity.floorplan.legalize.pack_relations import relations
from solvers.relation_reduction import reduce_relations


def existing_contact_forest(inst, boxes):
    parent = list(range(inst.block_count))

    def root(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    edges = []
    for i in range(inst.block_count):
        for j in range(i + 1, inst.block_count):
            if inst.cluster_id[i] <= 0 or inst.cluster_id[i] != inst.cluster_id[j] or root(i) == root(j):
                continue
            candidates = []
            for axis in (0, 1):
                other = 1 - axis
                overlap = (min(boxes[i, other] + boxes[i, other + 2], boxes[j, other] + boxes[j, other + 2])
                           - max(boxes[i, other], boxes[j, other]))
                if overlap <= 1e-6:
                    continue
                for lo, hi in ((i, j), (j, i)):
                    gap = abs(boxes[lo, axis] + boxes[lo, axis + 2] - boxes[hi, axis])
                    if gap <= 1e-6:
                        candidates.append((gap, axis, lo, hi))
            if candidates:
                _, axis, lo, hi = min(candidates)
                edges.append((axis, lo, hi))
                parent[root(i)] = root(j)
    return edges


def compact_wirelength(inst, prediction, milliseconds=1000, ordered=False):
    _check_input_only(inst)
    started = time.perf_counter()
    original = np.asarray(prediction, dtype=float).copy()
    if not _valid(inst, original):
        raise ValueError("Wire compaction needs a hard-feasible incumbent")
    before = physical_metrics(inst, original)
    solver = pywraplp.Solver.CreateSolver("GLOP")
    solver.SetTimeLimit(milliseconds)
    inf = solver.infinity()
    left, bottom, right, top = bounding_box(original)
    X, Y = [], []
    for i, row in enumerate(original):
        for axis, variables, low, high in ((0, X, left, right), (1, Y, bottom, top)):
            lo, hi = low, max(low, high - row[axis + 2])
            if inst.is_preplaced[i]:
                lo = hi = float(inst.target_positions[i, axis])
            variables.append(solver.NumVar(float(lo), float(hi), ""))
    L, R = solver.NumVar(left, right, ""), solver.NumVar(left, right, "")
    B, T = solver.NumVar(bottom, top, ""), solver.NumVar(bottom, top, "")
    for i in range(inst.block_count):
        solver.Add(X[i] >= L)
        solver.Add(X[i] + original[i, 2] <= R)
        solver.Add(Y[i] >= B)
        solver.Add(Y[i] + original[i, 3] <= T)
        expressions = {1: (X[i] - L, original[i, 0] - left),
                       2: (X[i] + original[i, 2] - R, original[i, 0] + original[i, 2] - right),
                       8: (Y[i] - B, original[i, 1] - bottom),
                       4: (Y[i] + original[i, 3] - T, original[i, 1] + original[i, 3] - top)}
        for bit, (expr, gap) in expressions.items():
            if int(inst.boundary_code[i]) & bit and abs(gap) < 1e-6:
                solver.Add(expr == 0.)
    rel = reduce_relations(relations(original, inst.is_preplaced), inst.block_count)
    for axis, lo, hi in rel.values():
        pos = X if axis == 0 else Y
        solver.Add(pos[lo] + original[lo, axis + 2] <= pos[hi])
    contacts = existing_contact_forest(inst, original)
    for axis, lo, hi in contacts:
        p, q = (X, Y) if axis == 0 else (Y, X)
        other = 1 - axis
        solver.Add(p[lo] + original[lo, axis + 2] == p[hi])
        overlap = min(original[lo, other] + original[lo, other + 2], original[hi, other] + original[hi, other + 2]) - max(original[lo, other], original[hi, other])
        epsilon = min(1e-5, overlap / 2)
        solver.Add(q[lo] + original[lo, other + 2] >= q[hi] + epsilon)
        solver.Add(q[hi] + original[hi, other + 2] >= q[lo] + epsilon)
    objective = solver.Objective()

    def abs_cost(expr, weight):
        d = solver.NumVar(0., inf, "")
        solver.Add(d >= expr)
        solver.Add(d >= -expr)
        objective.SetCoefficient(d, float(weight))

    if ordered:
        # Inside a fixed center ordering, weighted L1 wirelength is linear.
        # Adjacent sorted center/pin inequalities suffice to retain all signs,
        # avoiding one auxiliary distance variable for every net and axis.
        centers = original[:, :2] + original[:, 2:] / 2
        for axis, pos in enumerate((X, Y)):
            events = [(float(centers[i, axis]), pos[i] + float(original[i, axis+2]/2), True)
                      for i in range(inst.block_count)]
            events += [(float(pin[axis]), float(pin[axis]), False) for pin in inst.pins_pos]
            events.sort(key=lambda event: event[0])
            for low, high in zip(events, events[1:]):
                if low[2] or high[2]:
                    solver.Add(low[1] <= high[1])
            gradient = np.zeros(inst.block_count)
            for i, j, weight in inst.b2b:
                i, j = int(i), int(j)
                sign = 1. if centers[i, axis] >= centers[j, axis] else -1.
                gradient[i] += weight * sign
                gradient[j] -= weight * sign
            for pin, block, weight in inst.p2b:
                pin, block = int(pin), int(block)
                sign = 1. if centers[block, axis] >= inst.pins_pos[pin, axis] else -1.
                gradient[block] += weight * sign
            for i in range(inst.block_count):
                objective.SetCoefficient(pos[i], float(gradient[i]))
    else:
        for i, j, weight in inst.b2b:
            i, j = int(i), int(j)
            for axis, pos in enumerate((X, Y)):
                abs_cost(pos[i] + original[i, axis + 2]/2 - pos[j] - original[j, axis + 2]/2, weight)
        for pin, block, weight in inst.p2b:
            pin, block = int(pin), int(block)
            for axis, pos in enumerate((X, Y)):
                abs_cost(pos[block] + original[block, axis + 2]/2 - inst.pins_pos[pin, axis], weight)
    objective.SetMinimization()
    status = solver.Solve()
    info = {"status": int(status), "before": before, "accepted": False,
            "contacts": len(contacts), "relations": len(rel), "ordered": bool(ordered),
            "variables": solver.NumVariables(), "constraints": solver.NumConstraints()}
    best = original
    if status in (solver.OPTIMAL, solver.FEASIBLE):
        candidate = original.copy()
        candidate[:, 0] = [v.solution_value() for v in X]
        candidate[:, 1] = [v.solution_value() for v in Y]
        candidate[inst.is_preplaced] = inst.target_positions[inst.is_preplaced]
        candidate = snap_contacts_preserving_anchors(inst, candidate, abut=contacts)
        if _valid(inst, candidate):
            after = physical_metrics(inst, candidate)
            info["candidate"] = after
            if certified_quality_improvement(after, before):
                best = candidate
                info["accepted"] = True
    info.update(after=physical_metrics(inst, best), seconds=time.perf_counter() - started)
    return best, info

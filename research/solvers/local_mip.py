"""Bounded topology repair from an input-only predicted placement.

Fixed shapes, exact input anchors, nonnegative positions and disjunctive non-overlap.
Only ambiguous nearby pairs get binary decisions; confident relations stay linear.
The function never reads labels, testcase IDs, files or reference metrics.
"""
from __future__ import annotations

import time
import numpy as np
from ortools.linear_solver import pywraplp

from trinity.floorplan.legalize.pack_relations import relations, restore, abut_tree
from trinity.floorplan.types import Placement
from solvers.trinity_adapter import _check_input_only, _valid


def repair_topology(inst, prediction, seconds=2.0, max_pairs=96, fallback=None):
    _check_input_only(inst)
    started = time.perf_counter()
    boxes = restore(inst, prediction)
    if fallback is not None:
        fallback = np.asarray(fallback, dtype=np.float64)
        if not _valid(inst, fallback):
            raise ValueError("MIP fallback must already be feasible")
        centers = boxes[:, :2] + boxes[:, 2:] / 2
        boxes[:, 2:] = fallback[:, 2:]
        boxes[:, :2] = centers - boxes[:, 2:] / 2
        boxes[inst.is_preplaced] = inst.target_positions[inst.is_preplaced]
    n = inst.block_count
    rel = relations(boxes, inst.is_preplaced)
    ambiguous = []
    for key, (axis, lo, hi) in rel.items():
        i, j = key
        if inst.is_preplaced[i] and inst.is_preplaced[j]:
            continue
        gaps = np.maximum(boxes[j, :2] - boxes[i, :2] - boxes[i, 2:],
                          boxes[i, :2] - boxes[j, :2] - boxes[j, 2:])
        overlap = gaps.max() < 0
        impossible_anchor = (inst.is_preplaced[hi] and
                             boxes[hi, axis] < boxes[lo, axis + 2] - 1e-8)
        close = gaps.max() < 0.08 * min(boxes[i, 2:].min(), boxes[j, 2:].min())
        changed = (fallback is not None and
                   fallback[lo, axis] + boxes[lo, axis + 2] > fallback[hi, axis] + 1e-7)
        if overlap or impossible_anchor or close or changed:
            priority = (-int(impossible_anchor), -int(changed), -int(overlap), float(gaps.max()))
            ambiguous.append((priority, key))
    ambiguous.sort()
    flexible = {key for _, key in ambiguous[:max_pairs]}
    if fallback is not None:
        fallback_rel = relations(fallback, inst.is_preplaced)
        for key, (axis, lo, hi) in list(rel.items()):
            if key not in flexible and fallback[lo, axis] + boxes[lo, axis + 2] > fallback[hi, axis] + 1e-7:
                rel[key] = fallback_rel[key]
    solver = pywraplp.Solver.CreateSolver("SCIP")
    if solver is None:
        return None, {"available": False}
    solver.SetTimeLimit(max(1, int(seconds * 1000)))
    solver.SetNumThreads(1)
    inf = solver.infinity()
    span = float(np.abs(boxes[:, :2]).max() + boxes[:, 2:].sum() + inst.s)
    M = 2 * span
    pos = [[], []]
    for axis in (0, 1):
        for i in range(n):
            at = float(inst.target_positions[i, axis])
            pos[axis].append(solver.NumVar(at if inst.is_preplaced[i] else 0,
                                          at if inst.is_preplaced[i] else span, ""))
    L, R, B, T = [solver.NumVar(0, span, name) for name in ("L", "R", "B", "T")]
    objective = solver.Objective()
    objective.SetMinimization()
    extent = (boxes[:, :2] + boxes[:, 2:]).max(0) - boxes[:, :2].min(0)
    objective.SetCoefficient(R, 1 / max(float(extent[0]), 1e-8))
    objective.SetCoefficient(L, -1 / max(float(extent[0]), 1e-8))
    objective.SetCoefficient(T, 1 / max(float(extent[1]), 1e-8))
    objective.SetCoefficient(B, -1 / max(float(extent[1]), 1e-8))
    hint_vars, hint_values = [], []
    if fallback is not None:
        for axis in (0, 1):
            hint_vars.extend(pos[axis])
            hint_values.extend(fallback[:, axis].tolist())

    def abs_cost(expression, coefficient):
        slack = solver.NumVar(0, inf, "")
        solver.Add(slack >= expression)
        solver.Add(slack >= -expression)
        objective.SetCoefficient(slack, coefficient)

    for i in range(n):
        solver.Add(L <= pos[0][i])
        solver.Add(R >= pos[0][i] + float(boxes[i, 2]))
        solver.Add(B <= pos[1][i])
        solver.Add(T >= pos[1][i] + float(boxes[i, 3]))
        for axis in (0, 1):
            abs_cost(pos[axis][i] - float(boxes[i, axis]), 3.0 / (n * inst.s))
    for key, (axis, lo, hi) in rel.items():
        if key not in flexible:
            solver.Add(pos[axis][lo] + float(boxes[lo, axis + 2]) <= pos[axis][hi])
            continue
        i, j = key
        choices = []
        for direction in (0, 1):
            for first, second in ((i, j), (j, i)):
                active = solver.BoolVar("")
                choices.append(active)
                if fallback is not None:
                    hint_vars.append(active)
                    hint_values.append(float(fallback[first, direction] + boxes[first, direction + 2]
                                             <= fallback[second, direction] + 1e-7))
                solver.Add(pos[direction][first] + float(boxes[first, direction + 2])
                           <= pos[direction][second] + M * (1 - active))
        solver.Add(sum(choices) >= 1)
    # Keep already-plausible boundary and group contacts as soft linear objectives.
    for i in np.nonzero(inst.boundary_code)[0]:
        code = int(inst.boundary_code[i])
        for bit, expression in ((1, pos[0][i] - L),
                                (2, pos[0][i] + float(boxes[i, 2]) - R),
                                (8, pos[1][i] - B),
                                (4, pos[1][i] + float(boxes[i, 3]) - T)):
            if code & bit:
                abs_cost(expression, 10 / inst.s)
    for axis, lo, hi in abut_tree(inst, boxes, rel, 1e-3):
        if (min(lo, hi), max(lo, hi)) in flexible:
            continue
        abs_cost(pos[axis][hi] - pos[axis][lo] - float(boxes[lo, axis + 2]), 10 / inst.s)
    if hint_vars:
        solver.SetHint(hint_vars, hint_values)
    status = solver.Solve()
    info = {"available": True, "status": int(status), "flexible_pairs": len(flexible),
            "seconds": time.perf_counter() - started}
    if status not in (solver.OPTIMAL, solver.FEASIBLE):
        return None, info
    result = boxes.copy()
    for axis in (0, 1):
        result[:, axis] = [x.solution_value() for x in pos[axis]]
    result[inst.is_preplaced] = inst.target_positions[inst.is_preplaced]
    info["valid"] = _valid(inst, result)
    return (result if info["valid"] else None), info


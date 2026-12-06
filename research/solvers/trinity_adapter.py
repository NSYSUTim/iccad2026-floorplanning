"""Input-only adapters around Trinity. Intel's evaluator is never modified.

Unlike the paper's evaluation pipeline, these solvers receive neither reference boxes
nor reference metrics. Candidate ranking uses an input-normalized SEARCH OBJECTIVE;
all reported competition scores come from Intel's original ContestEvaluator.
"""

from __future__ import annotations

import math
import json
import hashlib
import os
import time
from pathlib import Path

import numpy as np
import torch
from ortools.linear_solver import pywraplp

from iccad2026_evaluate import FloorplanOptimizer
from trinity.decode import z_to_xywh
from trinity.floorplan.geometry import bounding_box
from trinity.floorplan.legalize.pack_relations import relations, restore
from trinity.floorplan.legalize.scale_pack import scale_pack_legalize, last_info
from trinity.floorplan.scoring.cost import hpwl_fast
from trinity.floorplan.scoring.feasibility import check_feasibility
from trinity.floorplan.scoring.soft import check_soft
from trinity.floorplan.types import FloorplanInstance, Placement
from trinity.sampling.refine_case import build_refine_case
from trinity.sampling.refine_closed import ClosedFormRefiner
from solvers.relation_reduction import reduce_relations


def _numpy(value):
    if isinstance(value, torch.Tensor):
        value = value.detach().cpu().numpy()
    return np.asarray(value, dtype=np.float64).copy()


def input_instance(block_count, area_targets, b2b, p2b, pins, constraints, targets=None):
    """Copy ONLY allowed input fields, explicitly mask all unknown geometry."""
    n = int(block_count)
    area = _numpy(area_targets).reshape(-1)[:n]
    flags = _numpy(constraints)[:n, :5]
    target = np.full((n, 4), -1.0)
    if targets is not None:
        supplied = _numpy(targets)[:n]
        preplaced = flags[:, 1] != 0
        fixed = (flags[:, 0] != 0) & ~preplaced
        target[preplaced] = supplied[preplaced]
        target[fixed, 2:] = supplied[fixed, 2:]
    required = (flags[:, 0] != 0) | (flags[:, 1] != 0)
    if np.any(target[required, 2:] <= 0):
        raise ValueError("Fixed/preplaced blocks require their known input dimensions")
    if np.any(target[flags[:, 1] != 0, :2] < 0):
        raise ValueError("Preplaced blocks require their known nonnegative input locations")
    if len(area) != n or flags.shape != (n, 5) or np.any(area <= 0):
        raise ValueError("Invalid block count, area targets or constraint shape")

    def edges(raw):
        e = _numpy(raw).reshape(-1, 3)
        return e[e[:, 0] >= 0]

    pin_array = _numpy(pins).reshape(-1, 2)
    while len(pin_array) and np.all(pin_array[-1] == -1):
        pin_array = pin_array[:-1]
    instance = FloorplanInstance(n, area, flags, edges(b2b), edges(p2b), pin_array, target)
    instance.minimum_coordinate = 0.0
    if os.environ.get("FLOORPLAN_REDUCE_RELATIONS", "0") != "0":
        instance.relation_reducer = reduce_relations
    return instance


def _check_input_only(inst):
    if inst.gt_positions is not None or inst.metrics is not None or inst.test_id is not None:
        raise ValueError("Inference must not receive reference geometry, metrics or testcase IDs")


def _valid(inst, boxes):
    return (np.asarray(boxes).shape == (inst.block_count, 4)
            and np.isfinite(boxes).all()
            and np.all(boxes[:, 2:] > 0)
            and np.all(boxes[:, :2] >= -1e-9)
            and check_feasibility(Placement(boxes, inst)).is_feasible())


def search_objective(inst, boxes):
    """An optimizer objective, NOT the official benchmark score (no GT baselines)."""
    _check_input_only(inst)
    if not _valid(inst, boxes):
        return math.inf
    p = Placement(boxes, inst)
    x0, y0, x1, y1 = bounding_box(boxes)
    effective_area = float(np.sum(np.where(inst.is_soft, inst.area_targets,
                                          inst.target_positions[:, 2] * inst.target_positions[:, 3])))
    if not hasattr(inst, "_search_wire_bound"):
        inst._search_wire_bound = wire_lower_bound(inst)
    wire_scale = max(inst._search_wire_bound, 1e-9)
    geometry = (max(0.0, (x1 - x0) * (y1 - y0) / effective_area - 1)
                + max(0.0, hpwl_fast(p) / wire_scale - 1))
    return (1.0 + 0.5 * geometry) * math.exp(2.0 * check_soft(p).v_rel)


def wire_lower_bound(inst):
    """LP relaxation: weighted Manhattan centers, terminals and immutable anchors.

    It ignores non-overlap, so its optimum is an input-derived lower bound, not a
    reference answer. Used only to normalize the solver's internal search objective.
    """
    total = 0.0
    for axis in (0, 1):
        solver = pywraplp.Solver.CreateSolver("GLOP")
        solver.SetTimeLimit(1000)
        inf = solver.infinity()
        pos = []
        for i in range(inst.block_count):
            if inst.is_preplaced[i]:
                anchor = float(inst.target_positions[i, axis] + inst.target_positions[i, axis + 2] / 2)
                pos.append(solver.NumVar(anchor, anchor, ""))
            else:
                lower = float(inst.target_positions[i, axis + 2] / 2) if inst.is_fixed[i] else 0.0
                pos.append(solver.NumVar(lower, inf, ""))
        obj = solver.Objective()
        for i, j, weight in inst.b2b:
            delta = pos[int(i)] - pos[int(j)]
            dist = solver.NumVar(0, inf, "")
            solver.Add(dist >= delta)
            solver.Add(dist >= -delta)
            obj.SetCoefficient(dist, float(weight))
        for pin, block, weight in inst.p2b:
            delta = pos[int(block)] - float(inst.pins_pos[int(pin), axis])
            dist = solver.NumVar(0, inf, "")
            solver.Add(dist >= delta)
            solver.Add(dist >= -delta)
            obj.SetCoefficient(dist, float(weight))
        obj.SetMinimization()
        if solver.Solve() != solver.OPTIMAL:
            # A weaker, closed-form lower bound from terminal-to-block nets alone.
            for block in range(inst.block_count):
                edges = inst.p2b[inst.p2b[:, 1] == block]
                if not len(edges):
                    continue
                values = inst.pins_pos[edges[:, 0].astype(int), axis]
                weights = edges[:, 2]
                order = np.argsort(values)
                median = values[order[np.searchsorted(np.cumsum(weights[order]), weights.sum() / 2)]]
                if inst.is_preplaced[block]:
                    median = inst.target_positions[block, axis] + inst.target_positions[block, axis + 2] / 2
                total += float((weights * np.abs(values - median)).sum())
        else:
            total += obj.Value()
    return max(total, 1e-9)


def shelf_fallback(inst):
    """Deterministic feasible backup: keep anchors, put free rows above all anchors."""
    boxes = np.zeros((inst.block_count, 4))
    boxes[:, 2:] = np.sqrt(inst.area_targets)[:, None]
    boxes = restore(inst, boxes)
    pinned = inst.is_preplaced
    y = max(0.0, float(np.max(boxes[pinned, 1] + boxes[pinned, 3])) if pinned.any() else 0.0)
    row_width = max(inst.s, float(boxes[:, 2].max()))
    x, row_height = 0.0, 0.0
    for i in np.nonzero(~pinned)[0]:
        w, h = boxes[i, 2:]
        if x > 0 and x + w > row_width:
            x, y, row_height = 0.0, y + row_height, 0.0
        boxes[i, :2] = (x, y)
        x += w
        row_height = max(row_height, h)
    return boxes


def nonnegative_repack(inst, boxes, repair_topology=False):
    """Keep the legalized topology but enforce physical nonnegative coordinates."""
    if np.min(boxes[:, :2]) >= 0:
        return boxes
    if not inst.is_preplaced.any():
        out = boxes.copy()
        out[:, :2] -= np.minimum(out[:, :2].min(axis=0), 0)
        return out
    solver = pywraplp.Solver.CreateSolver("GLOP")
    solver.SetTimeLimit(1000)
    inf = solver.infinity()
    coords = [[], []]
    for axis in (0, 1):
        for i in range(inst.block_count):
            fixed = inst.target_positions[i, axis]
            v = solver.NumVar(float(fixed) if inst.is_preplaced[i] else 0,
                              float(fixed) if inst.is_preplaced[i] else inf, "")
            coords[axis].append(v)
            d = solver.NumVar(0, inf, "")
            solver.Add(d >= v - float(boxes[i, axis]))
            solver.Add(d >= float(boxes[i, axis]) - v)
            solver.Objective().SetCoefficient(d, 1)
    rel = relations(boxes, inst.is_preplaced)
    if repair_topology:
        from solvers.topology_repair import repair_relations
        rel = repair_anchor_relations(inst, boxes, rel)
        rel, _ = repair_relations(inst, boxes, rel, trust=1., max_states=256, max_depth=12, seconds=1.)
        rel = reduce_relations(rel, inst.block_count)
    for axis, lo, hi in rel.values():
        solver.Add(coords[axis][lo] + float(boxes[lo, axis + 2]) <= coords[axis][hi])
    solver.Objective().SetMinimization()
    if solver.Solve() not in (solver.OPTIMAL, solver.FEASIBLE):
        return shelf_fallback(inst)
    out = boxes.copy()
    for axis in (0, 1):
        out[:, axis] = [max(0.0, x.solution_value()) for x in coords[axis]]
    return out


def repair_anchor_relations(inst, reference, rel):
    """Replace a separation requiring a free block to fit outside x/y >= 0.

    For each affected anchor/free pair choose the feasible axis/order needing the
    least movement from the prediction. This is local geometry, not case tuning.
    """
    output = dict(rel)
    for key, (axis, lo, hi) in rel.items():
        if inst.is_preplaced[lo] == inst.is_preplaced[hi]:
            continue
        pinned, free = (lo, hi) if inst.is_preplaced[lo] else (hi, lo)
        if lo != free or reference[pinned, axis] >= reference[free, axis + 2] - 1e-9:
            continue
        choices = []
        for direction in (0, 1):
            anchor_pos = reference[pinned, direction]
            free_pos = reference[free, direction]
            anchor_size = reference[pinned, direction + 2]
            free_size = reference[free, direction + 2]
            after = anchor_pos + anchor_size
            choices.append((max(0.0, after - free_pos), (direction, pinned, free)))
            if anchor_pos >= free_size:
                before = anchor_pos - free_size
                choices.append((max(0.0, free_pos - before) + max(0.0, -free_pos),
                                (direction, free, pinned)))
        output[key] = min(choices, key=lambda x: x[0])[1]
    return output


def graph_initialization(inst):
    """Quadratic netlist placement using fixed terminals and preplaced block centers."""
    n = inst.block_count
    weights = np.zeros((n, n))
    for i, j, w in inst.b2b:
        i, j = int(i), int(j)
        if i < n and j < n:
            weights[i, j] += w
            weights[j, i] += w
    system = np.diag(weights.sum(1)) - weights
    rhs = np.zeros((n, 2))
    for pin, block, w in inst.p2b:
        block, pin = int(block), int(pin)
        system[block, block] += w
        rhs[block] += w * inst.pins_pos[pin]
    center = inst.pins_pos.mean(0) if len(inst.pins_pos) else np.array([inst.s / 2] * 2)
    regularizer = max(float(np.trace(system)) / max(n, 1) * 1e-4, 1e-5)
    system += regularizer * np.eye(n)
    rhs += regularizer * center
    for i in np.nonzero(inst.is_preplaced)[0]:
        system[i] = 0
        system[i, i] = 1
        rhs[i] = inst.target_positions[i, :2] + inst.target_positions[i, 2:] / 2
    centers = np.linalg.solve(system, rhs)
    dimensions = np.repeat(np.sqrt(inst.area_targets)[:, None], 2, axis=1)
    return restore(inst, np.column_stack((centers - dimensions / 2, dimensions)))


class TrinityPriorOptimizer(FloorplanOptimizer):
    """Non-learned graph initialization + author's closed-form refiner + legalizer."""

    def __init__(self, verbose=False):
        super().__init__(verbose)
        self.samples = int(os.environ.get("FLOORPLAN_SAMPLES", "1"))
        self.steps = int(os.environ.get("FLOORPLAN_REFINE_STEPS", "100"))
        self.device = "cuda" if torch.cuda.is_available() else "cpu"
        self.refiner = ClosedFormRefiner(steps=self.steps, compile_loop=False)
        self.last_profile = {}
        self.calls = 0
        self.reshape = os.environ.get("FLOORPLAN_RESHAPE", "1") != "0"
        self.anchor_repair = os.environ.get("FLOORPLAN_ANCHOR_REPAIR", "1") != "0"

    def initial_latents(self, inst):
        initial = graph_initialization(inst)
        centers = (initial[:, :2] + initial[:, 2:] / 2) / inst.s
        z = np.column_stack((centers, np.log(initial[:, 2] / initial[:, 3])))
        batch = np.repeat(z[None], self.samples, axis=0)
        if self.samples > 1:
            batch[1:, :, :2] += inst._rng.normal(0, 0.05, batch[1:, :, :2].shape)
        return torch.as_tensor(batch, dtype=torch.float32, device=self.device)

    def generate_raw(self, inst):
        """Input-only generation shared by sequential and direct repair pipelines."""
        _check_input_only(inst)
        with torch.no_grad():
            # Reproducible per input, independent of evaluation ordering. No lookup
            # table, reference data, testcase ID or generator seed is involved.
            fingerprint = hashlib.blake2b(digest_size=8)
            fingerprint.update(os.environ.get("FLOORPLAN_SEED", "20261206").encode())
            for array in (inst.area_targets, inst.constraints, inst.b2b, inst.p2b,
                          inst.pins_pos, inst.target_positions):
                fingerprint.update(np.asarray(array.shape, dtype=np.int64).tobytes())
                fingerprint.update(array.tobytes())
            case_seed = int.from_bytes(fingerprint.digest(), "little") % (2**31)
            inst._rng = np.random.default_rng(case_seed)
            devices = [torch.cuda.current_device()] if self.device == "cuda" else []
            with torch.random.fork_rng(devices=devices):
                torch.manual_seed(case_seed)
                z = self.initial_latents(inst)
            generated = time.perf_counter()
            case = build_refine_case([inst], self.samples, self.device)
            # These are optimizer scales computed from inputs, never label metrics.
            case.area_base[:] = float(inst.area_targets.sum())
            case.hpwl_base[:] = inst.s * max(float(inst.b2b[:, 2].sum() + inst.p2b[:, 2].sum()), 1)
            z = self.refiner.refine(z, case)
            area = torch.as_tensor(inst.area_targets, dtype=torch.float32, device=self.device)
            scale = torch.full((self.samples,), inst.s, device=self.device)
            raw = z_to_xywh(z, area[None].expand(self.samples, -1), scale).cpu().numpy()
        return raw, generated, case_seed

    def solve(self, block_count, area_targets, b2b_connectivity, p2b_connectivity,
              pins_pos, constraints, target_positions=None):
        started = time.perf_counter()
        cpu_started = time.process_time()
        inst = input_instance(block_count, area_targets, b2b_connectivity,
                              p2b_connectivity, pins_pos, constraints, target_positions)
        raw, generated, case_seed = self.generate_raw(inst)
        # Retain only this call's allowed-input state for optional downstream repair.
        self.last_instance = inst
        self.last_raw_candidates = raw
        refined = time.perf_counter()
        candidates = []
        legalization_info = []
        repairs = 0
        for boxes in raw:
            out = scale_pack_legalize(Placement(boxes.astype(np.float64), inst),
                                      reshape=self.reshape,
                                      acceptance_objective=search_objective,
                                      relation_transform=repair_anchor_relations if self.anchor_repair else None).xywh
            legalization_info.append(last_info())
            repairs += int(np.min(out[:, :2]) < 0)
            candidates.append(nonnegative_repack(inst, out))
        candidates.append(shelf_fallback(inst))
        best = min(candidates, key=lambda boxes: search_objective(inst, boxes))
        if not _valid(inst, best):
            raise RuntimeError("No feasible candidate; input anchors may be inconsistent")
        elapsed = time.perf_counter()
        self.last_profile = {"initialize_seconds": generated - started,
                             "refine_seconds": refined - generated,
                             "legalize_seconds": elapsed - refined,
                             "nonnegative_repairs": repairs,
                             "used_shelf_fallback": best is candidates[-1],
                             "block_count": inst.block_count,
                             "legalizer": legalization_info,
                             "candidate_objectives": [value if math.isfinite(value) else None
                                                      for value in (search_objective(inst, c) for c in candidates)],
                             "raw_min_coordinate": float(raw[:, :, :2].min())}
        self.last_profile["process_cpu_seconds"] = time.process_time() - cpu_started
        self.last_profile["case_seed"] = case_seed
        self.last_profile["reshape_enabled"] = self.reshape
        self.last_profile["anchor_repair_enabled"] = self.anchor_repair
        self.last_profile["input_wire_lower_bound"] = inst._search_wire_bound
        self.calls += 1
        profile_path = os.environ.get("FLOORPLAN_PROFILE_PATH")
        if profile_path:
            with Path(profile_path).open("a", encoding="utf-8") as stream:
                stream.write(json.dumps(self.last_profile) + "\n")
        stages_dir = os.environ.get("FLOORPLAN_STAGES_DIR")
        if stages_dir:
            stage_path = Path(stages_dir)
            stage_path.mkdir(parents=True, exist_ok=True)
            np.savez_compressed(stage_path / f"case_{self.calls:04d}_n{inst.block_count}.npz",
                                raw=raw, candidates=np.stack(candidates), selected=best,
                                target_positions=inst.target_positions, constraints=inst.constraints,
                                area_targets=inst.area_targets)
        return Placement(best, inst).to_tuples()


class TrinityModelOptimizer(TrinityPriorOptimizer):
    """Released model + input-only refinement/legalization/selection."""

    def __init__(self, verbose=False):
        super().__init__(verbose)
        from trinity.hub import load_model

        path = Path(os.environ.get("FLOORPLAN_MODEL_DIR", "models/Trinity/d192"))
        if not (path / "model.safetensors").is_file():
            raise FileNotFoundError(f"Download the author release first: {path}")
        self.model = load_model(path, device=self.device)
        self.placer = self.model.placer(samples=self.samples, refiner=None,
                                        num_steps=int(os.environ.get("FLOORPLAN_SAMPLING_STEPS", "8")),
                                        legalize_workers=0)

    def initial_latents(self, inst):
        _check_input_only(inst)
        ctx = self.placer.build_group_ctx([inst])
        return self.placer.sample_latents(ctx)


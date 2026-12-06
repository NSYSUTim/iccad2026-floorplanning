"""Optional numerical-contact canonicalization; frozen C is unchanged.

Dyadic coordinates add exactly in binary arithmetic. Candidates still need
strict geometric non-overlap, all original hard constraints, unchanged anchors,
and a reference-free non-worsening quality certificate. This is a numerical
postprocessor, not a new topology search or a claim of exact area equality.
"""
import math
import time

import numpy as np

from solvers.quality_bound import certified_quality_improvement
from solvers.trinity_adapter import _check_input_only, _valid
from solvers.trinity_joint import physical_metrics
from trinity.floorplan.geometry import overlapping_pairs


def canonicalize_contacts(inst, incumbent):
    _check_input_only(inst)
    best = np.asarray(incumbent, dtype=np.float64).copy()
    if not _valid(inst, best):
        raise ValueError('A hard-feasible incumbent is required')
    started = time.perf_counter()
    baseline = best_metrics = physical_metrics(inst, best)
    history = []
    # Fixed accuracy levels, declared before evaluating this prototype.
    # Relative grid resolution is below roughly four parts per million.
    exponent = math.floor(math.log2(inst.s))
    for bits in (18, 22, 26):
        quantum = math.ldexp(1., exponent-bits)
        candidate = np.rint(np.asarray(incumbent)/quantum)*quantum
        locked = ~inst.is_soft
        candidate[locked, 2:] = inst.target_positions[locked, 2:]
        candidate[inst.is_preplaced] = inst.target_positions[inst.is_preplaced]
        strict_overlap = bool(overlapping_pairs(candidate, eps=0.))
        valid = bool(not strict_overlap and _valid(inst, candidate))
        record = {'bits': bits, 'quantum': quantum, 'strict_overlap': strict_overlap, 'hard_valid': valid,
                  'accepted': False}
        if valid:
            metrics = physical_metrics(inst, candidate)
            if certified_quality_improvement(metrics, best_metrics):
                best, best_metrics = candidate, metrics
                record['accepted'] = True
            record['metrics'] = metrics
        history.append(record)
    return best, {'baseline_metrics': baseline, 'selected_metrics': best_metrics,
                  'history': history, 'seconds': time.perf_counter()-started,
                  'scope': 'Original hard area tolerance retained; no exact-area-equality or runtime-score guarantee'}

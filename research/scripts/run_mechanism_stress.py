"""Constructed feasible stress cases, independent of FloorSet layouts.

Source witnesses are used only to validate cases and for offline quality ratios.
These are targeted development diagnostics, not unseen distribution estimates.
"""
import argparse
import hashlib
import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT/'vendor/FloorSet/iccad2026contest'), str(ROOT/'vendor/Trinity/src')]
sys.path.append(str(ROOT/'tmp/research/related_site'))


def fixtures():
    import numpy as np
    import torch

    declarations = [
        ('regular_25', 5, 1., 'normal', .12, False),
        ('small_units_25', 5, .001, 'normal', .12, False),
        ('large_units_25', 5, 1000., 'normal', .12, False),
        ('empty_nets_25', 5, 1., 'empty', .12, False),
        ('disconnected_25', 5, 1., 'disconnected', .12, False),
        ('dominant_net_25', 5, 1., 'dominant', .12, False),
        ('fixed_all_25', 5, 1., 'normal', 0., False),
        ('preplaced_all_25', 5, 1., 'normal', 1., False),
        ('dense_anchors_100', 10, 1., 'normal', .7, False),
        ('extreme_aspect_25', 5, 1., 'normal', .12, True),
        ('large_group_100', 10, 1., 'normal', .12, False),
        ('permuted_regular_25', 5, 1., 'normal', .12, False),
    ]
    for name, side, scale, net_mode, anchors, aspect in declarations:
        n = side*side
        rng = np.random.default_rng(930071)
        widths = np.full(side, 20., dtype=float)
        heights = np.full(side, 20., dtype=float)
        if aspect: widths[-1] = 20000.
        xs, ys = np.r_[0., np.cumsum(widths)], np.r_[0., np.cumsum(heights)]
        source = np.array([[xs[j], ys[i], widths[j], heights[i]] for i in range(side) for j in range(side)], dtype=float)*scale
        flags = np.zeros((n, 5), dtype=np.float32)
        order = rng.permutation(n)
        flags[order[:round(n*anchors)], 1] = 1
        flags[order[round(n*anchors):round(n*anchors)+max(1, n//10)], 0] = 1
        if name.startswith('fixed_all'):
            flags[:, 0] = 1
        # Each column has identical source shapes, including the extreme case.
        for j in range(side): flags[j::side, 2] = j+1
        for i in range(side): flags[i*side:(i+1)*side, 3] = i+1
        if name.startswith('large_group'): flags[:, 3] = 1
        for i in range(side):
            for j in range(side):
                flags[i*side+j, 4] = (1 if j == 0 else 0)+(2 if j == side-1 else 0)+(8 if i == 0 else 0)+(4 if i == side-1 else 0)
        edges = []
        for i in range(side):
            for j in range(side):
                u = i*side+j
                if j+1 < side: edges.append((u, u+1, 1.))
                if i+1 < side and net_mode != 'disconnected': edges.append((u, u+side, 1.))
        b2b = np.array(edges, dtype=float).reshape(-1, 3)
        pins = np.array([[0, ys[-1]/2], [xs[-1], ys[-1]/2]], dtype=float)*scale
        p2b = np.array([[0, 0, 1.], [1, n-1, 1.]], dtype=float)
        if net_mode in ('empty', 'disconnected'):
            pins, p2b = np.empty((0, 2)), np.empty((0, 3))
        if net_mode == 'empty': b2b = np.empty((0, 3))
        if net_mode == 'dominant': b2b[0, 2] = 1e6
        if name.startswith('permuted'):
            permutation = np.random.default_rng(930072).permutation(n)
            inverse = np.argsort(permutation)
            source, flags = source[permutation], flags[permutation]
            b2b[:, :2] = inverse[b2b[:, :2].astype(int)]
            p2b[:, 1] = inverse[p2b[:, 1].astype(int)]
        # Quantize the witness to the actual float32 input geometry first.
        source = source.astype(np.float32).astype(float)
        target = np.full((n, 4), -1.)
        pre = flags[:, 1] != 0
        fixed = (flags[:, 0] != 0) & ~pre
        target[pre] = source[pre]
        target[fixed, 2:] = source[fixed, 2:]
        tensor = lambda x: torch.as_tensor(x, dtype=torch.float32)
        values = (n, tensor(np.prod(source[:, 2:], axis=1)), tensor(b2b), tensor(p2b), tensor(pins), tensor(flags), tensor(target))
        yield name, values, source, {'side': side, 'scale': scale, 'net_mode': net_mode, 'anchor_fraction': anchors,
                                   'extreme_aspect': aspect, 'generator_seed': 930071}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--method', choices=['C', 'Astra4'], required=True)
    parser.add_argument('--name', default='mechanism_stress')
    args = parser.parse_args()
    from scripts.fair_configurations import COMMON
    os.environ.update(COMMON)
    os.environ.update(FLOORPLAN_MODEL_DIR=str(ROOT/'models/Trinity/d192'), FLOORPLAN_SEED='20261207',
        FLOORSET_STARTS='4', HF_HUB_OFFLINE='1', HF_HOME=str(ROOT/'.cache/huggingface'),
        NUMBA_CACHE_DIR=str(ROOT/'.cache/mechanism-numba'))
    import numpy as np
    import torch
    from dataclasses import asdict
    from iccad2026_evaluate import ContestEvaluator, evaluate_solution
    from threadpoolctl import threadpool_limits
    torch.set_num_threads(1)
    torch.set_num_interop_threads(1)
    limits = threadpool_limits(limits=1)
    destination = ROOT/'results'/args.name
    destination.mkdir(parents=True, exist_ok=True)
    output = destination/(args.method+'.jsonl')
    if output.exists(): raise FileExistsError(output)
    entry = 'solvers/joint_exact.py' if args.method == 'C' else 'tmp/research/public_baselines/astra/input_only_optimizer.py'
    optimizer = ContestEvaluator(verbose=False)._load_optimizer(str(ROOT/entry))
    for name, values, witness, declaration in fixtures():
        n, area, b2b, p2b, pins, flags, target = values
        original = [v.clone() for v in values[1:]]
        witness_metrics = evaluate_solution({'positions': witness.tolist(), 'runtime': 0.}, {},
                                           flags, b2b, p2b, pins, area, target)
        assert witness_metrics.is_feasible and witness_metrics.violations_relative == 0, (name, asdict(witness_metrics))
        baseline = {'hpwl_baseline': witness_metrics.hpwl_total, 'area_baseline': witness_metrics.bbox_area}
        if hasattr(optimizer, 'calls'): optimizer.calls = 0
        np.random.seed(20261207)
        torch.manual_seed(20261207)
        started = time.perf_counter()
        row = {'case': name, 'method': args.method, 'block_count': n, 'declaration': declaration,
            'source_witness': witness.tolist(), 'witness_metrics': asdict(witness_metrics),
            'inputs': [n]+[v.tolist() for v in values[1:]], 'baseline_kind': 'Constructed feasible witness; not optimal and not contest reference'}
        try:
            positions = optimizer.solve(*values)
            elapsed = time.perf_counter()-started
            m = evaluate_solution({'positions': positions, 'runtime': elapsed}, baseline,
                                  flags, b2b, p2b, pins, area, target)
            boxes = np.asarray(positions)
            row.update(positions=positions, metrics=asdict(m), seconds=elapsed, error=None,
                finite_nonnegative=bool(np.isfinite(boxes).all() and (boxes[:, :2] >= -1e-9).all()),
                hpwl_ratio_to_witness=m.hpwl_total/max(witness_metrics.hpwl_total, 1e-12),
                area_ratio_to_witness=m.bbox_area/witness_metrics.bbox_area)
        except Exception as e:
            row.update(error=repr(e), seconds=time.perf_counter()-started)
        row['input_unchanged'] = all(torch.equal(a, b) for a, b in zip(values[1:], original))
        row['source_sha256'] = hashlib.sha256((ROOT/entry).read_bytes()).hexdigest()
        with output.open('a', encoding='utf-8') as stream: stream.write(json.dumps(row)+'\n')
        print(json.dumps({'case': name, 'method': args.method, 'hard_feasible': row.get('metrics', {}).get('is_feasible'),
                          'V': row.get('metrics', {}).get('violations_relative'), 'error': row['error']}), flush=True)
    limits.restore_original_limits()


if __name__ == '__main__': main()

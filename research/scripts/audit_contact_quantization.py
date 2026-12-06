"""Paired offline validation of optional numerical-contact postprocessing.

Frozen C/Astra outputs are retained, never rerun or replaced. No full-solver
timing claim is made by adding separately measured replay overhead.
"""
import hashlib
import argparse
import json
import math
import os
import statistics as st
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT/'vendor/FloorSet/iccad2026contest'), str(ROOT/'vendor/Trinity/src')]
os.environ.update(OMP_NUM_THREADS='1', OPENBLAS_NUM_THREADS='1', FLOORPLAN_SOLVER_THREADS='1')


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--output', default='results/contact_canonicalization')
    args = parser.parse_args()
    import numpy as np
    import torch
    from iccad2026_evaluate import ContestEvaluator, evaluate_solution, compute_cost, compute_total_score
    from solvers.trinity_adapter import input_instance
    from solvers.contact_quantization import canonicalize_contacts
    from trinity.floorplan.geometry import overlapping_pairs

    torch.set_num_threads(1)
    output = (ROOT/args.output).resolve()
    assert output.is_relative_to(ROOT.resolve())
    output.mkdir(parents=True, exist_ok=False)
    analysis = json.loads((ROOT/'results/fair_comparison/analysis.json').read_text())
    evaluator = ContestEvaluator(str(ROOT/'data'), verbose=False)
    evaluator._load_dataset()
    prepared = {}
    for idx in range(100):
        area, b2b, p2b, pins, flags = evaluator.dataset[idx]['input']
        n = int((area != -1).sum().item())
        baseline, target = evaluator._extract_baseline(idx, evaluator.dataset[idx]['label'], b2b, p2b, pins, n)
        masked = torch.full((n, 4), -1.)
        for i in range(n):
            if flags[i, 1] != 0: masked[i] = torch.tensor(target[i])
            elif flags[i, 0] != 0: masked[i, 2:] = torch.tensor(target[i][2:])
        inst = input_instance(n, area, b2b, p2b, pins, flags, masked)
        prepared[idx] = (inst, baseline, target, area, b2b, p2b, pins, flags)
    summaries, cache = [], {}
    for p in analysis['points']:
        if p['method'] not in ('ours_C', 'astra_starts4'): continue
        for repeat, path in enumerate(p['run_directories']):
            previous = [json.loads(line) for line in (ROOT/path/'cases.jsonl').read_text().splitlines()]
            rows = []
            for r in previous:
                inst, baseline, target, area, b2b, p2b, pins, flags = prepared[r['test_id']]
                key = (r['test_id'], hashlib.sha256(json.dumps(r['positions']).encode()).hexdigest())
                reused = key in cache
                if not reused:
                    selected, info = canonicalize_contacts(inst, r['positions'])
                    m = evaluate_solution({'positions': selected.tolist(), 'runtime': 1.}, baseline,
                        flags, b2b, p2b, pins, area, target)
                    cost = compute_cost(m.hpwl_gap, m.area_gap, m.violations_relative, 1., m.is_feasible)
                    assert m.is_feasible and np.isfinite(selected).all() and (selected[:, :2] >= -1e-9).all()
                    assert cost <= r['cost']+1e-12
                    changed = not np.array_equal(selected, np.asarray(r['positions']))
                    if changed: assert not overlapping_pairs(selected, eps=0.)
                    cache[key] = {'positions': selected.tolist(), 'cost': cost, 'before_cost': r['cost'],
                        'block_count': r['block_count'], 'test_id': r['test_id'], 'changed': changed,
                        'before_V': r['violations_relative'], 'after_V': m.violations_relative, 'info': info}
                rows.append({**cache[key], 'cache_reused': reused})
            name = f"{p['method']}_r{repeat}"
            (output/(name+'.jsonl')).write_text(''.join(json.dumps(r)+'\n' for r in rows))
            score = compute_total_score([r['cost'] for r in rows], [r['block_count'] for r in rows])
            deltas = [r['cost']-r['before_cost'] for r in rows]
            summaries.append({'method': p['method'], 'repeat': repeat, 'before_score': compute_total_score([r['before_cost'] for r in rows], [r['block_count'] for r in rows]),
                'after_score': score, 'better': sum(v < -1e-9 for v in deltas), 'tie': sum(abs(v) <= 1e-9 for v in deltas),
                'worse': sum(v > 1e-9 for v in deltas), 'changed_geometries': sum(r['changed'] for r in rows),
                'all_hard_feasible_nonnegative': True,
                'unique_replay_seconds': sum(r['info']['seconds'] for r in rows if not r['cache_reused'])})
            print(json.dumps(summaries[-1]), flush=True)
    stress = []
    for method in ('C', 'Astra4'):
        for line in (ROOT/'results/mechanism_stress'/(method+'.jsonl')).read_text().splitlines():
            r = json.loads(line)
            if r['error']:
                stress.append({'method': method, 'case': r['case'], 'upstream_error': r['error']}); continue
            raw = r['inputs']
            values = [raw[0]] + [torch.tensor(v, dtype=torch.float32) for v in raw[1:]]
            # Empty list tensor shapes need the declared interface shape.
            values[2] = values[2].reshape(-1, 3); values[3] = values[3].reshape(-1, 3); values[4] = values[4].reshape(-1, 2)
            inst = input_instance(*values)
            selected, info = canonicalize_contacts(inst, r['positions'])
            m = evaluate_solution({'positions': selected.tolist(), 'runtime': 1.}, {},
                                  values[5], values[2], values[3], values[4], values[1], values[6])
            stress.append({'method': method, 'case': r['case'], 'before_V': r['metrics']['violations_relative'],
                'after_V': m.violations_relative, 'hard_feasible': m.is_feasible, 'positions': selected.tolist(), 'info': info})
    report = {'protocol': 'bits=(18,22,26), dyadic quantum from input scale, strict no-overlap candidate guard; original immutable geometry restored; reference-free sufficient quality acceptance.',
        'source_sha256': hashlib.sha256((ROOT/'solvers/contact_quantization.py').read_bytes()).hexdigest(),
        'scope': 'Post-freeze exploratory paired quality replay, not part of the 33-run timing table, not unseen-data generalization. Frozen optimizer.py and C unchanged.',
        'public_runs': summaries, 'stress': stress, 'unique_public_geometries': len(cache)}
    (output/'audit.json').write_text(json.dumps(report, indent=2))
    lines = ['# 數值接觸修補原型的配對驗證','',
        '壓力測試發現近乎相接仍被判群組斷開。新增可選的二進位格點幾何整理：三個固定精度，保留固定形狀與預放輸入，只接受嚴格無正面積重疊、符合原始硬限制及不依參考值的品質充分條件的候選。',
        '候選使用官方 ±1% 面積容忍，並非每塊面積數學上完全相等。這是數值後處理，沒有搜尋新拓撲，也未主張學術新穎性。','',
        '| 起點／輪次 | 原成本 | 整理後成本 | 改善／相同／退步 |', '| --- | ---: | ---: | ---: |']
    for r in summaries:
        lines.append(f"| {r['method']} / {r['repeat']+1} | {r['before_score']:.9f} | {r['after_score']:.9f} | {r['better']}/{r['tie']}/{r['worse']} |")
    lines += ['', '以上在保存的同一份布局上配對重放，沒有重跑神經模型或 Astra。修補額外時間另存，不能與原執行時間相加冒充完整公平時間量測。凍結 C 與固定入口維持不變；採用新預設前仍需端到端重新量測。', '',
        '[完整紀錄與合成案例](audit.json)']
    (output/'REPORT.md').write_text('\n'.join(lines)+'\n', encoding='utf-8')


if __name__ == '__main__': main()

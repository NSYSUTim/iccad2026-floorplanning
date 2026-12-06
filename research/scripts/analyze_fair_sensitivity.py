"""Offline score counterfactuals and constraint audits of all accepted runs.

No optimizer is called. Reference metrics are used only by this analysis.
"""
import hashlib
import json
import math
import os
import statistics as st
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'results/fair_comparison'
sys.path[:0] = [str(ROOT), str(ROOT / 'vendor/FloorSet/iccad2026contest')]
os.environ['MPLCONFIGDIR'] = str(ROOT / '.cache/matplotlib')


def main():
    import numpy as np
    import torch
    from iccad2026_evaluate import ContestEvaluator, evaluate_solution, compute_cost

    torch.set_num_threads(1)
    analysis = json.loads((OUT / 'analysis.json').read_text(encoding='utf-8'))
    assert analysis['completed_runs'] == 33
    evaluator = ContestEvaluator(str(ROOT / 'data'), verbose=False)
    evaluator._load_dataset()
    prepared, profile = {}, []
    for idx in range(100):
        sample = evaluator.dataset[idx]
        area, b2b, p2b, pins, flags = sample['input']
        n = int((area != -1).sum().item())
        baseline, target = evaluator._extract_baseline(idx, sample['label'], b2b, p2b, pins, n)
        prepared[idx] = (baseline, target, area, b2b, p2b, pins, flags)
        f = flags[:n].numpy()
        a = area[:n].numpy()
        groups = lambda col: [int((f[:, col] == g).sum()) for g in np.unique(f[:, col]) if g > 0]
        profile.append({'test_id': idx, 'block_count': n, 'area_min': float(a.min()), 'area_max': float(a.max()),
            'area_sum': float(a.sum()), 'area_max_min_ratio': float(a.max()/a.min()),
            'fixed_blocks': int((f[:, 0] != 0).sum()), 'preplaced_blocks': int((f[:, 1] != 0).sum()),
            'boundary_blocks': int((f[:, 4] != 0).sum()), 'grouping_sizes': groups(3), 'mib_sizes': groups(2),
            'b2b_weight_max': float(b2b[:, 2].max()), 'p2b_weight_max': float(p2b[:, 2].max())})

    def score(rows, kind):
        costs = []
        for r in rows:
            w, a, v = r['hpwl_gap'], r['area_gap'], r['violations_relative']
            if kind in ('hpwl', 'all'): w = 0.
            if kind in ('area', 'all'): a = 0.
            if kind in ('soft', 'all'): v = 0.
            if kind in ('boundary', 'grouping', 'mib'):
                v = max(0., v-r[kind+'_violations']/max(r['max_possible_violations'], 1))
            costs.append(compute_cost(w, a, v, 1., r['is_feasible']))
        weights = [math.exp((r['block_count']-120)/12) for r in rows]
        return sum(c*w for c, w in zip(costs, weights))/sum(weights)

    cache = {}
    methods, audit_rows = [], []
    for point in analysis['points']:
        repeats = []
        for repeat, directory in enumerate(point['run_directories']):
            rows = [json.loads(line) for line in (ROOT/directory/'cases.jsonl').read_text().splitlines()]
            for r in rows:
                idx = r['test_id']
                key = (idx, hashlib.sha256(json.dumps(r['positions'], separators=(',', ':')).encode()).hexdigest())
                if key not in cache:
                    baseline, target, area, b2b, p2b, pins, flags = prepared[idx]
                    m = evaluate_solution({'positions': r['positions'], 'runtime': 0.}, baseline,
                                          flags, b2b, p2b, pins, area, target, median_runtime=1.)
                    cache[key] = {k: getattr(m, k) for k in ('boundary_violations', 'grouping_violations',
                        'mib_violations', 'max_possible_violations', 'hpwl_gap', 'area_gap', 'violations_relative')}
                for k in ('hpwl_gap', 'area_gap', 'violations_relative'):
                    assert math.isclose(r[k], cache[key][k], rel_tol=1e-12, abs_tol=1e-12), (directory, idx, k)
                r.update(cache[key])
            actual = score(rows, 'actual')
            assert abs(actual - json.loads((ROOT/directory/'summary.json').read_text())['total_score']) < 1e-12
            ideal = {k: score(rows, k) for k in ('hpwl', 'area', 'soft', 'boundary', 'grouping', 'mib', 'all')}
            delta = {k: actual-v for k, v in ideal.items()}
            normalizer = sum(math.exp((r['block_count']-120)/12) for r in rows)
            top = sorted([{'test_id': r['test_id'], 'block_count': r['block_count'], 'cost': r['cost'],
                'weighted_excess_above_one': (r['cost']-1)*math.exp((r['block_count']-120)/12)/normalizer,
                **{k: r[k] for k in ('hpwl_gap', 'area_gap', 'violations_relative', 'boundary_violations', 'grouping_violations', 'mib_violations')}}
                for r in rows], key=lambda r: -r['weighted_excess_above_one'])[:10]
            repeats.append({'repeat': repeat, 'actual_score': actual, 'idealized_scores': ideal, 'score_reductions': delta,
                'zero_soft_cases': sum(r['violations_relative'] == 0 for r in rows),
                'violation_counts': {k: sum(r[k+'_violations'] for r in rows) for k in ('boundary', 'grouping', 'mib')},
                'top_weighted_excess_cases': top,
                'bands': [{'block_min': lo, 'block_max': hi, 'cases': sum(lo <= r['block_count'] <= hi for r in rows),
                    'weighted_score_within_band': score([r for r in rows if lo <= r['block_count'] <= hi], 'actual')}
                    for lo, hi in ((21, 60), (61, 99), (100, 120))]})
            audit_rows.extend({'method': point['method'], 'repeat': repeat, 'test_id': r['test_id'],
                'block_count': r['block_count'], **cache[(r['test_id'], hashlib.sha256(json.dumps(r['positions'], separators=(',', ':')).encode()).hexdigest())]}
                for r in rows)
        methods.append({'method': point['method'], 'display_name': point['display_name'],
            'actual_score_median': st.median(r['actual_score'] for r in repeats),
            'delta_median': {k: st.median(r['score_reductions'][k] for r in repeats) for k in ideal},
            'delta_range': {k: [min(r['score_reductions'][k] for r in repeats), max(r['score_reductions'][k] for r in repeats)] for k in ideal},
            'repeats': repeats})
        print(json.dumps({'method': point['method'], 'audited_calls': 300}), flush=True)

    historical = json.loads((ROOT/'results/joint_exact_native_val100/official_result.json').read_text())
    old_rows = historical['test_results']
    old_score = score(old_rows, 'actual')
    old_deltas = {k: old_score-score(old_rows, k) for k in ('hpwl', 'area', 'soft', 'all')}
    report = {'protocol_sha256': analysis['protocol_sha256'], 'methods': methods,
        'method': 'One component is idealized to zero while all other saved metrics remain fixed; official caps/clamps preserved.',
        'interpretation': 'Offline counterfactual headroom, not achievable improvement, causal attribution, derivative, or solver selection rule. Deltas generally do not add because of exponential interactions and caps.',
        'historical_C': {'score': old_score, 'score_reductions': old_deltas,
            'source': 'results/joint_exact_native_val100/official_result.json'},
        'official_metric_replay_matches': len(audit_rows), 'unique_geometries_regraded': len(cache)}
    (OUT/'sensitivity.json').write_text(json.dumps(report, indent=2), encoding='utf-8')
    (OUT/'component_audits.jsonl').write_text(''.join(json.dumps(r)+'\n' for r in audit_rows))
    (OUT/'dataset_coverage.json').write_text(json.dumps({'cases': profile, 'scope': 'Observed input coverage of public100 only; missing patterns are not claimed impossible in FloorSet.'}, indent=2))
    lines = ['# 各方法的評分敏感度與剩餘損失','',
        '下表是三輪各自重算後的「可降低成本量」中位數。保留其他指標，單獨把一項正差距／違規理想化為零；越大表示該假設下的分數空間越大。',
        '使用原始官方 compute_cost、R=1，保留正差距截斷及合法成本上限。不是修改正式評分，也不是已實現的演算法改善。','',
        '| 設定 | 原成本中位數 | 線長正差距歸零 | 外框面積正差距歸零 | 全部軟違規歸零 | 只消除 boundary | 只消除 grouping |',
        '| --- | ---: | ---: | ---: | ---: | ---: | ---: |']
    for p in methods:
        v = p['delta_median']
        lines.append(f"| {p['display_name']} | {p['actual_score_median']:.6f} | {v['hpwl']:.6f} | {v['area']:.6f} | {v['soft']:.6f} | {v['boundary']:.6f} | {v['grouping']:.6f} |")
    lines += ['', f"先前固定 Windows C 的數字也已重算：原成本 {old_score:.9f}；線長 {old_deltas['hpwl']:.9f}、面積 {old_deltas['area']:.9f}、軟違規 {old_deltas['soft']:.9f}。", '',
        '各列分析的是各自保存的布局，並非把某方法的布局改造成另一方法。理想化可能無法同時實現；幾何、線長、接觸與時間會互相影響。',
        '單項降低量不能直接相加；指數懲罰及成本上限會產生交互作用。未見資料與時間因子仍是分開的研究問題。','',
        '這項分析可以形成研究優先順序的假說，不能單獨證明「改善最大的項目最容易」「所有軟限制可同時滿足」或「較大的理想空間可直接成為實際增益」。','',
        '[每輪範圍與最大損失案例](sensitivity.json) · [官方三類違規重評](component_audits.jsonl) · [公開輸入覆蓋](dataset_coverage.json)']
    (OUT/'SENSITIVITY.md').write_text('\n'.join(lines)+'\n', encoding='utf-8')
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    fig, ax = plt.subplots(figsize=(12, 5))
    x = np.arange(len(methods))
    for off, key, label in [(-.25, 'hpwl', 'HPWL gap'), (0, 'area', 'Area gap'), (.25, 'soft', 'Soft violations')]:
        ax.bar(x+off, [p['delta_median'][key] for p in methods], width=.25, label=label)
    ax.set_xticks(x, [p['method'] for p in methods], rotation=35, ha='right')
    ax.set_ylabel('Idealized reduction in weighted score (R=1)')
    ax.set_title('Offline headroom: one metric idealized, other metrics held fixed')
    ax.legend(); ax.grid(axis='y', alpha=.2)
    fig.tight_layout(); fig.savefig(OUT/'sensitivity.png', dpi=180); plt.close(fig)
    print(json.dumps({'historical': old_deltas, 'replayed_calls': len(audit_rows), 'unique_regradings': len(cache)}))


if __name__ == '__main__':
    main()

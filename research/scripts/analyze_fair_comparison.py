"""Analyze completed controlled runs; never fill missing runs with old results."""
import csv
import hashlib
import json
import math
import os
import statistics as st
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'results/fair_comparison'
os.environ['MPLCONFIGDIR']=str(ROOT/'.cache/matplotlib')
LABELS={'ours_C':'本方法 C','ours_D_full':'C＋完整線長精修',
        'trinity_LP_100':'Trinity 小模型＋LP（100 步）','trinity_LP_400':'Trinity 小模型＋LP（400 步）',
        'astra_default':'Astra（1 起點）','astra_starts4':'Astra（4 起點）','opc_QA':'OPC＋QA',
        'alpha_100_QA':'Alpha＋QA（100 步）','alpha_400_QA':'Alpha＋QA（400 步）',
        'parsac_20k':'CA-SA 移植（20k 步）','parsac_100k':'CA-SA 移植（100k 步）'}


def weighted(rows):
    weights=[math.exp((r['block_count']-120)/12) for r in rows]
    return sum(r['cost']*w for r,w in zip(rows,weights))/sum(weights)


def main():
    protocol_path=OUT/'PROTOCOL.json'
    protocol=json.loads(protocol_path.read_text())
    protocol_hash=hashlib.sha256(protocol_path.read_bytes()).hexdigest()
    runs={}; rejected=[]
    for directory in sorted((OUT/'runs').iterdir()):
        acceptance=directory/'acceptance.json'
        if not acceptance.exists():raise RuntimeError('Incomplete run: '+str(directory))
        a=json.loads(acceptance.read_text())
        if not a['resource_ok'] or a['returncode']:
            rejected.append({'path':directory.relative_to(ROOT).as_posix(),**a});continue
        meta=json.loads((directory/'metadata.json').read_text())
        summary=json.loads((directory/'summary.json').read_text())
        rows=[json.loads(line) for line in (directory/'cases.jsonl').read_text().splitlines()]
        assert meta['protocol_sha256']==protocol_hash,(directory,'Protocol mismatch')
        assert len(rows)==100 and {r['test_id'] for r in rows}==set(range(100))
        assert abs(weighted(rows)-summary['total_score'])<1e-12
        assert a['cpu_affinity']==meta['cpu_affinity']
        assert all(p.get('num_threads',1)<=1 for p in meta['native_pools'])
        key=(summary['method'],summary['repeat'])
        assert key not in runs,('Multiple accepted runs',key)
        runs[key]={'directory':directory,'metadata':meta,'summary':summary,'rows':rows,'acceptance':a}
    required={(c['name'],r) for c in protocol['configs'] for r in range(protocol['repeats'])}
    assert set(runs)==required,('Missing runs',sorted(required-set(runs)))
    environments={(v['metadata']['python_executable'],v['metadata']['python'],
                   v['metadata']['torch'],v['metadata']['numpy']) for v in runs.values()}
    assert len(environments)==1,('Mixed runtime environments',environments)
    for path,expected in protocol['source_sha256'].items():
        assert hashlib.sha256((ROOT/path).read_bytes()).hexdigest()==expected,('Frozen source changed',path)
    for repeat in range(protocol['repeats']):
        orders={tuple(v['metadata']['case_order']) for (m,r),v in runs.items() if r==repeat}
        affinities={tuple(v['metadata']['cpu_affinity']) for (m,r),v in runs.items() if r==repeat}
        assert len(orders)==len(affinities)==1
    points=[]
    for config in protocol['configs']:
        name=config['name']; values=[runs[name,r] for r in range(protocol['repeats'])]
        sums=[v['summary'] for v in values]
        score=[s['total_score'] for s in sums]; seconds=[s['total_solve_seconds'] for s in sums]
        runtime=sorted(r['runtime_seconds'] for v in values for r in v['rows'])
        point={'method':name,'display_name':LABELS[name],'score_median':st.median(score),'score_min':min(score),'score_max':max(score),
               'solve_seconds_median':st.median(seconds),'solve_seconds_min':min(seconds),'solve_seconds_max':max(seconds),
               'per_case_seconds_median':st.median(runtime),'per_case_seconds_p95':runtime[math.ceil(.95*len(runtime))-1],
               'per_case_seconds_max':max(runtime),'hard_feasible_min':min(s['hard_feasible'] for s in sums),
               'qa_feasible_min':min(s['qa_feasible'] for s in sums),
               'solver_errors_total':sum(s['errors'] for s in sums),
               'init_seconds_median':st.median(s['init_seconds'] for s in sums),
               'warmup_seconds_median':st.median(s['warmup_seconds'] for s in sums),
               'process_wall_seconds_median':st.median(v['acceptance']['process_wall_seconds'] for v in values),
               'host_mean_percent_max':max(v['acceptance']['host_mean_percent'] for v in values),
               'host_p95_percent_max':max(v['acceptance']['host_p95_percent'] for v in values),
               'input_mutation_calls':sum(not row['input_unchanged'] and not row.get('error') for v in values for row in v['rows']),
               'failed_input_audits_unavailable':sum(bool(row.get('error')) for v in values for row in v['rows']),
               'run_directories':[v['directory'].relative_to(ROOT).as_posix() for v in values]}
        points.append(point)
    for p in points:
        p['dominated_by']=[q['method'] for q in points if q is not p
            and q['score_median']<=p['score_median'] and q['solve_seconds_median']<=p['solve_seconds_median']
            and (q['score_median']<p['score_median'] or q['solve_seconds_median']<p['solve_seconds_median'])]
        p['dominated_across_observed_ranges_by']=[q['method'] for q in points if q is not p
            and q['score_max']<=p['score_min'] and q['solve_seconds_max']<=p['solve_seconds_min']
            and (q['score_max']<p['score_min'] or q['solve_seconds_max']<p['solve_seconds_min'])]
    comparisons=[]
    for candidate in ['ours_C','ours_D_full']:
        for other in [p['method'] for p in points if p['method']!=candidate]:
            details=[]
            for repeat in range(protocol['repeats']):
                a=runs[candidate,repeat];b=runs[other,repeat]
                aa={v['test_id']:v for v in a['rows']};bb={v['test_id']:v for v in b['rows']}
                deltas=[{'test_id':i,'block_count':aa[i]['block_count'],'cost_delta':aa[i]['cost']-bb[i]['cost'],
                    'weighted_delta_unnormalized':(aa[i]['cost']-bb[i]['cost'])*math.exp((aa[i]['block_count']-120)/12)} for i in range(100)]
                details.append({'repeat':repeat,
                    'better':sum(d['cost_delta'] < -1e-9 for d in deltas),
                    'tie':sum(abs(d['cost_delta'])<=1e-9 for d in deltas),
                    'worse':sum(d['cost_delta']>1e-9 for d in deltas),
                    'total_score_delta':a['summary']['total_score']-b['summary']['total_score'],
                    'solve_time_ratio':a['summary']['total_solve_seconds']/b['summary']['total_solve_seconds'],
                    'case_deltas':deltas})
            comparisons.append({'candidate':candidate,'baseline':other,'repeats':details})
    budgets=[]
    for seconds in [60,120,300,600,1200,3600,10000]:
        eligible=[p for p in points if p['solve_seconds_median']<=seconds and p['qa_feasible_min']==100]
        best=min(eligible,key=lambda p:p['score_median']) if eligible else None
        budgets.append({'total_100_case_seconds':seconds,'best_observed_preset':best['method'] if best else None,
                        'best_median_quality':best['score_median'] if best else None,
                        'eligible_presets':[p['method'] for p in eligible]})
    paired_module=[]
    for repeat in range(protocol['repeats']):
        rows=runs['ours_D_full',repeat]['rows']
        standalone_c={r['test_id']:r['positions'] for r in runs['ours_C',repeat]['rows']}
        before=[dict(r,cost=r['same_call_baseline_cost']) for r in rows if 'same_call_baseline_cost' in r]
        differences=[r['cost']-r['same_call_baseline_cost'] for r in rows if 'same_call_baseline_cost' in r]
        paired_after=[r for r in rows if 'same_call_baseline_cost' in r]
        paired_module.append({'repeat':repeat,'recorded_pairs':len(before),
            'standalone_C_coordinate_equal_starts':sum(r.get('same_call_baseline_positions')==standalone_c[r['test_id']]
                for r in rows if 'same_call_baseline_positions' in r),
            'before_score':weighted(before) if before else None,
            'paired_after_score':weighted(paired_after) if paired_after else None,
            'after_all_case_score':runs['ours_D_full',repeat]['summary']['total_score'],
            'better':sum(d < -1e-9 for d in differences),'tie':sum(abs(d)<=1e-9 for d in differences),
            'worse':sum(d>1e-9 for d in differences)})
    report={'protocol_sha256':protocol_hash,'completed_runs':len(runs),'cases_per_run':100,
            'points':points,'paired_comparisons':comparisons,'observed_budget_front':budgets,'rejected_runs':rejected,
            'same_call_wire_module_comparison':paired_module,
            'interpretation':'Resources controlled, quality and measured time jointly compared. Budget front filters completed whole-dataset presets; no per-case oracle or enforced-deadline claim.',
            'generalization':'Existing development benchmarks only; independent unseen-data validation remains separate.'}
    (OUT/'analysis.json').write_text(json.dumps(report,indent=2))
    with (OUT/'summary.csv').open('w',newline='',encoding='utf-8') as stream:
        fields=[k for k in points[0] if k not in ('run_directories','dominated_by','dominated_across_observed_ranges_by')]
        writer=csv.DictWriter(stream,fieldnames=fields,extrasaction='ignore');writer.writeheader();writer.writerows(points)
    lines=['# 公開 100 題：統一資源後的品質與時間比較','',
        '各方法使用同一 Linux/Python/套件環境、相同單一邏輯核心、各原生運算池一執行緒，依序執行。',
        '每個預先宣告設定完整跑 100 題、重複三次；每輪共用相同題目順序，輪替方法順序。',
        '分數使用未修改官方評分器、R=1，越低越好。分數與時間一起閱讀；不同迭代數不是等量運算。','',
        '| 設定 | 品質中位數 [最小, 最大] | 100 題求解秒數中位數 [最小, 最大] | 每輪最低合法且非負題數 |',
        '| --- | ---: | ---: | ---: |']
    for p in points:
        lines.append(f"| {p['display_name']} | {p['score_median']:.9f} [{p['score_min']:.9f}, {p['score_max']:.9f}] | {p['solve_seconds_median']:.2f} [{p['solve_seconds_min']:.2f}, {p['solve_seconds_max']:.2f}] | {p['qa_feasible_min']}/100 |")
    lines+=['','表列求解時間包含該方法實際執行的生成、搜尋、合法化及 QA 修補；模型載入、相同暖機、外部評分和輸出另計。',
        '`analysis.json` 另列初始化、整個程序耗時、逐題時間分布、主機負載、逐題成對差異與被排除的執行紀錄。','',
        '上述結果處理資源控制與時間可比性。這 100 題已參與開發，因此仍不能當成未見資料的泛化證據。',
        '歷史調參投入沒有被追溯統一，預先宣告的設定也不代表每個原方法的最佳可能表現。',
        'Trinity 為同一公開小模型的 Problem-C 轉接；PARSAC 為揭露限制的序列 CA-SA 移植，非原論文完整平行版本。',
        'Alpha/OPC 的 QA 後綴表示必要時加入共用輸入限定的非負修補；其時間與輸出均計入比較。','',
        '[凍結設定與來源指紋](PROTOCOL.json) · [完整數值](analysis.json) · [CSV](summary.csv) · [共用環境](setup/requirements.linux.lock.txt)','']
    by_name={p['method']:p for p in points}
    c,d,a=(by_name[k] for k in ('ours_C','ours_D_full','astra_starts4'))
    lines+=['## 結果應如何解讀','',
        '公平比較不要求先取得新資料。本次在原公開案例上控制環境與運算資源，未見資料的泛化驗證另列。',
        '本表比較預先宣告設定的實測品質與時間；沒有宣稱每題強制相同截止秒數，也沒有把不同方法的一步當成相同運算量。','']
    if a['score_median']<c['score_median']:
        lines+=['Astra 四起點的品質中位數優於 C；C 所需時間較少與否請同時查表，不能只引用舊單起點比較聲稱全面勝出。','']
    if a['score_median']<d['score_median']:
        lines+=['Astra 四起點的品質中位數也優於完整線長精修版。增加精修未使本方法取得最低品質成本。','']
    elif a['score_min']<d['score_max']:
        lines+=['完整線長精修版與 Astra 四起點的觀測品質範圍重疊；不能挑選較有利的一輪當作穩定優勢。','']
    lines+=['完整線長精修的同次呼叫消融如下；精修前的輸出另外核對是否與同輪獨立 C 完全一致。',
        '這一表回答附加模組的品質變化，附加時間仍須計入整個方法。','',
        '| 輪次 | 同次精修前成本 | 精修後成本 | 改善／相同／退步題數 | 與獨立 C 完全相同的起點 |',
        '| --- | ---: | ---: | ---: | ---: |']
    for p in paired_module:
        lines.append(f"| {p['repeat']+1} | {p['before_score']:.9f} | {p['paired_after_score']:.9f} | {p['better']}/{p['tie']}/{p['worse']} | {p['standalone_C_coordinate_equal_starts']}/100 |")
    lines+=['','OPC 的短時間與較差品質同樣保留；本研究不支持在所有品質及時間指標上全面勝過各方法。',
        '正式競賽尚有時間因子及隱藏資料，本地 R=1 成本不是正式排名。','',
        '![同一 CPU 資源下的三輪品質與時間](quality_time.png)','']
    (OUT/'REPORT.md').write_text('\n'.join(lines),encoding='utf-8')
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    fig,axes=plt.subplots(1,2,figsize=(14,5.4))
    for panel,ax in enumerate(axes):
        for i,p in enumerate(points):
            if panel==1 and p['score_median']>1.3:continue
            x,y=p['solve_seconds_median'],p['score_median']
            color='#155da1' if p['method'].startswith('ours_') else '#716b65'
            ax.errorbar(x,y,xerr=[[x-p['solve_seconds_min']],[p['solve_seconds_max']-x]],
                yerr=[[y-p['score_min']],[p['score_max']-y]],fmt='o',color=color,capsize=3,markersize=5)
            if panel==1 or p['score_median']>1.3:
                ax.annotate(p['method'],(x,y),xytext=(5,5 if i%2 else -12),textcoords='offset points',fontsize=8)
        ax.set_xscale('log');ax.set_xlabel('Total solve time, 100 cases (seconds; log scale)')
        ax.set_ylabel('Official quality cost, R=1 (lower is better)')
        ax.grid(alpha=.25)
        ax.set_title('All predeclared configurations' if panel==0 else 'Quality range near the best results')
        ax.margins(x=.14)
        if panel==0:ax.set_yscale('log')
        else:ax.set_ylim(1.,1.3)
    fig.suptitle('Same one-CPU resources; median and min/max of 3 runs',fontsize=12)
    fig.tight_layout();fig.savefig(OUT/'quality_time.png',dpi=200);plt.close(fig)
    print(json.dumps({'completed_runs':len(runs),'points':points},indent=2))


if __name__=='__main__':main()

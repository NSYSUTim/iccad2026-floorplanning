"""Update research summaries from the completed controlled comparison only."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main():
    analysis = json.loads((ROOT / 'results/fair_comparison/analysis.json').read_text(encoding='utf-8'))
    assert analysis['completed_runs'] == 33
    points = {p['method']: p for p in analysis['points']}
    c, d, a = (points[k] for k in ('ours_C', 'ours_D_full', 'astra_starts4'))
    table = ['| 預先宣告設定 | 品質中位數（R=1，越低越好） | 100 題求解秒數中位數 |',
             '| --- | ---: | ---: |']
    for p in analysis['points']:
        table.append(f"| {p['display_name']} | {p['score_median']:.9f} | {p['solve_seconds_median']:.2f} |")
    table = '\n'.join(table)
    scope = ('已完成原公開 100 題的資源控制比較：11 個預先宣告設定，各完整重跑三輪，'
             '同一 Linux／Python／套件環境、同一邏輯核心、各原生運算池與工作者均為 1，依序執行。'
             '每輪共用題目順序並輪替方法順序，生成、搜尋、合法化與 QA 修補均計入求解時間；'
             '初始化、暖機與外部評分另列。這是 100 個案例的重複量測，並非 3,300 個獨立案例。')
    comparison = (f"C 的品質中位數為 {c['score_median']:.9f}、100 題求解 {c['solve_seconds_median']:.2f} 秒；"
                  f"C 加完整線長精修為 {d['score_median']:.9f}、{d['solve_seconds_median']:.2f} 秒；"
                  f"Astra 四起點為 {a['score_median']:.9f}、{a['solve_seconds_median']:.2f} 秒。")
    if a['score_median'] < c['score_median']:
        comparison += 'Astra 四起點的品質中位數優於 C，因此不支持本方法全面勝過相關方法。'
    if a['score_median'] < d['score_median']:
        comparison += 'Astra 四起點的品質中位數也優於線長精修版；精修版仍有時間上的取捨。'
    elif a['score_min'] < d['score_max']:
        comparison += '線長精修版與 Astra 四起點的品質範圍重疊，不能宣稱每輪都較好。'
    comparison += 'OPC 更快而品質較差；完整數據應以品質與時間一起判讀。'
    caveat = ('公平比較可在原公開資料上完成，不需要先取得新資料。未見資料用來檢查泛化，'
              '是另外一項驗證。這次仍未統一歷史調參投入，也未宣稱每題強制相同秒數；'
              '採用多個事先宣告設定的實測品質／時間前緣。Trinity 是公開小模型的輸入限定轉接，'
              'CA-SA 是序列移植，均不能冒充原論文最佳完整設定。分數使用未修改官方評分器、R=1，'
              '沒有用事後自訂時間基準換算正式競賽排名。')
    section = ('## 已完成的資源控制比較\n\n' + scope + '\n\n' + table + '\n\n' + comparison + '\n\n' + caveat + '\n\n'
               '[三輪範圍、逐題成對結果與原始紀錄](../results/fair_comparison/REPORT.md) · '
               '[凍結協定](FAIR_COMPARISON_PROTOCOL.md) · [重現步驟](REPRODUCING_FAIR_COMPARISON.md)\n\n')

    def read(name):
        return (ROOT / name).read_text(encoding='utf-8')

    def write(name, text):
        (ROOT / name).write_text(text, encoding='utf-8')

    review = read('docs/RELATED_METHODS_REVIEW.md')
    assert '## 已完成的資源控制比較' not in review
    review = review.replace('## 1 研究問題與目前結論', section + '## 1 研究問題與目前結論', 1)
    review = review.replace('## 5 本工作區已完成的受控證據', '## 5 歷史流程消融與探索性測量（不作跨方法速度結論）')
    review = review.replace('### 5.1 本次重跑的公開非神經基線', '### 5.1 先前 Windows 公開基線探索（最新比較見文首）')
    review = review.replace('下一步應以隔離、重複、同預算實驗建立品質與時間前緣。',
                            '這項缺口已由文首的 Linux 單核心三輪比較補做；本段舊時間仍只作歷史紀錄。')
    review = review.replace('固定提交入口仍維持已驗證的 C，待獨立資料及同預算品質／時間前緣檢查後再選定新預設。',
                            '固定提交入口仍維持已驗證的 C；新資源控制比較已完成，未見資料的品質驗證則另外進行。')
    review = review.replace('在目前公開開發集設定上，Trinity 小模型的 C 及線長精修仍有較低成本，但尚不能推論生成模型普遍必要，或 Astra 的其他配置無法更好。',
                            '這段歷史比較只涵蓋 Astra 單起點；文首已加入四起點，結果顯示它是品質更強的基線。不能推論生成模型普遍必要。')
    review = review.replace('但 H2、H3 的完整同預算前緣尚未完成。',
                            '公開設定的單核心品質／時間前緣已補做；H2 局部重建與 H3 共同核心的完整受限時間實驗仍待實作。')
    review = review.replace('## 7 下一步實作及實驗如何連到理由',
                            '## 7 尚待驗證的實作及擴充實驗（不影響已完成的資源比較）')
    write('docs/RELATED_METHODS_REVIEW.md', review)

    brief = read('RESEARCH_BRIEF.md')
    insert = section.replace('(../results/', '(results/').replace('(FAIR_COMPARISON_PROTOCOL.md)', '(docs/FAIR_COMPARISON_PROTOCOL.md)').replace('(REPRODUCING_FAIR_COMPARISON.md)', '(docs/REPRODUCING_FAIR_COMPARISON.md)')
    brief = brief.replace('## 為什麼選 Trinity，以及目前研究定位', insert + '## 為什麼選 Trinity，以及目前研究定位', 1)
    brief = brief.replace('## 先讀結論', '## 歷史開發與消融結論（最新跨方法比較見上表）')
    brief = brief.replace('是否優於 Astra、PARSAC 或其他起點，仍須依同預算實驗決定。',
                          '最新單核心比較已納入 Astra 四起點與兩種 CA-SA 搜尋量，應依實測品質／時間取捨決定。')
    brief = brief.replace('局部搜尋、強基線前緣與未見資料的完整驗證仍未完成。',
                          '強公開基線的資源控制前緣已完成；局部搜尋與未見資料驗證仍待完成。')
    write('RESEARCH_BRIEF.md', brief)

    statement = read('docs/ADMISSIONS_RESEARCH_STATEMENT.md')
    paragraph = ('在跨方法比較上，' + scope + comparison +
                 '這些數據支持分析品質與計算時間的取捨，尚不支持全面勝出或正式競賽排名改善。'
                 '[完整比較](../results/fair_comparison/REPORT.md)\n\n')
    statement = statement.replace('後續擬研究接觸與衝突導向的小區域相對關係重建，', paragraph + '後續擬研究接觸與衝突導向的小區域相對關係重建，', 1)
    statement = statement.replace('並在獨立資料及相同時間預算下，', '並另在獨立資料及每題受限時間下，')
    statement = statement.replace('## 圖表可用範圍', '## 圖表可用範圍\n\n最新跨方法品質與時間圖見 [單核心三輪比較](../results/fair_comparison/quality_time.png)；以下為較早的單一流程消融。', 1)
    statement = statement.replace('將來若完成未見資料、同預算強基線及相關公式對照，',
                                  '本次已補做公開方法的資源控制比較；將來若完成未見資料、受限時間搜尋及相關公式對照，')
    write('docs/ADMISSIONS_RESEARCH_STATEMENT.md', statement)

    ai = read('docs/AI_REVIEW_START_HERE.md')
    ai = ai.replace('## 建議閱讀順序',
                    section.replace('(../results/', '(research/results/').replace('(FAIR_COMPARISON_PROTOCOL.md)', '(research/docs/FAIR_COMPARISON_PROTOCOL.md)').replace('(REPRODUCING_FAIR_COMPARISON.md)', '(research/docs/REPRODUCING_FAIR_COMPARISON.md)') + '## 建議閱讀順序', 1)
    ai = ai.replace('## 結果與解讀邊界', '## 歷史探索性結果與流程消融（最新跨方法比較見上表）')
    ai = ai.replace('部分研究執行並行，沒有相同時間／核心預算的速度結論。',
                    '以下舊研究部分並行，不作速度比較；文首的新單核心三輪研究已另完成資源控制。')
    ai = ai.replace('單次、已調參的公開集、收益集中與原生執行緒差異，對結論造成哪些限制？',
                    '新三輪比較的品質／時間取捨與種子敏感度如何？歷史單次結果、公開集開發與收益集中又限制哪些結論？')
    write('docs/AI_REVIEW_START_HERE.md', ai)

    status = json.loads(read('RESEARCH_STATUS.json'))
    status['stage'] = 'Completed controlled one-CPU comparison: 11 presets x 100 cases x 3 repetitions; C default retained'
    status['completed'].append('Controlled Linux single-CPU public100 study: 33 accepted full runs; quality/time ranges, paired audits and excluded-load evidence retained.')
    status['controlled_comparison'] = {'status': 'complete', 'completed_runs': 33, 'unique_cases': 100,
        'protocol_sha256': analysis['protocol_sha256'], 'report': 'results/fair_comparison/REPORT.md',
        'analysis': 'results/fair_comparison/analysis.json', 'metrics': 'Unmodified official R=1 quality and actual solve wall time, reported jointly',
        'equal_per_case_deadline_claimed': False, 'unseen_data_required_for_resource_fairness': False,
        'presets': analysis['points'], 'interpretation': comparison,
        'not_claimed': ['Universal superiority', 'Equal historical tuning effort', 'Full original-paper GPU/parallel reproduction', 'Official hidden-set ranking']}
    status['pending'] = [p for p in status['pending'] if not p.startswith('Equal-time/core-budget frontier')]
    status['pending'].append('Enforced per-case deadline and broader original-paper presets, if those are the next research claims; published preset quality/time front is already complete.')
    status['related_methods_review']['claim_scope'] = 'Completed resource-controlled public-set quality/time comparison; no universal dominance, academic novelty, full-paper replication, unseen-data generalization, or hidden ranking claim.'
    status['best_completed']['selection_note'] = 'Historical frozen default C; latest cross-method study is controlled_comparison, not this older single-run score.'
    write('RESEARCH_STATUS.json', json.dumps(status, ensure_ascii=False, indent=2) + '\n')

    readme = read('README.md')
    notice = ('已補做 [公開 100 題、單核心三輪比較](results/fair_comparison/REPORT.md)：11 個設定、33 組有效完整執行，'
              '統一環境與執行緒，品質及時間並列。Astra 四起點提供更強的品質基線；不能再以舊單次分數聲稱本方法全面勝出。'
              '設定理由與重現步驟見 [比較協定](docs/FAIR_COMPARISON_PROTOCOL.md)及 [重現說明](docs/REPRODUCING_FAIR_COMPARISON.md)。\n\n')
    readme = readme.replace('原始 Intel 評分器未修改。', notice + '下述原始 CLI 數字為較早的 Windows 固定入口紀錄。原始 Intel 評分器未修改。', 1)
    write('README.md', readme)
    print(json.dumps({'updated': ['README.md', 'RESEARCH_BRIEF.md', 'RESEARCH_STATUS.json',
        'docs/RELATED_METHODS_REVIEW.md', 'docs/ADMISSIONS_RESEARCH_STATEMENT.md', 'docs/AI_REVIEW_START_HERE.md']}, ensure_ascii=False))


if __name__ == '__main__':
    main()

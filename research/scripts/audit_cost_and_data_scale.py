"""Audit throughput estimates and local raw-data availability, without solving.

The archive probe stops at its first tensor shard. It is not a full corpus scan.
"""
import hashlib
import json
import tarfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main():
    analysis = json.loads((ROOT/'results/fair_comparison/analysis.json').read_text())
    points = {p['method']: p for p in analysis['points']}
    c, d = points['ours_C'], points['ours_D_full']
    scale_rows = []
    for p in analysis['points']:
        sec = p['solve_seconds_median']/100
        scale_rows.append({'method': p['method'], 'display_name': p['display_name'],
            'solve_seconds_per_case_from_median_total': sec,
            'estimated_one_pass_seconds': {str(n): n*sec for n in (1000, 12000, 100000, 1000000)},
            'estimated_one_million_single_pass_days': sec*1000000/86400,
            'estimated_one_million_three_pass_days': sec*1000000*3/86400})
    archive = ROOT/'LiteTensorData_v2.tar.gz'
    start = time.perf_counter()
    probe = {'path': archive.name, 'archive_bytes': archive.stat().st_size,
             'scope': 'Header probe only; no complete row count, full integrity check, input distribution scan, or solver execution.'}
    with tarfile.open(archive, 'r|gz') as stream:
        for member in stream:
            if member.isfile() and member.name.endswith('.th'):
                probe.update(first_tensor_shard=member.name, first_shard_bytes=member.size)
                break
        else:
            raise RuntimeError('No tensor shard found')
    probe['probe_seconds'] = time.perf_counter()-start
    sources = ['vendor/Trinity/docs/data.md', 'vendor/Trinity/src/trinity/data/splits.py',
               'vendor/Trinity/scripts/data/transcode_floorset.py', 'models/Trinity/d192/config.json']
    result = {'source_protocol_sha256': analysis['protocol_sha256'], 'archive_probe': probe,
        'median_summary_comparison': {'D_vs_C_quality_reduction_percent': (1-d['score_median']/c['score_median'])*100,
            'D_vs_C_time_increase_percent': (d['solve_seconds_median']/c['solve_seconds_median']-1)*100,
            'scope': 'Ratios of separate three-run medians; paired module reductions listed separately.'},
        'paired_D_quality_reduction_percent': [(1-r['paired_after_score']/r['before_score'])*100
            for r in analysis['same_call_wire_module_comparison']],
        'extrapolation': scale_rows,
        'all_presets_one_million_single_pass_days': sum(r['estimated_one_million_single_pass_days'] for r in scale_rows),
        'assumptions': ['Same average case cost as public100; actual training distribution is not yet profiled.',
                        'Solve time only; excludes corpus IO, grading, model loading, retries and scheduling.',
                        'Parallel-worker speedup has not been measured.'],
        'Trinity_dev_split': {'documented_per_n': 100, 'documented_random': 2000, 'seed': 20090220,
            'documented_dev_rows': 12000, 'reconstructed_locally': False,
            'checkpoint_training_membership_verified': False,
            'required_provenance': ['Exact raw corpus/row count and sorted file-row mapping',
                'MIB transformation version', 'All split parameters and cached split identities', 'Checkpoint training provenance']},
        'source_sha256': {p: hashlib.sha256((ROOT/p).read_bytes()).hexdigest() for p in sources}}
    out = ROOT/'results/research_scale'
    out.mkdir(parents=True, exist_ok=True)
    (out/'audit.json').write_text(json.dumps(result, indent=2), encoding='utf-8')
    table = ['| 設定 | 品質成本中位數 R=1 | 100 題求解秒數中位數 | 百萬題單輪純求解外推（天） |',
             '| --- | ---: | ---: | ---: |']
    for row in scale_rows:
        p = points[row['method']]
        table.append(f"| {row['display_name']} | {p['score_median']:.6f} | {p['solve_seconds_median']:.2f} | {row['estimated_one_million_single_pass_days']:.2f} |")
    doc = f'''# 運算成本與百萬筆資料的使用範圍

更新：2026-12-07。依已完成的單核心三輪資料及固定版上游程式核對；本補充沒有執行全量資料統計或新求解實驗。

## 已測方法中的成本定位

{chr(10).join(table)}

C 的 100 題求解時間中位數 {c['solve_seconds_median']:.2f} 秒，約為每題平均 {c['solve_seconds_median']/100:.3f} 秒；這是總時間除以 100，並非單題時間的中位數。300 次保存呼叫的單題中位數約 {c['per_case_seconds_median']:.3f} 秒、p95 約 {c['per_case_seconds_p95']:.3f} 秒。C 在已測設定中有不錯的時間／品質取捨，不能據此判定已符合所有應用的延遲需求。

D 相對 C 的三輪品質中位數降低約 {result['median_summary_comparison']['D_vs_C_quality_reduction_percent']:.3f}%，時間中位數增加約 {result['median_summary_comparison']['D_vs_C_time_increase_percent']:.2f}%。這是兩個中位數的描述，不是同一輪配對增益；同次原解的三輪配對品質降低量依序約為 {'、'.join(f'{v:.3f}%' for v in result['paired_D_quality_reduction_percent'])}。此設定有品質收益，但目前不取代較快的 C。[原始三輪比較](../results/fair_comparison/REPORT.md)

主表的時間是暖機後 solve；C 模型／最佳化器初始化中位數約 {c['init_seconds_median']:.2f} 秒，完整評估程序中位數約 {c['process_wall_seconds_median']:.2f} 秒。單次短任務、常駐服務與大批次實驗對載入及資料 I/O 的攤提不同，應分開報告。

## 與正式競賽時間的關係

官方結果簡報列前三名在 100 題 hidden 的總時間為 28.20、25.17、31.07 秒；本研究的 89.66 秒來自另一份公開資料及單邏輯核心 CPU 協定。數字可以列作背景，但不能當作同條件慢 2.9–3.6 倍的證據，也不能從 GPU／核心數預測一定的加速比。[官方簡報](https://docs.google.com/presentation/d/1bCZjtqhRrpI9rVWQosctad_-6BBl6i9E/edit)

正式評分逐題使用時間比 R 的 0.3 次方，並設 0.7 的加速優惠下限。因此速度本身值得研究；不能直接把 100 題總時間代入逐題公式，也不能用本地 R=1 品質分數判定正式排名。本地品質接近 1 只代表這個評分尺度的剩餘空間較小，並不代表幾何最優差距已被證明。[官方評分與時間正規化](https://github.com/IntelLabs/FloorSet/blob/62734a5c14fc50c963dfb994a02e6d4a67695aa1/iccad2026contest/README.md)

## 約 1M 筆資料可以怎麼用

可以拿來評估傳統法，也可以評估學習式方法；Training 是官方資料角色，不是限制資料只能用於訓練。現在主要跨方法品質證據仍是公開 100 題，另有合成壓力測試及程式測試。沿用 Trinity 權重的 C 仍包含預訓練模型；不需要由本研究重新訓練，不代表沒有使用學習所得資訊。Astra 的統計先驗與任何由資料調整的規則也應列入資料使用紀錄。

「可用來跑」與「可稱獨立未見測試」須分開。百萬筆全量測量有描述分布及尾端風險的價值，但不能消除模型已訓練／調參的重疊；大筆數也不自動代表很多獨立設計家族。可以先作全量輸入統計，再依固定規則分層抽樣及保留未參與方法選擇的評估結果，不必先把所有方法各跑完百萬題。[官方資料角色](https://github.com/IntelLabs/FloorSet/blob/62734a5c14fc50c963dfb994a02e6d4a67695aa1/iccad2026contest/README.md)

目前本地有 {probe['archive_bytes']:,} bytes 的原始壓縮檔。這次只讀取分片標頭，確認第一個 tensor 分片為 `{probe['first_tensor_shard']}`；沒有把「下載完成」當成已核對全部筆數、完整解壓或已完成品質評估。上游稱約 1M，實際筆數及每個來源 ID 仍需由全量 manifest 確認。

## Trinity 的 12,000 筆不能直接改稱獨立測試集

作者文件的設定是每個模組數 100 筆（21–120，共 10,000）加其餘資料隨機 2,000 筆，seed 20090220。它是作者用於開發／驗證的資料；排除梯度訓練也不代表排除模型選擇。

此外，底層 `make_splits` 的預設是每個模組數 10 筆及隨機 1,000 筆，dev 包裝入口才使用 100／2,000。重建時必須明確指定全部參數，核對排序後的來源分片與列順序、資料版本、cached split 及 checkpoint 來源；不能只設定相同 seed 就宣稱是作者的同一批 12,000 筆。本地尚未重建或核定這個成員對應。[資料文件](https://github.com/Kohaku-Lab/Trinity/blob/51334c5701945fd31f7b7f6797c85f2cb7098a6a/docs/data.md)、[切分程式](https://github.com/Kohaku-Lab/Trinity/blob/51334c5701945fd31f7b7f6797c85f2cb7098a6a/src/trinity/data/splits.py)

Trinity 預處理會根據訓練參考布局重建 MIB 欄位。競賽原始限制與這個修訂版本應分開保存與評估；不能在新題推論時讀未知布局重建 MIB，或把不同問題的成績混為同一組比較。

## 下一階段合理的研究順序

1. **先統計資料來源與輸入分布**：逐分片建立來源 manifest，統計模組數、面積差異、原始 MIB／grouping 大小、boundary／預放比例、圖密度與連線權重。自由模組的真實形狀屬參考布局資訊，應另列離線診斷，不能直接作部署時的選法特徵。
2. **用分層樣本建立品質與效率證據**：先保留評估規則與來源 ID，再比較 C、Astra 四起點、快速建構基線及有針對性的消融；涵蓋一般案例與稀有結構，報分層合法率、成本、逐題時間及尾端失敗。若刻意增加稀有案例，須區分挑戰集統計與依原分布還原加權的估計。
3. **依結果擴到 12k／100k，而非把規模當目的**：12k 是可選實驗規模，不必綁定作者 dev；先確認新增資料能否改變方法選擇、失敗機制判斷或風險估計。凍結方法後保留未用於該次方法開發的品質驗證。
4. **同時研究求解效率**：分開量生成、關係建構、模型建構、數值求解及修補；比較重用模型、減少不必要修補與局部重建。按同額外秒數對照更多起點／短 SA，避免只降低 R=1 品質而支付過大時間成本。

C 單輪百萬題的純求解線性外推約 {next(r for r in scale_rows if r['method']=='ours_C')['estimated_one_million_single_pass_days']:.2f} 天，三輪約 {next(r for r in scale_rows if r['method']=='ours_C')['estimated_one_million_three_pass_days']:.2f} 天；11 個設定各單輪約 {result['all_presets_one_million_single_pass_days']:.1f} 天的此單核心基準耗時加總。這些估算的條件是新資料的平均求解時間與公開集相同，該假設尚未驗證；也沒有納入 I/O／外部評分等成本，多核心加速須另外量測。

完整機器可讀計算與來源指紋見 [audit.json](../results/research_scale/audit.json)。本補充形成可執行的後續研究順序，沒有把全量統計、作者切分重建或百萬筆求解列為已完成成果。
'''
    (ROOT/'docs/COST_AND_DATA_SCALE.md').write_text(doc, encoding='utf-8')
    print(json.dumps({'archive_probe':probe, 'comparison':result['median_summary_comparison'],
        'all_presets_single_pass_days':result['all_presets_one_million_single_pass_days']}, indent=2))


if __name__ == '__main__': main()

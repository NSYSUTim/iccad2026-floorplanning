"""Build the stage-closeout report from completed evidence, without new solves."""
import json
import statistics as st
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main():
    read = lambda p: json.loads((ROOT/p).read_text(encoding='utf-8'))
    a = read('results/fair_comparison/analysis.json')
    s = read('results/fair_comparison/sensitivity.json')
    q = read('results/contact_canonicalization/audit.json')
    coverage = read('results/fair_comparison/dataset_coverage.json')['cases']
    assert a['completed_runs'] == 33 and s['official_metric_replay_matches'] == 3300
    p = {v['method']: v for v in a['points']}
    c, d, astra = (p[k] for k in ('ours_C', 'ours_D_full', 'astra_starts4'))
    fair_table = '\n'.join(['| 設定 | 品質中位數 [最小, 最大] | 100 題求解秒數中位數 |', '| --- | ---: | ---: |'] +
        [f"| {v['display_name']} | {v['score_median']:.6f} [{v['score_min']:.6f}, {v['score_max']:.6f}] | {v['solve_seconds_median']:.2f} |" for v in a['points']])
    sensitive_table = '\n'.join(['| 設定 | 線長正差距歸零 | 外框面積正差距歸零 | 全部軟違規歸零 |', '| --- | ---: | ---: | ---: |'] +
        [f"| {v['display_name']} | {v['delta_median']['hpwl']:.6f} | {v['delta_median']['area']:.6f} | {v['delta_median']['soft']:.6f} |" for v in s['methods']])
    module_table = '\n'.join(['| 輪次 | 同次精修前 | 完整線長精修後 | 改善／相同／退步 |', '| --- | ---: | ---: | ---: |'] +
        [f"| {v['repeat']+1} | {v['before_score']:.9f} | {v['paired_after_score']:.9f} | {v['better']}/{v['tie']}/{v['worse']} |" for v in a['same_call_wire_module_comparison']])
    raw_stress = {method: [json.loads(line) for line in (ROOT/'results/mechanism_stress'/(method+'.jsonl')).read_text().splitlines()]
                  for method in ('C', 'Astra4')}
    stress_map = {(r['method'], r['case']): r for r in q['stress']}
    stress_table = ['| 合成條件 | C 原相對軟違規 | C 數值修補後 | Astra 四起點原相對軟違規 |', '| --- | ---: | ---: | ---: |']
    labels = {'regular_25':'規則網格 25 塊','small_units_25':'座標縮至 0.001 倍','large_units_25':'座標增至 1,000 倍',
        'empty_nets_25':'無連線／無 pin','disconnected_25':'不連通網表','dominant_net_25':'單一連線權重為其餘的百萬倍',
        'fixed_all_25':'全部固定形狀','preplaced_all_25':'全部預放','dense_anchors_100':'100 塊、70% 預放',
        'extreme_aspect_25':'含 1,000:1 長寬比','large_group_100':'100 塊同一群組','permuted_regular_25':'規則網格重新編號'}
    for r in raw_stress['C']:
        other = stress_map['Astra4', r['case']]
        cell = '此環境執行失敗' if 'upstream_error' in other else f"{other['before_V']:.6f}"
        stress_table.append(f"| {labels[r['case']]} | {r['metrics']['violations_relative']:.6f} | {stress_map['C',r['case']]['after_V']:.6f} | {cell} |")
    stress_table = '\n'.join(stress_table)
    max_anchor = max(v['preplaced_blocks']/v['block_count'] for v in coverage)
    max_area_ratio = max(v['area_max_min_ratio'] for v in coverage)
    max_group = max(x for v in coverage for x in v['grouping_sizes'])
    max_mib = max(x for v in coverage for x in v['mib_sizes'])
    report = rf'''# ICCAD 2026 Problem C：方法研究、實作與階段結案報告

更新：2026-12-07，Asia/Taipei。本文整合可讀取的研究討論、原始文獻、固定來源程式與實驗紀錄；對話提供待查核問題，數值與方法主張以來源及保存結果為依據。

## 1 研究問題與本階段成果

本研究探討受限 SoC floorplanning：根據模組面積、加權連線、固定端點與已知限制，同時決定矩形的位置與形狀。研究切入點是**初始排列、連續形狀調整與合法化之間的品質損失**，尤其是面積還原破壞群組接觸，以及既有相對排列阻礙後續改善的情況。

本階段完成五項工作：相關方法的適用性查核、公開程式的競賽轉接、幾何修補及消融、11 個設定的單核心三輪比較、各方法的評分敏感度與合成壓力測試。結果支持有條件的幾何改善，並確立 Astra 四起點為必須保留的強基線。C 與線長精修版的品質／時間取捨均有原始紀錄；本研究不以全面勝出作為結案結論。

一般 floorplanning 在文獻中被視為 NP-hard；本研究沒有另對競賽版本證明 NP 完全性。這解釋了離散搜尋的困難，不能推出所有實例都難、實務上不可求解，或某個啟發式解已接近全域最佳。[PARSAC 原文相關工作](https://arxiv.org/html/2405.05495v3)

## 2 規格、評分與可使用的資訊

求解器收到七類資訊：模組數、指定面積、block-to-block 加權連線、pin-to-block 加權連線、固定 pin 位置、限制標記，以及固定形狀／預放模組的已知幾何。自由模組的參考布局、參考線長與參考外框面積不進入推論及選解。離線評估使用參考值是官方評分的一部分。[官方固定版規格](https://github.com/IntelLabs/FloorSet/blob/62734a5c14fc50c963dfb994a02e6d4a67695aa1/iccad2026contest/README.md)

| 類型 | 規則與研究上的意義 |
| --- | --- |
| 硬限制 | 不重疊；自由模組面積誤差不超過 1%；固定尺寸不可改；預放位置及尺寸不可改 |
| Grouping | 同群組以邊接觸形成連通區域，角落碰到不算邊接觸；中心靠近不能代替接觸 |
| MIB | 同組須同寬高，只有面積相同或長寬比相同不足以保證滿足 |
| Boundary | 相對於輸出布局外框的指定邊／角，並非固定晶片外框 |
| 座標／形狀 | Q&A 要求非負座標；競賽已取消固定外框及一般模組的長寬比限制 |

對合法布局，令正線長差距為 \(g_W^+=\max(0,g_W)\)、正外框面積差距為 \(g_A^+\)，則

\[
C_i=\min\{{[1+0.5(g_W^++g_A^+)]e^{{2V}}\max(0.7,R^{{0.3}}),\ 9.999999\}}.
\]

硬限制失敗成本為 10；\(V=(V_{{boundary}}+V_{{grouping}}+V_{{MIB}})/\max(N_{{soft}},1)\)，其中 \(N_{{soft}}\) 為邊界模組數加各 grouping／MIB 群組大小減一之和。總成本採 \(e^{{n_i/12}}\) 正規化加權。參考布局不是本研究證明的全域最優，因此成本 1.04 不能解釋為只離全域最優 4%。

公開驗證集 100 題、每題 21–120 塊；官方另有隱藏測試。本文主要比較依官方本機設定使用 R=1，正式競賽還需要同題各提交的時間中位數。不能把公開題與 beta hidden 相同編號任意配對成正式成績。[評分原始碼](https://github.com/IntelLabs/FloorSet/blob/62734a5c14fc50c963dfb994a02e6d4a67695aa1/iccad2026contest/iccad2026_evaluate.py)、[Q&A](https://drive.google.com/file/d/1aWoA-xS7mGR_ycrD0yXgN3dvPuU7kDRM/view)

## 3 相關方法如何選擇，哪些缺口確有依據

文獻範圍與可執行基線分開處理。選入實驗的條件是題型接近、機制具有代表性、程式及必要權重可取得，且轉接後仍保有主要能力。完整十二類機制與原始來源見 [相關方法研究](RELATED_METHODS_REVIEW.md)。

| 代表方法 | 為什麼比較／閱讀 | 本研究能回答與不能外推的範圍 |
| --- | --- | --- |
| Astra | 同題公開的圖結構、連續最佳化與 LP 修補，提供不使用神經生成器的強基線 | 跑單起點與四起點；其統計先驗來自訓練資料，不能稱完全沒有學習資訊。它是公開求解器名稱，與執行本研究的 AI 模型無關 |
| OPC | 以切割建構精確面積與接觸，檢查生成模型是否必要 | 關閉可選參考檔讀取；非負修補時間納入。切割表示可能限制可達排列，不是「所有建構法都差」的證據 |
| Alpha-FloorPlan | 公開直接預測模型與競賽入口，對照是否需要多步生成 | 固定同一權重，跑 100／400 精修步；必要非負修補納入。不是多 checkpoint 最佳原版設定 |
| PARSAC／CA-SA | 限制感知搜尋比教學 SA 更具代表性，可檢驗離散搜尋能力 | 序列單 worker、20k／100k 步，補加權 nets、MIB 同步形狀擾動及邊接觸；仍是本題移植，不代表原論文完整平行搜尋上限 |
| Trinity | 直接研究 FloorSet，公開位置／形狀生成、權重與分階段介面 | 使用公開小模型與輸入限定轉接；原文 best-of-N 會讀參考值，不可直接沿用來選解 |
| Huang 等解析式方法 | 已有 SDP／ALM／SOCP、相對關係圖、接觸與共用形狀，是最接近的必要前例 | 論文已錄取 ICCAD 2026，但其固定 IO 外框、長寬比限制與 100 次平行取最佳不同於本題協定；未用自寫 SOCP 冒充整篇復現 |

來源：[Astra 固定來源](https://github.com/kai-rayward/astra-floorset/tree/b29f75112e2833b482db86175cb18c8234a6cd5d)、[OPC](https://github.com/Lawrence-eth/opc-eda-2026)、[Alpha 固定入口](https://github.com/ZFTurbo/Alpha-FloorPlan/blob/9ae9048a23f26fcc956116e66322e7b1a6c52b4c/op_src.py)、[PARSAC](https://arxiv.org/abs/2405.05495)、[解析式論文](https://arxiv.org/abs/2610.34046)。

其餘方法的取捨也有題型依據：DeFer 等階層式分割須另處理跨分區限制；WireMask-BBO、MaskPlace 等原本使用固定尺寸／網格，須增加形狀、預放與群組動作；CORE、RL 放置需相容策略與訓練預算，不能拿未訓練權重當基線；MILP／SMT 適合作小鄰域對照，自由形狀的 \(wh=A\) 不是線性限制；PeF、Per-RMAP 及其他生成式工作則比較其投影、形狀及 pin 假設。這些是移植需求分析，沒有本機結果的部分不作效能排名。[各方法原始來源與逐項理由](RELATED_METHODS_REVIEW.md)

選 Trinity 的理由是**可控制的研究介面與題型吻合**。截至本次查核，作者仍標示為預印本，不能寫成因為已發表國際會議才採用。小模型 d192 指 hidden dimension 192、12 層、約 590 萬參數，是作者模型的尺寸代號；本研究沿用公開預訓練權重，沒有重新訓練模型。[作者頁](https://wqtang.com/)、[Trinity 紀錄](https://arxiv.org/abs/2610.04957)

Trinity 原文表 52 的 1.0144 是平均單題成本，對應加權總成本為 1.0213；最佳列使用 48 候選、400 次精修及 GPU。K.6 明確說明選擇最低官方 hard cost 候選會讀參考線長及面積。本研究的小模型、單候選、CPU 輸入限定轉接不能與該列直接排名。SOCP、LP、接觸圖、凸近似、多起點及 LNS 都已有先例，不能把工具組合本身當成學術新穎性。[Trinity K.6](https://arxiv.org/html/2610.04957v1#A11.SS6)

## 4 由失敗機制形成目前的方法

目前 C 的流程為：公開模型生成位置／形狀 → 建立左右／上下相對關係 → 修復預放錨點的不可行路徑 → 聯合 SOCP 調整形狀與位置 → 精確接觸及條件式精確面積修補 → 合法性檢查與輸入限定選解。模型訓練屬於作者的離線階段，C 的線上求解沒有再訓練。

| 觀察到的限制 | 採取的設計與原因 | 對應證據 |
| --- | --- | --- |
| 固定尺寸再 packing 會限制自由形狀，修補後軟限制仍高 | 聯合求位置與形狀，同時保留固定幾何、MIB 及接觸關係 | 同一原始生成候選的 LP／B／C 對照 |
| 相對關係路徑無法容納預放位置 | 對有證據的衝突關係作有限修復，避免只調連續變數而無解 | 保存的 hard-path 診斷及程式測試 |
| SOCP 的 \(wh\ge A\) 面積下界可放大矩形，縮回精確面積後接觸會被拆開 | 以 \(w=e^u,h=Ae^{{-u}}\) 維持實際面積，再以凸上界作有限迭代；只在可診斷條件觸發 | 111-block 診斷、B→C 消融 |
| 不知道參考值，無法在推論直接用官方 gap 選候選 | 使用輸入可算的物理量與保守品質接受界，保留合法原解 | quality_bound 與獨立公式測試 |

對兩個已合法布局，令 \(r=\max(1,W_{{new}}/W_{{old}},A_{{new}}/A_{{old}})\)。在官方權重下，\(r\exp[2(V_{{new}}-V_{{old}})]\le1\) 可提供不依賴未知參考值的非退步充分條件；零分母情況另有保守處理。它可能拒絕實際較好的候選，而且只保證品質項，不涵蓋增加的求解時間。[接受界實作](../solvers/quality_bound.py)

歷史單一模組消融使用同一模型及主要設定：B 的 1.082592313 降至 C 的 1.040966961，降低約 3.84%，5 題改善、95 題相同、0 題退步；約 91.55% 加權改善來自 111-block 一題。相同原始候選的 LP 對照為 2.094535493，LP→C 是多項後處理合併效果，不能全部歸因於 SOCP 或精確面積模組。[消融稽核](../results/related_methods_review/audit.json)、[集中度](../results/related_methods_review/exact_area_gain_concentration.json)

另一個負面結果是直接在聯合目標加入線長，成本反升到 1.076388349，因此沒有採用。後來改成固定形狀、保留接觸與預放錨點的線長 LP，形成 D 精修版；其成效與代價由下一節新比較檢查。[線長實驗](../results/related_methods_review/wire_study.json)

## 5 已完成的公平資源比較

11 個設定 × 原公開 100 題 × 三輪，共 33 組有效完整執行，並非 3,300 個獨立問題。同一 Linux／Python／套件環境、相同邏輯 CPU、原生運算池與額外工作者均為 1，依序執行；每輪共用題目順序並輪替方法順序。三個預先宣告 seed 全部保留。生成、搜尋、合法化與 QA 修補都計入 solve，載入、共同暖機與外部評分另列。

先凍結來源、設定及主機負載門檻；超標執行保留並以相同設定重跑，未依品質排除。這是 WSL 的邏輯核心與負載控制，不是裸機專用核心。C 直接載入與固定入口相同的底層演算法並統一為一執行緒；原 Windows 入口的兩執行緒紀錄另列，沒有混成同一次實驗。[凍結協定](FAIR_COMPARISON_PROTOCOL.md)、[原始協定指紋](../results/fair_comparison/PROTOCOL.json)

{fair_table}

全部有效執行均為 100/100 官方硬限制合法、非負且有限，沒有求解錯誤或輸入突變。品質皆用未修改官方評分器、R=1；不同方法的迭代不是等量工作，因此同時報品質與時間，並比較多個事先宣告搜尋量的觀測前緣。這次沒有宣稱每題強制相同截止秒數或各方法歷史調參投入完全相同。

主要結論：Astra 四起點的品質中位數 {astra['score_median']:.6f} 優於 C 的 {c['score_median']:.6f} 及 D 的 {d['score_median']:.6f}；C 較快，OPC 又更快但品質較差。D 只在第一輪品質略勝 Astra 四起點，不能挑那一輪聲稱穩定勝出。C 與 D 保有觀測品質／時間前緣上的取捨，這不等於已證明最佳演算法。

![單核心三輪品質與時間](../results/fair_comparison/quality_time.png)

D 的同次呼叫精修前布局逐輪均與獨立 C 的 100 題輸出完全相同，配對結果如下：

{module_table}

每輪精修皆有品質改善且無逐題退步，但 100 題求解中位時間從 {c['solve_seconds_median']:.2f} 秒增至 {d['solve_seconds_median']:.2f} 秒。正式評分另有時間指數，故目前維持 C 為固定入口，D 作可檢查的品質精修選項。完整範圍、逐題成對差異及初始化時間見 [比較報告](../results/fair_comparison/REPORT.md)及 [數值](../results/fair_comparison/analysis.json)。

## 6 各方法的敏感度與研究優先順序

保存每一份布局，單獨把一項正差距／違規理想化為零、保留其餘指標，再依原公式重算。下表是三輪「成本降低量」的中位數，屬於分數空間分析，不是可實現增益、因果歸因或新求解結果；各項因指數懲罰及成本上限不能直接相加。

{sensitive_table}

先前 Windows C 的 0.004318／0.007242／0.030340 已重新核對一致。新 C 的軟違規空間仍最大，其中 grouping 的降低量中位數約 0.027508，boundary 約 0.010993，MIB 為零；三輪仍只有 45–52 題完全無軟違規。這支持優先研究群組接觸，但不表示滿足它比縮短線長容易。

Astra 四起點的線長空間 0.014585 略高於軟違規 0.012140；OPC 的線長空間 0.338303 高於軟違規 0.264081，且另有 MIB 損失。不同方法不能共用一個瓶頸判斷。[各輪及分項分析](../results/fair_comparison/SENSITIVITY.md)

種子敏感度也影響後續選擇：C 的 111-block 案例第二輪成本為 1.385101，第三輪為 1.133176，線長精修未解決該題主要軟違規。它曾在歷史消融得到改善，並不表示這種失敗已對所有起點解決。逐題分析應優先看加權損失大的案例，並檢查改善是否只集中於一個 seed 或題目。[最大損失案例](../results/fair_comparison/sensitivity.json)

## 7 公開資料覆蓋之外的情況、壓力測試與修補

不能由 100 題推論某種情況在整個資料集或隱藏測試「不會出現」。可以查核的是目前公開 100 題的覆蓋：預放比例最高約 {max_anchor:.2%}，單題面積最大／最小比最高 {max_area_ratio:.2f}，最大 grouping 為 {max_group} 塊、最大 MIB 為 {max_mib} 塊。這些是已觀察範圍，不是競賽硬上限。[輸入覆蓋紀錄](../results/fair_comparison/dataset_coverage.json)

本次建立 12 個不取自 FloorSet 布局的合成案例，涵蓋尺度、極端形狀、空／不連通網表、密集錨點、大群組及重新編號。每個案例先以原官方 checker 驗證保存的已知布局合法且軟違規為零；只把七類允許輸入交給方法，完整布局只用於離線檢查。這些是針對機制的開發壓力測試，不是抽樣代表真實分布的獨立最終測試。

{stress_table}

C 在 12 題均通過硬限制、非負與輸入不變檢查。Astra 在 11 題得到合法輸出；全預放一題在此環境觸發上游執行錯誤，屬介面邊界行為，不據此否定其最佳化機制。極端長寬比案例中，C 的外框約為已知合法布局的 4.23 倍、V 約 0.482，說明硬限制通過仍可能有明顯品質失敗；原始布局不是全域最優證明。

針對微小接觸縫隙，另實作可選的二進位格點幾何整理。三個固定精度由輸入尺度決定；保留固定尺寸與預放輸入，拒絕任何正面積重疊，只接受通過原硬限制及不依參考值品質充分條件的候選。它使用官方面積容忍，不宣稱每塊面積數學上完全相等，也沒有搜尋新拓撲。

此原型使 C 的規則網格、放大尺度、極端連線權重與重新編號四個案例的 V 降至零；空網表、極端形狀及大群組仍未改善。在公開 C 三輪的同布局重放中，整體品質改變僅約 10⁻¹² 量級；Astra 四起點沒有品質改善。因此**保留這個診斷原型，不加入固定入口**，也不把它包裝成新的 benchmark 成果。三項針對接觸、嚴格無重疊與原解保留的測試已通過。[原型與配對證據](../results/contact_canonicalization/REPORT.md)

合成案例的舊 `metrics.cost` 欄位源自 evaluate_solution 預設時間正規化及人造布局參考，不用來比較；本文只用硬合法性、V 與明確標示的線長／面積比。完整原始資料保留於 [壓力測試紀錄](../results/mechanism_stress/)。

## 8 下一階段方法研究與採用條件

目前最有依據的方向是：在合法原解上，區分數值縫隙與真正的相對排列阻礙，再把少量計算用於有原因的局部拓撲重建。它是由實測形成的研究假說，還不是已完成的新搜尋演算法。

下一階段先擴充原始百萬筆資料的輸入分布統計及分層樣本，檢查上述優先順序是否仍適用，再投入新搜尋。Training 資料也能測傳統演算法；C 的預訓練模型、Astra 的統計先驗及開發調參使用範圍仍須追蹤。作者保留的 12,000 筆屬開發集，重建需資料列身分與全部切分參數，不能僅憑 seed 視為獨立未見測試。[運算成本與資料規模補充](COST_AND_DATA_SCALE.md)

效率亦是研究目標：依輸入分層量測生成、關係建構、模型建構、數值求解及修補；比較增量／重用與省略不必要修補，並與相同額外秒數的多起點或短 SA 對照。本次只核對原始資料檔案可用性，沒有把全量統計或百萬筆求解列為已完成成果。

例如 A、C 同群，但關係圖固定 \(A\prec_x B\prec_x C\)，且 B 寬度為正，A 與 C 的水平間距至少含 B 的寬度；固定這些關係時，單靠連續幾何最佳化無法讓 A／C 邊接觸。釋放阻隔關係、改成 A／C 相鄰後才有機會。這是簡化機制例子，不是對所有殘餘案例的既定因果結論。

| 優先項目 | 具體研究與對照 | 決定保留的條件 |
| --- | --- | --- |
| 1 定位可修的接觸失敗 | 以連通分量、接觸間隙、錨點與阻隔路徑區分數值／拓撲原因；先分析高加權損失案例 | 能指出需要釋放的關係，且不把不可同時滿足的軟限制當演算法失敗 |
| 2 有限局部重建 | 釋放少數相關分離方向，重插入／交換／重建接觸樹，再作精確面積幾何求解 | 同額外秒數勝過隨機鄰域、一般 LNS、額外生成或短 SA；所有失敗與無改善保留 |
| 3 起點與資源分配 | 保留 Astra 四起點、C 及其他強候選，研究只用輸入的選擇；多次抽樣亦計時 | 不用參考值挑選測試答案；增益足以支付搜尋及選解時間 |
| 4 跨條件驗證 | 先用機制壓力測試找缺陷，方法及設定凍結後，再用未參與開發案例比較 | 來源與預訓練資料重疊可追蹤；看過後又修改的案例回歸開發資料 |
| 5 是否引入 ML／RL | 只有當鄰域選擇成為可量化瓶頸，才訓練操作選擇器／成功率預測器 | 在包含訓練與推論代價的條件下，優於規則及傳統搜尋；不以使用 ML 為目的 |

公平比較可直接用原公開資料完成；新資料是泛化驗證所需，不是公平資源比較的前提。公開集調參本身不是作弊，但反覆據其結果選規則與參數會讓品質估計偏向開發集；推論若讀取未知答案或參考值則是不同的協定問題。本研究的推論入口沒有這些資料。

## 9 報告可主張的成果與證據入口

本階段成果是可重現的研究基準、可追溯的幾何修補流程、單一模組消融、完成的公開集資源控制比較，以及從分項損失與壓力測試形成的後續研究方向。模型與權重歸原作者；標準最佳化工具與本次整合／修補分開交代。個人貢獻應以實際理解、操作與能解釋的工作為準，工具協助也應如實說明。

不把本地 R=1 成本換成得獎者排名；官方前三名隊號與名單可核對，但本研究未取得可依此協定核對及完整重跑的前三名提交版本。既有結果與本次方法均沒有全域最優、全面勝出或新穎性證明。[官方得獎名單](https://www.iccad-contest.org/2026/Winners.html)

| 要審查的內容 | 證據 |
| --- | --- |
| 規格、方法選擇及文獻前例 | [相關方法研究](RELATED_METHODS_REVIEW.md)、[討論主張核對](DISCUSSION_CLAIM_AUDIT.md) |
| 固定程式與三輪公平資源紀錄 | [PROTOCOL](../results/fair_comparison/PROTOCOL.json)、[分析](../results/fair_comparison/analysis.json)、[環境 lock](../results/fair_comparison/setup/requirements.linux.lock.txt) |
| 3,300 次保存結果的分項重評 | [敏感度](../results/fair_comparison/sensitivity.json)、[逐題三類違規](../results/fair_comparison/component_audits.jsonl) |
| 壓力測試與新增原型的正反結果 | [合成原始紀錄](../results/mechanism_stress/)、[數值修補稽核](../results/contact_canonicalization/audit.json) |
| 入口、模型與依賴重現 | [研究 README](../README.md)、[公平比較重現](REPRODUCING_FAIR_COMPARISON.md) |

固定入口維持 C。完整線長精修與數值修補原型供審查與後續比較；是否成為新預設，依品質、時間與機制驗證決定。本階段以這份證據完成暫時結案，下一階段先擴充資料分布與分層比較，再優先驗證有限拓撲重建及求解效率，無須先投入大型模型重訓。
'''
    report = report.replace(r'\(', '$').replace(r'\)', '$').replace(r'\[', '$$').replace(r'\]', '$$')
    (ROOT/'docs/RESEARCH_CLOSEOUT_REPORT.md').write_text(report, encoding='utf-8')
    print(json.dumps({'report': 'docs/RESEARCH_CLOSEOUT_REPORT.md', 'characters': len(report), 'accepted_runs': a['completed_runs']}))


if __name__ == '__main__': main()

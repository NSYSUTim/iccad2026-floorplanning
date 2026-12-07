# 研究討論的重要主張核對

更新：2026-12-07。以可讀取的指定對話、工作區文獻審查、程式及保存結果交叉整理；對話內的解釋不直接當成研究證據。完整可用正文見 [階段結案報告](RESEARCH_CLOSEOUT_REPORT.md)。

| 討論重點 | 報告採用的說法 | 可核對依據 |
| --- | --- | --- |
| 這題是不是 NP 完全 | 一般 floorplanning 文獻稱 NP-hard；未對本競賽版本提出 NP 完全性證明，最佳化問題也不直接等同決策問題 | [PARSAC 原文](https://arxiv.org/html/2405.05495v3) |
| 問題到底解什麼 | 在加權連線、固定 pin、固定幾何與軟限制下，同時決定位置和形狀 | [官方規格](https://github.com/IntelLabs/FloorSet/tree/62734a5c14fc50c963dfb994a02e6d4a67695aa1/iccad2026contest) |
| 硬合法與軟限制是否相同 | 100/100 硬合法不表示 grouping、boundary、MIB 全滿足；新 C 三輪無軟違規題數為 52、45、49 | [分項逐題重評](../results/fair_comparison/component_audits.jsonl) |
| 有沒有固定外框、長寬比 | 競賽取消固定外框及一般模組長寬比限制；pin 固定，boundary 相對於輸出外框 | [官方規格](https://github.com/IntelLabs/FloorSet/blob/62734a5c14fc50c963dfb994a02e6d4a67695aa1/iccad2026contest/README.md) |
| 模型何時訓練 | 作者先離線訓練；本研究沿用其凍結權重，在 solve 中生成及最佳化，沒有重訓新模型 | [方法與來源](RELATED_METHODS_REVIEW.md) |
| 為什麼 Trinity | 題型、位置／形狀生成、公開權重及分階段介面適合控制實驗；沒有預設它勝過傳統起點 | [選擇理由](RESEARCH_CLOSEOUT_REPORT.md) |
| Trinity 是否國際會議論文 | 本次作者頁與 arXiv 均以預印本呈現；ICCAD 2026 的 SDP／ALM／SOCP 論文是 Huang 等人的另一篇工作 | [Trinity](https://arxiv.org/abs/2610.04957)、[Huang 等](https://arxiv.org/abs/2610.34046) |
| d192 是什麼 | 作者公開小模型代號：hidden dimension 192、12 層、約 590 萬參數，不是本研究另提出的方法 | [模型設定](../models/Trinity/d192/config.json) |
| Astra 是什麼 | 同題公開求解器 kai-rayward/astra-floorset；屬圖結構、連續最佳化與 LP 的基線名稱，與執行研究的 AI 後端名稱無關 | [固定來源](https://github.com/kai-rayward/astra-floorset/tree/b29f75112e2833b482db86175cb18c8234a6cd5d) |
| 簡單 Graph 對照能證明什麼 | 只能說該已實作簡單初始化在該後端較弱，不能代表所有非神經方法；因此補入 Astra 四起點等強設定 | [最新比較](../results/fair_comparison/REPORT.md) |
| 方法很多，為何選這些 | 依自由形狀、預放、固定 pin、邊接觸及 MIB 支援，並考量公開程式／權重與機制差異；沒有相容策略時不用隨機權重冒充復現 | [十二類方法矩陣](RELATED_METHODS_REVIEW.md) |
| 原論文成本 1.0144 | Trinity 表 52 該列為算術平均，加權總成本 1.0213；48 候選、GPU 及參考值選解與本研究不同 | [原文 K.6](https://arxiv.org/html/2610.04957v1#A11.SS6) |
| 求解器可以讀參考值嗎 | 完整參考布局、參考線長／面積不進 solve；只提供固定形狀／預放的已知幾何。離線官方 evaluator 讀參考值是正常評分 | [介面與來源快照](../results/fair_comparison/PROTOCOL.json) |
| 官方 scorer 有沒有被改 | SHA256 持續核對，未修改；本機 R=1 分數與實測時間分開報 | [協定與來源指紋](../results/fair_comparison/PROTOCOL.json) |
| 比較是否公平、需不需要新資料 | 已用原 100 題完成同環境、同邏輯核心及執行緒的 33 組量測；新資料用於泛化，並非資源公平的前提 | [比較協定](FAIR_COMPARISON_PROTOCOL.md) |
| 是否強制各方法相同秒數 | 沒有。比較多個預先宣告設定的品質／實測時間前緣，不把一步當作相同計算量，也不宣稱每題有相同 deadline | [原始統計](../results/fair_comparison/analysis.json) |
| 先前的時間比較能否繼續用 | 舊 Windows／並行探索只保留為歷史紀錄；跨方法時間結論採新 Linux 單核心三輪研究 | [新報告](../results/fair_comparison/REPORT.md) |
| C 是否勝過各法 | 沒有全面勝出。Astra 四起點品質中位數更好，C 較快，OPC 更快而品質較差 | [全部設定](../results/fair_comparison/summary.csv) |
| 加線長是不是必然改善 | 直接加聯合目標的版本是負面結果；保留形狀／接觸的 D 有配對品質改善但增加時間 | [歷史線長消融](../results/related_methods_review/wire_study.json)、[新三輪](../results/fair_comparison/analysis.json) |
| B→C 證明什麼 | 同流程加入精確面積模組的歷史消融約改善 3.84%；主要收益集中於 111-block，一題約占 91.55%，不等於各種起點都解決 | [集中度](../results/related_methods_review/exact_area_gain_concentration.json) |
| 跨程序起點是否相同 | 新 D 的同次原解逐輪均與獨立 C 的 100 題完全相同；舊 Astra 共用後端研究則只能用同次保存起點消融 | [配對稽核](../results/fair_comparison/analysis.json)、[舊研究說明](RELATED_METHODS_REVIEW.md) |
| PARSAC 有沒有完整復現 | 新比較為單 worker CA-SA 本題移植，補 MIB 同步形狀、加權 nets 與邊接觸；不是完整原論文平行系統 | [轉接協定](../results/fair_comparison/PROTOCOL.json) |
| 非負要求如何處理 | 舊 Alpha／OPC 各有一題負座標；新公平研究用輸入限定共同修補，將修補時間及實際輸出納入 | [最新比較](../results/fair_comparison/REPORT.md) |
| 消除軟懲罰是不是忽略規則 | 敏感度分析在離線假設違規被改善至零，仍用原公式；不是刪除規則或實際可達結果 | [全部方法敏感度](../results/fair_comparison/SENSITIVITY.md) |
| 哪項最值得改 | C 的 grouping 空間最大；Astra 四起點略偏線長，OPC 也偏線長，須分方法判斷且考慮實現代價 | [分項與逐題數據](../results/fair_comparison/sensitivity.json) |
| 公開集調參是不是作弊 | 合法開發可以調參，但反覆選規則會使評估偏向開發集；推論讀未知答案是不同問題。已看過的 100 題重切不能冒稱獨立新測試 | [結案報告第 8 節](RESEARCH_CLOSEOUT_REPORT.md) |
| 哪些情況可能沒有被測到 | 能確認的是這 100 題的觀察範圍；不能斷言整個資料集或隱藏題不會有某種條件 | [覆蓋分析](../results/fair_comparison/dataset_coverage.json)、[合成測試](../results/mechanism_stress/) |
| 壓力測試後實際改了什麼 | 可選數值接觸整理修正四個 C 合成案例；公開集總品質變化只有約 10⁻¹²，因此未加入固定入口 | [正反結果](../results/contact_canonicalization/REPORT.md) |
| 離散／連續耦合是什麼 | 固定錯誤分離關係可能阻止群組接觸；連續求解再精確也受可行集合限制。後續研究有限釋放關係及接觸重建 | [結案報告第 8 節](RESEARCH_CLOSEOUT_REPORT.md) |
| 是否一定要 ML／RL 才有深度 | 深度來自可證偽機制、明確方法設計、強基線與實驗。只有當操作選擇成為可量化瓶頸且學習有額外收益時才訓練 | [後續採用條件](RESEARCH_CLOSEOUT_REPORT.md) |
| 目前可以宣稱新穎或贏得獎者嗎 | 尚無對等的前三名版本與 hidden 輸入可比較；數學工具已有前例，學術新穎性須更細的公式及機制對照 | [文獻研究](RELATED_METHODS_REVIEW.md)、[官方名單](https://www.iccad-contest.org/2026/Winners.html) |
| 備審個人貢獻怎麼寫 | 模型、權重、標準工具、整合修補與工具協助分別交代；個人主張以實際能理解及解釋的工作為準 | [備審正文](ADMISSIONS_RESEARCH_STATEMENT.md) |

本表的「完成」以實際保存的資料為準。局部拓撲搜尋、進一步的多候選選解研究及未見資料測試的未完成部分，已在結案報告列為有採用條件的下一階段研究，而非本階段成果。

百萬筆資料與效率的補充核對：Training 資料也可測傳統法；12,000 筆屬作者開發集，重建要核對來源列身分及全部參數；自由模組的參考形狀不能直接當推論選法特徵。[完整補充與計算](COST_AND_DATA_SCALE.md)。

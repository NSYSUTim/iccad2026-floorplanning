# ICCAD 2026 FloorSet：求解方法研究與實驗成果

複雜幾何限制下的 SoC 平面規劃：相關方法比較、混合幾何求解流程、失敗機制分析及後續研究規劃。

**更新：2026-12-07。** 本頁是目前研究入口。早期官方 B*-Tree＋SA 的三題示範已移至 [歷史教學導讀](docs/legacy-official-sa-guide.md)。

## 先看這裡

| 閱讀目的 | 入口 |
| --- | --- |
| 快速了解成果、實作及後續規劃 | [備審摘要 PDF（3 頁）](reports/FloorSet_Admissions_Research_Summary_Final.pdf) · [Word](reports/FloorSet_Admissions_Research_Summary_Final.docx) |
| 閱讀完整方法、公式、比較與研究限制 | [完整研究報告 PDF（35 頁）](reports/FloorSet_Research_Report_Final.pdf) · [Word](reports/FloorSet_Research_Report_Final.docx) |
| 核對最新文件與原始實驗的對應 | [正式文件與版本說明](reports/README.md) · [本輪研究主張釐清](research/docs/FINAL_REVIEW_NOTES.md) |
| 交給其他 AI 或研究者審查 | [完整審查入口](AI_REVIEW_START_HERE.md) |
| 查程式、固定來源及重跑方式 | [研究工作區 README](research/README.md) · [固定入口 optimizer.py](research/optimizer.py) |

## 目前完成的工作

- 調查十二類求解機制，依自由形狀、預放位置、群組接觸、MIB 及公開實作的可取得性選擇比較對象。
- 以 Trinity 公開預訓練模型產生初始配置，整合約束圖衝突路徑修復、位置與形狀的聯合 SOCP、接觸修補及條件式精確面積修補。
- 完成公開 100 題、11 種設定、各三輪的單核心資源控制比較，保存逐題輸出、運算時間與實驗設定。
- 完成固定生成候選的流程比較、精確面積模組消融、各方法評分敏感度與合成壓力測試。

現階段成果是可重現的混合求解流程及局部改善證據；具體機制的獨立貢獻、適用範圍與學術新穎性仍待進一步比較。

## 最新單核心三輪結果

同一公開 100 題、相同 Linux 邏輯核心，各原生運算池與工作者均為 1。品質使用未修改官方評分器，時間因子 R＝1；數值越低越好。這是品質與實測時間的並列比較，沒有強制所有方法每題使用相同截止秒數。

| 設定 | 加權品質成本中位數 ↓ | 百題總求解秒數中位數 ↓ |
| --- | ---: | ---: |
| OPC＋非負修補 | 1.615413 | 20.17 |
| 本方法 C | 1.044363 | 89.66 |
| Astra（1 起點） | 1.082478 | 100.01 |
| C＋完整線長精修 | 1.043307 | 136.84 |
| Astra（4 起點） | 1.036899 | 196.51 |

所有 33 組有效執行均為 100/100 硬限制合法並通過非負座標檢查。Astra 四起點品質較好，本方法 C 求解較快；OPC 更快但成本較高。其餘設定與三輪範圍見 [完整結果](research/results/fair_comparison/REPORT.md)、[逐設定 CSV](research/results/fair_comparison/summary.csv)及 [實驗協定](research/docs/FAIR_COMPARISON_PROTOCOL.md)。

![11 種設定的單核心品質與時間比較](research/results/fair_comparison/quality_time.png)

## 方法與消融：50.3% 是哪一組比較？

![Trinity 原論文、競賽轉接 LP 基準與目前方法 C](reports/figures/method_pipeline.png)

以下為較早的固定候選流程消融，與上面的三輪重跑分開解讀。兩組使用相同模型與完全相同的原始生成配置，均將生成後梯度精修設為 0 步。

| 同起點的後處理流程 | 加權品質成本 ↓ |
| --- | ---: |
| Trinity LP 競賽轉接基準：保留原合法化器，加入輸入限定選解、錨點、非負座標與合法備援 | 2.094535 |
| 聯合幾何最佳化、衝突路徑與接觸修補 B | 1.082592 |
| B＋條件式精確面積修補 C | 1.040967 |

LP→C 成本降低約 **50.30%**，96 題改善、1 題相同、3 題退步；這是整組後處理變更的合併效果。精確面積模組 B→C 降低約 **3.84%**，5 題改善、95 題相同，該模組改善量的 **91.55%** 來自 111 模組一題。[逐題消融](research/results/related_methods_review/audit.json) · [收益集中度](research/results/related_methods_review/exact_area_gain_concentration.json)

梯度精修設為 0 步是這組後端比較的設定，尚未證明是 C 的最佳選擇。三輪比較已另有 Trinity＋LP 的 100／400 步設定；固定相同原始候選、交叉比較 0／100／400 步精修與 LP／C 後端的實驗仍待完成。

## 證據、限制與下一步

- [相關方法與選擇理由](research/docs/RELATED_METHODS_REVIEW.md)、[歷史實驗證據詳錄](research/docs/RESEARCH_CLOSEOUT_REPORT.md)。
- [各方法的敏感度分析](research/results/fair_comparison/SENSITIVITY.md)、[合成壓力測試原始結果](research/results/mechanism_stress/)、[數值接觸整理原型](research/results/contact_canonicalization/REPORT.md)。
- [原始結果與來源封存索引](research/EVIDENCE_ARCHIVES.json)、[實驗重現步驟](research/docs/REPRODUCING_FAIR_COMPARISON.md)。

下一階段先以共同起點檢驗梯度精修、接觸／邊界建模及面積處理策略，再區分形狀搜尋範圍與相對排列的影響。依實驗證據決定局部搜尋、初始化及資源分配的改良方式，並利用資料分布分析、分層測試及未參與開發的資料驗證適用範圍。

本地品質分數不等同正式競賽排名；公開 100 題已參與開發，獨立資料品質驗證尚未完成。未重新訓練 Trinity，百萬筆資料的完整統計與大規模求解仍屬規劃。

## 版本與早期教學

本輪更新正式文件、研究解讀及導覽；求解程式與原始數值仍固定於 [fd904f6](https://github.com/NSYSUTim/iccad2026-floorplanning-baseline-guide/tree/fd904f6529e3e80bd626f3b0e7619402d5a119f0/research)，未新增求解實驗。[文件 SHA-256](reports/manifest.json) · [全庫檔案清單](MANIFEST.sha256.json)

早期學習資料：[官方 SA 三題導讀](docs/legacy-official-sa-guide.md) · [輸入說明](docs/01-problem-and-inputs.md) · [B*-Tree＋SA 流程](docs/02-how-bstar-sa-solves.md) · [三題結果](docs/03-read-the-results.md) · [離線互動示範](demo.html)。這些教學結果與上述研究實驗分別保存。

原始模型及第三方程式歸屬原作者；[來源與授權](THIRD_PARTY.md)。文獻整理、程式開發及實驗執行使用 AI 工具輔助。

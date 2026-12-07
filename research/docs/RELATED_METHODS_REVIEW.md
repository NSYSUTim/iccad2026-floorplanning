# FloorSet 相關方法與研究定位

> **定稿補充（2026-12-07）**：[最新研究主張與待做對照](FINAL_REVIEW_NOTES.md)、[正式完整報告](../../reports/README.md)。後續先檢驗梯度精修、共同起點建模、面積策略與形狀範圍，再依結果決定局部拓撲搜尋；Huang 的完整流程重建亦依共同起點實驗證據安排。

整合最新實驗後的完整研究鏈見 [階段結案報告](RESEARCH_CLOSEOUT_REPORT.md)；各方法瓶頸見 [敏感度分析](../results/fair_comparison/SENSITIVITY.md)。本頁保留歷史消融與舊移植紀錄，最新跨方法數字採下方單核心三輪比較。

查核日期：2026-12-07，Asia/Taipei。本文對應 ICCAD 2026 Problem C 的競賽規格，並以現有工作區的程式與逐題結果作為實作證據。

## 已完成的資源控制比較

已完成原公開 100 題的資源控制比較：11 個預先宣告設定，各完整重跑三輪，同一 Linux／Python／套件環境、同一邏輯核心、各原生運算池與工作者均為 1，依序執行。每輪共用題目順序並輪替方法順序，生成、搜尋、合法化與 QA 修補均計入求解時間；初始化、暖機與外部評分另列。這是 100 個案例的重複量測，並非 3,300 個獨立案例。

| 預先宣告設定 | 品質中位數（R=1，越低越好） | 100 題求解秒數中位數 |
| --- | ---: | ---: |
| 本方法 C | 1.044362948 | 89.66 |
| C＋完整線長精修 | 1.043307201 | 136.84 |
| Trinity 小模型＋LP（100 步） | 2.106012810 | 171.85 |
| Trinity 小模型＋LP（400 步） | 2.115413244 | 369.19 |
| Astra（1 起點） | 1.082478265 | 100.01 |
| Astra（4 起點） | 1.036898887 | 196.51 |
| OPC＋QA | 1.615413367 | 20.17 |
| Alpha＋QA（100 步） | 2.442394973 | 228.94 |
| Alpha＋QA（400 步） | 1.157094985 | 329.07 |
| CA-SA 移植（20k 步） | 5.097698268 | 355.74 |
| CA-SA 移植（100k 步） | 3.923791724 | 1510.62 |

C 的品質中位數為 1.044362948、100 題求解 89.66 秒；C 加完整線長精修為 1.043307201、136.84 秒；Astra 四起點為 1.036898887、196.51 秒。Astra 四起點的品質中位數優於 C，因此不支持本方法全面勝過相關方法。Astra 四起點的品質中位數也優於線長精修版；精修版仍有時間上的取捨。OPC 更快而品質較差；完整數據應以品質與時間一起判讀。

公平比較可在原公開資料上完成，不需要先取得新資料。未見資料用來檢查泛化，是另外一項驗證。這次仍未統一歷史調參投入，也未宣稱每題強制相同秒數；採用多個事先宣告設定的實測品質／時間前緣。Trinity 是公開小模型的輸入限定轉接，CA-SA 是序列移植，均不能冒充原論文最佳完整設定。分數使用未修改官方評分器、R=1，沒有用事後自訂時間基準換算正式競賽排名。

[三輪範圍、逐題成對結果與原始紀錄](../results/fair_comparison/REPORT.md) · [凍結協定](FAIR_COMPARISON_PROTOCOL.md) · [重現步驟](REPRODUCING_FAIR_COMPARISON.md)

## 1 研究問題與目前結論

選 Trinity 的合理理由是：它直接研究 FloorSet、能同時產生位置與形狀、涵蓋本題主要限制，而且公開模型、權重及分階段實驗程式，適合用來研究「生成結果如何經過修補成為可用布局」。理由不應寫成「它已發表國際會議，所以可以拿來改進」。作者目前將 Trinity 標示為預印本；是否錄取會議與方法是否適用，也應分別判斷。[作者頁](https://wqtang.com/)及 [arXiv 紀錄](https://arxiv.org/abs/2610.04957)均可核對。

現階段可支持的研究定位是：**以公開生成模型作為可替換的初始化器，分析合法化與形狀還原造成的品質損失，再研究不使用評分參考值、保持精確面積與接觸關係的修補。** 這已超出單純跑通套件，但仍是初步實作與方法分析，尚未證明學術新穎性或全面優於現有方法。

本文先前的 `d192` 指 **Trinity 公開小模型**：隱藏維度 192、12 層，約 590 萬參數。它不是另一個求解方法，也不是本專題訓練的新模型。以下正文以「Trinity 小模型」稱呼；檔名保留作者名稱以利重現。

本次查核有三個會影響提案的發現：

1. Trinity 論文的公開驗證最佳數字中，**1.0144 是單題成本的算術平均；加權總成本是 1.0213**。設定為 48 個候選、8 次生成評估、400 次精修，使用 GPU 及平行 CPU 合法化。不能與本工作區單一候選的 CPU 成本直接排名。[原文表 52](https://arxiv.org/html/2610.04957v1)
2. 原文 K.6 明說 best-of-N 以該題的參考線長及面積計算 hard cost 選解，沒有評估不使用參考值的選解規則。原始程式也把參考值帶入 refiner 正規化。這是競賽轉接需要處理的協定差異，不表示作者隱瞞。[論文 K.6](https://arxiv.org/html/2610.04957v1)、[評估程式](https://github.com/Kohaku-Lab/Trinity/blob/51334c5701945fd31f7b7f6797c85f2cb7098a6a/scripts/eval/official.py)、[正規化程式](https://github.com/Kohaku-Lab/Trinity/blob/51334c5701945fd31f7b7f6797c85f2cb7098a6a/src/trinity/sampling/refine_case.py)
3. 已有 ICCAD 2026 正式論文結合 SDP、ALM、SOCP 解受限 FloorSet。公開實作也已有 LNS、LP 形狀修補及候選重排序。因此，「使用 SOCP」「ML 加傳統最佳化」「加入局部搜尋」都不足以單獨構成新穎性主張。[Huang 等人的論文](https://arxiv.org/abs/2610.34046)

## 2 先界定方法必須解的問題

本題輸入為模組面積、帶權重的 block-to-block 與 pin-to-block 連線、固定 pin、限制標記，以及固定形狀／預放模組的已知幾何。輸出每個模組的 `(x,y,w,h)`。一般模組的參考布局、參考線長及參考面積不提供給 `solve()`。

競賽版本已取消固定外框與一般模組長寬比限制；邊界限制相對於輸出布局的外框。無重疊、自由模組面積誤差不超過 1%、固定尺寸、預放位置及尺寸不可變，是硬限制；grouping、MIB 相同寬高、boundary 是軟限制。Q&A 另要求非負座標。原始 FloorSet 論文、舊版程式和競賽版本的規則不可混用。[競賽說明](https://github.com/IntelLabs/FloorSet/blob/62734a5c14fc50c963dfb994a02e6d4a67695aa1/iccad2026contest/README.md)、[官方 Q&A](https://drive.google.com/file/d/1aWoA-xS7mGR_ycrD0yXgN3dvPuU7kDRM/view)

因此，移植方法至少要核對以下事項：

| 核對項目 | 為什麼影響選擇 |
| --- | --- |
| 能否同時改變形狀與位置 | 只放置固定大小 macro，會限制本題原本允許的形狀自由度 |
| 是否真正保持已知幾何 | 用懲罰近似預放位置，仍可能因微小偏移判為不合法 |
| 是否支援三類軟限制的實際定義 | 群組中心靠近不等於邊接觸連通；相同長寬比也不必然等於相同寬高 |
| 是否依賴固定 die、grid 或額外資料 | 直接套用可能加入題目沒有的限制，或使用未提供的標準元件／routing 資訊 |
| 選解是否只使用允許輸入 | 離線 evaluator 能讀答案，不代表求解器可以用答案選候選 |
| 有無可取得的程式、權重與設定 | 決定能否在備審前形成可驗證成果，與論文是否正式發表是不同條件 |

題目確實已提供應用背景，但個人研究動機仍須說明「現有方法的哪個瓶頸值得研究」。這部分應由相關工作與失敗案例支撐，不能只以「參加競賽」代替。

## 3 已發表或公開論文的適用性

以下「限制」分為原文揭露的範圍及本研究根據問題差異所作的移植分析；移植分析不是對原方法在其原始任務上的否定。

| 方法 | 已有貢獻與成效證據 | 對本題的限制／移植問題 | 在本研究的角色 |
| --- | --- | --- | --- |
| B*-tree／sequence pair 加 SA | 搜尋相對排列並以表示法支援無重疊 packing；B*-tree 是已發表的經典方法 | 複雜預放、接觸、MIB 及自由形狀需額外處理；參考實作不等於調整充分的強 SA | 保留為非學習搜尋對照，不能因官方教學範例失敗便排除整類方法 |
| PARSAC／CA-SA | 針對限制設計搜尋操作，含 anchored B*-tree；原文亦討論同步擾動 MIB 形狀 | 整數幾何、net 權重、接觸及競賽同寬高定義需核對；須給合理搜尋／多核心預算 | 必要的傳統對照；最新序列 20k／100k 步均完成 100 題三輪；歷史短預算與三題試跑另列，皆不代表完整平行原論文 |
| Huang 等，ICCAD 2026 | SDP 初始化、incremental ALM、SOCP 合法化；11 個 FloorSet-lite benchmark 報告零限制違規 | 使用固定 IO 外框、長寬比 `[1/3,3]`，每法 100 次平行試驗取最佳；不是本題公開 100 題官方成本協定 | 最接近幾何修補的必要文獻；須比較公式及面積處理，避免重複既有貢獻 |
| ChipDiffusion，ICML 2025 | 在新 netlist 上生成 macro 位置，以 guidance 改善品質；有公開程式及權重 | 原始輸出重點是位置與既知尺寸，需新增自由形狀、MIB、grouping、boundary 介面及合法化 | 相關生成方法；短期優先看其設計與 Trinity 的同協定移植結果 |
| FlowPlace，DAC 2026 | flow matching 搭配 hard-constraint sampling；於 OpenROAD／ICCAD2015 報告無重疊及加速 | 原始 benchmark、固定尺寸／外框與 grid 投影不等於本題自由形狀規格 | 可比較生成與投影設計，不可把原任務的 PPA 數字當 FloorSet 成績 |
| MacroDiff+，作者註明 IJCAI 2026 錄取 | 幾何與拓撲模型搭配物理 guidance；原文在 ISPD2005 MMS 報告線長改善 | 要確認形狀與三類軟限制的支援；原始 wirelength 改善不代表本競賽成本改善 | 生成方法背景與移植對照 |
| DiffPlace，公開預印本 | 同時生成 macro 位置並加入多目標 guidance | routability 目標及位置型輸出與本題不同；需要重新定義條件與評估 | 作為相關工作，不因較新便優先移植 |
| Trinity，2026 預印本 | 在 FloorSet 統一訓練、精修與分階段衡量；有多種尺寸公開模型 | 原論文選解與正規化可用參考值；公開權重訓練含 MIB 修訂；最佳設定仰賴多候選及 GPU | 研究初始化與修補介面的直接起點，且必須保留不使用它的對照 |
| Gap-aware reranking，公開研究程式標示 IEEE Access | 在相同候選池比較 raw、gap-aware 與 oracle；揭示選解規則本身可影響結果 | 是選解改進，無法補回候選池內沒有的 topology；報告的完整 benchmark 與預設短驗證不同 | 必須納入選解相關文獻，不能主張首次處理未知參考值或首次重排序 |
| AlphaChip／Circuit Training | RL 用於晶片 macro placement，具實際晶片設計背景 | 需另設本題自由形狀、接觸與限制動作；原任務訓練及 downstream 評估成本不同 | 說明 RL 背景，沒有證據要求本研究必須採 RL |

來源：[B*-tree 原論文](https://doi.org/10.1145/337292.337541)、[PARSAC 原論文](https://arxiv.org/html/2405.05495v3)、[Huang 等](https://arxiv.org/html/2610.34046v1)、[ChipDiffusion 正式論文](https://proceedings.mlr.press/v267/lee25y.html)、[FlowPlace 作者程式](https://github.com/lamda-bbo/flowplace)、[MacroDiff+](https://arxiv.org/abs/2605.16451)、[DiffPlace](https://arxiv.org/abs/2510.15897)、[Trinity](https://arxiv.org/abs/2610.04957)、[reranking 公開研究](https://github.com/shankch/rerank_floorplan)、[AlphaChip 原論文](https://www.nature.com/articles/s41586-021-03544-w)及[作者增補](https://www.nature.com/articles/s41586-024-08032-5)。

### 3.1 與目前實作最接近的解析式方法

Huang 等人的 SOCP 已使用水平／垂直 constraint graph、grouping 接觸、邊界等式及 MIB 共用形狀變數。本文不能把這些項目列為自己的首次發明。其面積 cone 表示 `w_i h_i >= A_i`，是面積下界；本題要求的 ±1% 面積上界與後續接觸保持，需要另外核對。這只指出移植時必須驗證的條件，不能據此斷言原論文輸出不合法。[第 3.3 節](https://arxiv.org/html/2610.34046v1)

原文表 2 的 `intel_lite120`：其方法 HPWL 1418.14、面積 34628.26、67.60 秒；該文 PARSAC 為 3065.15、43086、349.43 秒，另有 6 次限制違規。這能支持解析式方法值得比較，不能直接轉成目前公開驗證的勝負。摘要的「線長降低 90%」與表格 Ratio 採用的分母也不宜混讀；本文採用可直接核對的表格值。[原文表 2](https://arxiv.org/html/2610.34046v1)

### 3.2 Trinity 給的證據與沒有給的證據

Trinity 適合這項分析的原因，不只在生成器。其公開 legalizer 將初始幾何轉為相對關係、建立接觸樹，以 LP packing 並嘗試形狀調整；這些階段有清楚介面，可逐段量測。但作者已列出 legalizer 的面積與軟違規損失為限制，改善 legalizer 本身是作者已指出的方向；研究仍須提出具體機制與對照。[legalizer 文件](https://github.com/Kohaku-Lab/Trinity/blob/51334c5701945fd31f7b7f6797c85f2cb7098a6a/docs/legalizer.md)

作者也清楚界定：其他 diffusion 方法是移植到 FloorSet 並依共同訓練配方比較，不是復現它們原始 benchmark 的完整系統。因此，不能寫「Trinity 已全面證明勝過這四篇方法」。[原文限制 P](https://arxiv.org/html/2610.04957v1)

資料上，Trinity 的訓練轉碼會從訓練標籤重建 MIB 分組，並保留固定的 12,000 筆 dev；這是訓練資料處理，不能在測試時用未知形狀重建分組。新增測試集也應避開模型訓練來源，或明確標成「對修補程式未見、對預訓練模型是否未見尚未確認」。[資料文件](https://github.com/Kohaku-Lab/Trinity/blob/51334c5701945fd31f7b7f6797c85f2cb7098a6a/docs/data.md)

### 3.3 指定對話中十二類方法，如何縮成有理由的實驗集合

已讀取指定對話最後兩個回答。十二類是整理求解機制的實用分類，彼此有交集；不代表必須把十二種原始程式直接丟進本題排名。文獻涵蓋範圍與實驗集合應分別交代。以下的「移植需求」是依本題規格作的分析，不能當成已實測的失敗結果。

| 求解機制與代表 | 與 Problem C 的關聯／選擇理由 | 原始程式直接跑本題會缺什麼 | 本研究採取的比較方式 |
| --- | --- | --- | --- |
| 幾何建構：OPC | 切割可直接產生精確面積及接觸，可檢查生成式起點是否必要 | 切割拓撲限制形狀與排列；也需檢查預放及非負座標 | 原程式關閉可選參考檔讀取，已跑 100 題，另記 Q&A 座標問題 |
| 階層式分割：DeFer | 遞迴分割與 shape curve 對降低搜尋成本有價值；含 hard／soft blocks | 原文先取得 slicing 布局，再壓縮為 non-slicing；不能誤寫成只能輸出 slicing。跨分區群組、MIB 與預放約束須額外建模 | 文獻對照；本次未取得可核對、可直接執行本題的作者套件，不用自行仿寫冒充復現 |
| 限制感知搜尋：PARSAC | 已針對邊界、群組、預放設計 CA-SA，代表強於教學 SA 的傳統搜尋 | 原生整數幾何及缺少競賽介面；現成介面未提供同步 MIB 形狀擾動 | 最新轉接保留完整降溫並補同步 MIB 形狀操作，跑序列 20k／100k 步；舊形狀鎖定短跑只作歷史紀錄，不代表完整原論文 |
| 黑箱最佳化：WireMask-BBO | 不依賴預訓練模型，透過黑箱搜尋及 wire mask 尋找放置結果 | `utils.py` 的 greedy placer 接收固定寬高與固定網格；原生 HPWL 按 net 極差累加，本題另有 net 權重。預放、自由形狀、群組及 MIB 均需轉接 | 保留為後續非學習起點；須先定義加權 mask、形狀及限制轉接，不能把固定正方形的簡化版稱成完整本題基線 |
| 精確最佳化：MILP／SMT | 小鄰域可求較強解、建立局部下界與檢查假說 | 自由形狀的 `w*h=A` 並非線性限制；MILP 通常須固定／離散化形狀或改用非凸模型。逾時解不是全域最優證明 | 優先用小鄰域／固定形狀精確對照；不預設全題 120 塊可在相同秒數完成 |
| 物理模型：PeF | 原文直接最佳化 soft-block 寬度，並以 constraint graph 合法化，與形狀／合法化介面相關 | 固定外框與原文限制集合不同，須增加本題接觸及 MIB 定義 | 文獻與公式對照；本次未核實可執行本題的作者程式，沒有本機分數 |
| 解析式：Huang 等 SDP／ALM／SOCP | 最接近目前幾何後端，已處理 constraint graph、接觸與共用形狀 | 固定 IO 外框、長寬比與多次試驗選解協定不同；需核對精確面積還原 | 必讀且必比較公式；沒有公開程式時不能用自寫 SOCP 宣稱復現整篇 |
| 投影：Per-RMAP | 重設方向減少投影循環，並以 superiorization 擾動縮短線長；可借鏡可行性與品質的交替改善 | 原問題及 I/O assignment 可移動 pin；本題 pin 固定。原始示範不能自動涵蓋自由形狀、MIB 與群組接觸 | 文獻對照；區分 ISEDA 2023 的 Per-RMAP 與後續延伸版本，不混寫其成績 |
| 直接預測：GraphPlanner／Alpha-FloorPlan | 可檢查「一定需要多步生成」這個假設；Alpha 直接對應本題且有凍結權重 | GraphPlanner 作者出版頁並未提供可直接用於本題的模型；不能拿同名 LLM／室內平面圖 repo 代替 | 本機優先跑 Alpha 的公開競賽入口；它代表另一種直接預測設計，不是 GraphPlanner 原論文復現 |
| RL 直接決策：MaskPlace | legal mask 與 wire mask 示範如何在動作層面避免重疊 | 原始固定尺寸、網格及 benchmark 不同；查核 tree 未附 `.pt/.pth/.ckpt`，`PPO2.py` 的 `load_model_path=None`，開 `--is_test` 不會自動載入受訓策略 | 不用隨機權重跑弱結果冒充 RL；先修改 state/action/reward 並訓練、把訓練預算納入，才具比較意義 |
| RL 引導搜尋：CORE | EA 保持排列多樣性，RL 改善 B*-tree 操作，可檢驗 topology 搜尋的潛力 | 原始 MCNC／GSRC `.block` 為已知尺寸；預設每電路執行 10,000 訓練 epochs，查核 tree 未附凍結策略。本題還要補限制動作與 soft shape | 列為需要新訓練的移植研究；不能只呼叫未訓練 agent 或其純 SA 就說跑過 CORE |
| 生成式：Trinity | 本題資料、位置與形狀、限制條件及公開權重直接相符，適合固定起點做修補消融 | 多候選與參考指標使用須修正；公開小模型與論文最佳設定不同 | 已跑輸入限定的 LP 轉接及相同候選的幾何改進；保留非 Trinity 對照決定它是否值得使用 |

原始來源：[DeFer 作者論文](https://home.engineering.iastate.edu/~cnchu/pubs/c50.pdf)、[WireMask-BBO 程式](https://github.com/lamda-bbo/WireMask-BBO/blob/39ea1722d7c1be34c2cc5c8c1904ef40a571c14b/utils.py)、[PeF 原文](https://arxiv.org/abs/2210.03293)、[Per-RMAP 2023](https://arxiv.org/abs/2304.06698)、[後續延伸](https://arxiv.org/abs/2406.03165)、[GraphPlanner 作者出版頁](https://ephonic.github.io/publication/2022-01-01-Graphplanner-Floorplanning-with-graph-neural-network)、[Alpha 競賽入口](https://github.com/ZFTurbo/Alpha-FloorPlan/blob/9ae9048a23f26fcc956116e66322e7b1a6c52b4c/op_src.py)、[MaskPlace 訓練／測試入口](https://github.com/laiyao1/maskplace/blob/9c7b72fa825eb989a974931fed9114674954c50c/maskplace/PPO2.py)、[CORE 實際訓練入口](https://github.com/yeshenpy/CORE/blob/458c9d54e0e8cc8f926540253c10eeadd5ddfdfe/CORE.py)。

實驗集合因此優先涵蓋：**Astra（圖結構與連續最佳化）、OPC（切割建構）、PARSAC（限制感知搜尋）、Alpha（直接預測）、Trinity（生成及修補）**。這是依題型、機制差異、可取得程式／權重與可交付預算作的選擇，不是對其他方法作劣勢排名。每新增一個方法，都要先確認轉接是否仍保留其主要能力。

## 4 公開參賽／題目實作

以下來源是作者公開的程式或報告。除後續明列的本機重跑外，數字均是作者報告；不推定這些帳號的正式參賽名次。

Astra 在本文指 [kai-rayward/astra-floorset](https://github.com/kai-rayward/astra-floorset) 這個同題公開求解器，主要包含圖嵌入、連續最佳化與 LP 修補。本節的專案名稱是實測基線；不把 repo 名稱當成新的演算法類別，也不把公開程式自動當成已發表論文。

| 公開實作 | 方法與作者報告 | 值得研究的限制及復現條件 |
| --- | --- | --- |
| Astra | 圖嵌入、連續最佳化、稀疏 LP 與接觸修補；公開 100 題成本 **1.073634344**、100/100、CPU 平均 0.453957 秒 | 直接的非神經強基線；使用訓練資料擬合的統計先驗，不能稱完全無學習資訊。依賴指定 SciPy 私有介面；作者的 beta 估算以公開題配 hidden 中位數，不能當 hidden 成績 |
| Lawrence-eth OPC v32 | 精確面積切割、連線導向排序及保持限制的微調；成本 **1.615379**、100/100、作者 paired 平均 0.196 秒 | 形狀由切割結構決定，能減少空白及群組接觸問題；結構可能限制線長最佳化。程式有可選的參考指標檔案讀取路徑，本次轉接明確關閉 |
| Alpha-FloorPlan | 直接 Graph Transformer、精確面積參數化、多 checkpoint、Adam 精修與 push-out 合法化；競賽入口約 **1.1674**、100/100、平均 1.90 秒 | 已證明不必使用 diffusion 才能產生可用起點；作者另列較慢的本地設定，不能混成同一筆成績。README 仍用 fixed-outline 描述，規格應以官方為準 |
| ShanLin 的 GNN 實作 | GNN 初始布局後接合法化、LP、SA；成本 **3.258741**、100/100、約 1.951 秒，模型前處理與推理 13.73 ms | 中間相對位置準確率不是最終布局成本；瓶頸可能在生成、轉換與搜尋的組合，不能只因 GNN 前向快便判定整套快 |
| FloorSet-Flow | Pair-biased DiT、flow matching、物理微調、best-of-16 及後處理；成本 **1.2629**、100/100、約 5 秒 | 與 Trinity 同屬直接相關生成方案，會弱化「只有 Trinity 適合」的說法；TTA 需同步處理 pin、預放與邊界 bitmask；不同硬體時間不可直比 |
| cadc1030 公開套件 | 統計先驗、平行多起點、LNS、固定 topology 的 sequential LP healing | 已涵蓋「多 topology 加連續最佳化」。主要 C++ 搜尋器只公開 binary，缺完整 source，難在本機 Windows 逐項消融；不能編造其內部 move 規則或未報分數 |
| Gap-aware reranking capsule | FloorSet-Lite **1.40228**、100/100；相同候選池 raw **1.42551** → gap-aware **1.40228**，有離線 oracle 對照 | 是可重用的實驗設計：固定候選池才能隔離選解貢獻。預設 capsule 只做短驗證與重建既存圖表，不等於重新跑過完整 100 題 |
| Orlando 的解析式／skyline 實作 | quadratic placement、群組預打包、skyline 合法化，另有 SP、RL 路徑 | 方法文件仍寫 `exp(n)` 權重，其歷史總分不列入目前 `exp(n/12)` 比較；需重跑原始官方評分器 |
| Andy-yubao E169 | 生成與強化後處理、CUDA Graph；自建 dev2000 有低成本報告 | README 明確是 **no-MIB** 評估，公開 repo 未附可直接取得的凍結權重；不能把該數字當本題完整限制上的 100 題成績 |

各列來源：[Astra](https://github.com/kai-rayward/astra-floorset)、[OPC](https://github.com/Lawrence-eth/opc-eda-2026)、[Alpha-FloorPlan](https://github.com/ZFTurbo/Alpha-FloorPlan)、[GNN](https://github.com/ShanLinllllll/The-FloorSet-Challenge-Data-Driven-SoC-Floorplanning)、[FloorSet-Flow](https://github.com/volatu/floorset-iccad2026)、[cadc1030 方法](https://github.com/browncheng5715/2026-ICCAD-Contest-Problem-C---The-FloorSet-Challenge-Data-Driven-SoC-Floorplanning-/blob/main/cadc1030/README.md)、[reranking 對照紀錄](https://github.com/shankch/rerank_floorplan/blob/main/code/revision_study/README.md)、[Orlando 方法文件](https://github.com/orlando1207/ICCAD2026-EDADAU/blob/main/FloorSet/iccad2026contest/analytic_legalizer/CURRENT_METHOD_AND_IMPROVEMENTS.md)、[E169 規格](https://github.com/Andy-yubao/iccad2026-problem-c/blob/main/solver/README.md)。

### 4.1 官方前三名與公開實作不可混為一談

官方最後公布的隱藏測試結果如下；這些是正式競賽結果，不是本工作區可直接重跑的公開題目比較。

| 隊伍 | Final 隱藏題總成本 | 100 題總耗時 |
| --- | ---: | ---: |
| 第一名 cadc1087，國立臺灣大學 | 0.7495 | 28.20 秒 |
| 第二名 cadc1088，元智大學 | 0.7530 | 25.17 秒 |
| 第三名 cadc1052，國立陽明交通大學 | 0.7573 | 31.07 秒 |

官方簡報沒有揭露這三隊的完整方法及可核對的逐題最終輸出；本次按隊號檢索也未建立可驗證的完整開源實作對應。故不能猜測它們都用 Trinity、都是 SA，或把其他 GitHub 專案當作得獎方法。Huang 等人的作者與優等隊伍 cadc1051 名單重合，但該論文的 11 題實驗也不能自動代表該隊 Final 提交版本。[官方名單](https://www.iccad-contest.org/2026/Winners.html)、[官方簡報](https://docs.google.com/presentation/d/1bCZjtqhRrpI9rVWQosctad_-6BBl6i9E/edit)

## 5 歷史流程消融與探索性測量（不作跨方法速度結論）

下圖只比較本工作區同一個模型的流程；外部作者不同硬體、不同協定的數字沒有混入。

![相同 d192 生成候選下的幾何流程比較](../results/related_methods_review/controlled_geometry_comparison.png)

| 同一公開 100 題、R=1 | 加權成本 | 官方硬限制合法 | 證據意義 |
| --- | ---: | ---: | --- |
| d192、1 候選、8 生成步、0 refiner，接 input-only LP 轉接 | **2.094535493** | 100/100 | 本次新增的對照；不是原論文最佳復現 |
| 同起點，聯合幾何最佳化、關係約簡及硬路徑修補 B | **1.082592313** | 100/100 | 一組後端與修補改動的流程比較 |
| B 再加條件式精確面積修補 C | **1.040966961** | 100/100 | 單一修補模組的直接消融 |

LP 對照與 C 的 100 份原始生成陣列逐元素完全相同，排除了模型不同及抽到不同起點的解釋。LP → C 加權成本降低 **50.30%**，逐題為 96 改善、1 相同、3 退步；這是多個後處理變更的合併效果，不是單一技巧的貢獻。B → C 降低 **3.84%**，5 改善、95 相同、0 退步，才是較乾淨的單一模組證據。[稽核數據](../results/related_methods_review/audit.json)、[原始候選核對](../results/related_raw_pair_audit.json)

這 3.84% 的效果有明顯集中性：**111-block 一題約貢獻 91.55% 的加權改善**；其餘改善在 23、39、79、95 blocks。這與大案例權重較高及該題確有面積還原失敗的診斷一致，也限制了結論：目前證據支持針對某類失敗的有效修補，尚不能稱為在各類設計上普遍改善。[改善集中度](../results/related_methods_review/exact_area_gain_concentration.json)

現有 C 在 51 題無軟違規，49 題仍有軟違規。原始官方 CLI 已重跑得到相同逐題成本。這支持「目前流程在這份開發資料上改善」，不能支持「已解決所有限制」「比全域最佳只差 4.1%」或「已超越得獎隊伍」。公開 100 題已用於反覆開發，不能當獨立最終測試。[官方入口驗證](../results/official_entrypoint_val100/verification.json)

### 5.1 先前 Windows 公開基線探索（最新比較見文首）

以下都使用本工作區原始 Intel 評分器與同一公開 100 題，沒有修改輸出幾何。它們是來源固定後的 Windows CPU 移植測量；不是完整重現作者硬體及所有套件版本，也未強制各法具有相同 core-seconds 或候選預算。

| 固定來源實作 | 本機加權成本 R=1 | 官方硬限制合法 | 額外非負座標通過 | 軟違規為零的題數 |
| --- | ---: | ---: | ---: | ---: |
| Astra，原演算法及來源預設 | **1.087336653** | 100/100 | 100/100 | 38 |
| OPC v32，關閉可選參考檔案讀取 | **1.615378775** | 100/100 | **99/100** | 0 |
| Alpha 公開競賽入口，1 checkpoint、400 Adam 步 | **1.164348327** | 100/100 | **99/100** | 15 |
| PARSAC 序列 CA-SA，2,000 步加共同 joint repair | **7.211965581** | 100/100 | 100/100 | 0 |
| 現有 Trinity d192 加幾何流程 C | **1.040966961** | 100/100 | 100/100 | 51 |

Astra 作者報告 1.073634344，本機得到 1.087336653，約相差 1.28%；本次不能宣稱精確復現其發布成績。其 SciPy 為同版 1.18.1，但 NumPy、PyTorch、作業系統及其他版本並未全部相同，這些都是需進一步排查的差異，尚不能判定是哪項造成差距。C 對本機 Astra 的逐題結果為 64 改善、12 相同、24 退步，加權成本低約 4.26%；這是固定開發集與設定的比較，不是全面支配或等預算勝出。[Astra 本機結果](../results/related_astra_input_only_val100/official_result.json)、[來源與環境紀錄](../results/related_astra_input_only_val100/public_baseline_provenance.json)

OPC 的 23-block 案例出現最低座標約 **−48.95915**；本版官方程式仍判其硬限制通過。因此表中區分原始 evaluator 的合法率與 Q&A 非負要求。這筆成本是原輸出的觀察值，不能把它當完整符合 Q&A 的基線；要作正式比較，需先修正並重新量測。此結論限定本次固定來源與移植環境，不推定作者其他版本也有相同問題。[OPC 本機結果](../results/related_opc_input_only_v3_val100/official_result.json)、[獨立座標稽核](../results/related_methods_review/audit.json)

Alpha 本次跑的是作者的**競賽入口**，不是 README 中較慢的多 checkpoint 本地設定。除保護呼叫者 tensor 的複製外，未更動原演算法，並使用作者指定的單一公開權重。76-block 題最低座標約 **−11.43017**；其原輸出也不能稱為完全符合 Q&A。本機成本接近作者競賽入口約 1.1674 的報告，仍不宣稱跨平台逐點完全復現。[Alpha 結果](../results/related_alpha_contest_val100/official_result.json)、[程式及權重來源](../results/related_alpha_contest_val100/public_baseline_provenance.json)

PARSAC 是明確標記的**本題移植實驗**：單 worker、100 階段降溫、加權 nets、取消固定外框；可相容 MIB 先共用並鎖定形狀，後接共同幾何修補。它缺少原論文的同步 MIB 形狀操作，也沒有完整平行搜尋，故 7.21197 不能作為「PARSAC 這類方法不適合」的證明。另在相同 21／60／120 模組三題增加至 100,000 步，成本由短跑的 2.16560／5.65786／8.07666 改善為 1.35211／3.35939／5.51571，顯示搜尋預算確實影響結論。這三題的加權成本為 5.500204，不能與整份 100 題總成本直接排名。[短預算 100 題](../results/related_parsac_staged2k_val100/official_result.json)、[較長預算三題](../results/related_parsac_staged100k_smoke/official_result.json)、[轉接限制](../results/related_parsac_staged2k_val100/public_baseline_provenance.json)

程式查核另外找到 PARSAC 原生 `BlocksTouching` 使用含端點的不等式，角落接觸會被判成同一群；本題 polygon union 要有邊接觸。以兩個單位方塊 `(0,0,1,1)` 與 `(1,1,1,1)` 比較原始碼判定式與原官方 checker，前者相接、後者 grouping 違規為 1。這是可確認的語意差異；目前尚未量化它占實際分差的比例。診斷是「依原始碼計算判定式」，不是宣稱另呼叫了 native 引擎。[語意診斷](../results/related_methods_review/contact_semantics.json)

為建立符合非負要求的可比幾何，另對 Alpha 與 OPC 唯一的負座標題做輸入限定的共同修補：保留尺寸與預放錨點，修正無法容納於非負區域的相對關係，再解最小位移 LP。其餘 99 題原輸出不變，使用原官方函式重評全部 100 份幾何，結果如下。這是**已跑完原始方法後的離線幾何重評，不是重新量測 100 題推論時間**；兩個改變案例也另用實際修補入口重跑核對。

| 原公開實作加共同非負／關係修補 | 100 題成本 R=1 | 官方硬限制及非負座標 |
| --- | ---: | ---: |
| Alpha + QA 修補 | **1.164839845** | 100/100 |
| OPC v32 + QA 修補 | **1.615413367** | 100/100 |

修補後並非原作者演算法的原始分數；76-block Alpha 的成本由 1.60976 升至 1.85020，23-block OPC 由 2.81130 升至 4.21273。更簡單的「不換關係、失敗就擺到備用行列」修補還會進一步惡化品質，紀錄另存，沒有選來代表原方法。這再次說明合法性修補本身需要研究，不能只修到合法就假定保留品質。[Alpha 幾何重評](../results/related_alpha_contest_val100_nonnegative_topology_audit/quality_audit.json)、[OPC 幾何重評](../results/related_opc_input_only_v3_val100_nonnegative_topology_audit/quality_audit.json)、[重評程式](../scripts/audit_nonnegative_repairs.py)

單次 `solve()` 累計時間：Astra 131.43 秒、OPC 58.69 秒；C 既有研究測量 113.26 秒、原始 CLI 重跑 107.52 秒。本次在外部基線後再重跑凍結 C，耗時 **115.06 秒**，100 題成本及輸出位置皆與既有 C 完全一致。部分工作同時有資料處理與環境準備，原生執行緒設定也不同，這些時間僅供復現紀錄，不據此主張加速倍率。這項缺口已由文首的 Linux 單核心三輪比較補做；本段舊時間仍只作歷史紀錄。[凍結流程重跑](../results/related_current_frozen_val100/official_result.json)

### 5.2 已觀察到的失敗機制

| 觀察 | 已有證據 | 為什麼導向該修正 |
| --- | --- | --- |
| 面積下界鬆弛後，再把矩形縮回精確面積，會拆開接觸 | 111-block 診斷中，11 塊內部面積超過目標 1%；最大約 2 倍；還原後明顯群組間隙由 1 增為 7 | 只把重疊消掉不夠；修補必須一起考慮精確形狀與接觸 |
| 相對關係與預放錨點衝突 | 84-block 案例有路徑推得最小 x=75，但不可移動的錨點在 x=74 | 調 LP 容忍度無法修正結構矛盾，須改動衝突的相對關係 |
| 近似接觸被離散 checker 判成未連通 | 既有 exact-contact 消融在 55 題改善、0 題退步 | 使用官方判定尺度檢查實際接觸，不能只看平滑 loss |
| 固定相對關係後，連續最佳化只能搜尋其中一個子空間 | 程式中的非重疊方向與接觸樹來自初始幾何 | 跨排列搜尋是合理下一步；能否勝過重新抽樣或 SA 尚待實驗 |

來源：[面積與接觸診斷](../results/area_projection111.json)、[錨點路徑診斷](../results/diagnostic84_geometry.json)、[接觸修補結果](../results/trinity_joint_d192_contacts_val100/analysis.json)、[目前實作](../solvers/joint_socp.py)。最後一列的效益是研究假說，不是已量測的全方法瓶頸占比。

另以相同限制標記重新拆解各類違規，各流程的相對違規值均與官方逐題紀錄一致：

| 本機流程 | Boundary 違規次數 | Grouping 違規次數 | MIB 違規次數 |
| --- | ---: | ---: | ---: |
| 同 d192 起點的 LP 轉接 | 495 | 164 | 0 |
| 幾何流程 B | 41 | 92 | 0 |
| 精確面積流程 C | 24 | 72 | 0 |
| Astra | 80 | 107 | 0 |
| OPC v32 原輸出 | 323 | **55** | 126 |
| Alpha 競賽入口原輸出 | 76 | 122 | 0 |
| CA-SA 短預算移植 | 1648 | 816 | 1 |
| C 加完整線長 LP | 24 | 65 | 0 |
| C 加固定中心排序 LP | 24 | 68 | 0 |

C 還有 42 題發生 grouping 違規、20 題發生 boundary 違規，兩者可出現在同題。這支持優先研究群組接觸與周邊相對排列；MIB 在此開發集已無違規，尚無理由先投入新的 MIB 學習模型。OPC 的 grouping 次數比 C 少，也提示切割建構的接觸結構值得借鏡。這些是違規次數，並非各項分數損失占比，仍要考慮每題分母與權重。[分類稽核](../results/related_methods_review/soft_components.json)

### 5.3 由程式缺口提出假說，再保留正／負結果

指定對話提到目前凸目標未直接最佳化完整帶權 HPWL；本次已逐行確認並實作對照。這是**目前流程的實作缺口**，不是「整個領域沒有人最佳化線長」的文獻缺口；Astra、既有 LP 與其他方法早已處理線長。

| 實驗 | 為什麼這樣做 | 100 題成本 R=1 | 相對原流程 C 的逐題結果 |
| --- | --- | ---: | --- |
| 原流程 C | 固定比較起點與後端，避免混入新模型 | 1.040966961 | 對照 |
| 聯合 SOCP 加線長項，權重 1 | 直接檢驗漏掉 HPWL 是否為主要原因；以同一候選的線長正規化，不用參考值 | **1.076388349** | 57 改善、23 相同、20 退步；加權成本反升約 **3.40%** |
| C 後加固定形狀線長 LP | 保留原有可行解；形狀不變、限制在原外框內、保留群組接觸及已滿足邊界，只接受可證的品質改進 | **1.035647106** | **42 改善、58 相同、0 退步**；加權成本下降約 **0.51%** |
| C 後加固定中心排序 LP | 限制中心所在順序區域，省去逐 net 距離變數，以較小搜尋範圍交換較小模型 | **1.038338870** | **42 改善、58 相同、0 退步**；加權成本下降約 **0.25%** |

兩項實驗與 C 的原始生成陣列均逐題完全相同；固定形狀 LP 的 100 份進入精修布局，也與凍結 C 的最終輸出逐元素相同。三者全部通過官方硬限制及非負座標檢查。LP 接受 63 份物理指標改善，其中部分因官方正相對 gap 截斷而不改變最終成本，不能把 63 全稱為官方分數改善。[受控稽核](../results/related_methods_review/wire_study.json)

直接加線長失敗的一個具體案例是 110 模組題：線長 gap 從約 `0.0000224` 降至 `−0.005914`，但軟違規從 `0.018868` 升至 `0.056604`，成本反由 1.03847 升至 1.11986。111 模組題則同時惡化線長、面積與接觸，貢獻約 0.035323 的加權成本增加。這支持「改善中間目標不等於改善合法化後成本」的研究問題，尚不能把失敗唯一歸因於某一個內部步驟。[逐題結果](../results/related_wire_weight1_val100/per_case.csv)

完整線長 LP 也不是完成的答案：本次增加約 92.02 秒建模、求解及檢查時間，79 題 LP optimal、12 題 infeasible、9 題未取得解。失敗時保留 C。求解器的 1,000 ms 限制只涵蓋求解，不是整個精修函式的端到端上限。數值接觸與嚴格線性限制仍需核對，不能宣稱所有子問題都成功求解。

因此另實作固定中心排序的版本：在每一軸保留 block／pin 中心順序後，帶權絕對距離在這個區域內可寫成線性目標，只需相鄰排序限制，省去每條 net 的距離輔助變數。代價是搜尋區域更小，須實測品質與時間取捨。這些線性建模與 Pareto 接受條件是既有數學工具；本次貢獻仍應定位為有失敗分析與消融的初步研究實作。

固定中心排序版本的 100 份精修前布局同樣與 C 完全相同；模型最多 244 個變數，本次附加 LP 函式累計 32.40 秒，84 題 optimal、16 題 infeasible 並保留原解，沒有求解逾時。其官方品質改善較完整 LP 小；兩版都不能只因成本下降便宣稱正式時間敏感分數更好。本次有並行的研究執行，各方法的執行緒與配置不同，所有時間只作資源紀錄，不據此報加速倍率。固定提交入口仍維持已驗證的 C；新資源控制比較已完成，未見資料的品質驗證則另外進行。

整套程式已通過 **47 項測試**，涵蓋載入器、獨立凸模型等價、輸入契約、幾何限制及原解保留；完整線長 LP 原型另通過 23 個獨立合成幾何案例，皆合法、非負且不改動輸入。合成測試只驗證工程穩健性，不代替 FloorSet 未見資料的品質證據。[合成結果](../results/wire_pareto_synthetic23/summary.json)、[驗證紀錄](../results/related_methods_review/validation.json)

程式：[可開關線長 SOCP](../solvers/native_socp.py)、[固定形狀 LP](../solvers/wire_compaction.py)、[完整 LP 實驗入口](../solvers/joint_wire_polish.py)、[固定中心排序入口](../solvers/joint_wire_ordered.py)。第一次完整 LP 測試曾選錯入口，已標記 `INVALID_RUN` 並排除；表中的結果只使用修正後 `related_wire_pareto_v2_val100`。

![固定起點下的線長目標與精修消融](../results/related_methods_review/wire_objective_ablation.png)

### 5.4 Astra 接共用幾何核心：檢查 Trinity 是否必要

另實作不載入 Trinity 模型的 Astra 起點版本，沿用 C 的 joint／exact-area 幾何核心。為避免把已合法的布局修壞，只有修補結果通過輸入可計算的品質證書才替換原解。這是「Astra 加共用核心及原解保留」的完整移植版本，不是原 Astra 作者發布的系統。[實作](../solvers/astra_joint_exact.py)、[來源與設定](../results/related_astra_guarded_common_val100/public_baseline_provenance.json)

其 100 題全部通過官方硬限制及非負座標檢查，成本 **1.078498450**。同一次執行中保存的 Astra 原解成本為 **1.085102216**；經證書選擇後 **12 題改善、88 題相同、0 題退步**，約改善 0.61%。原始參數的 dtype、padding 及數值直接複製傳遞，未用重建的 float32 輸入取代，也未把參考線長或面積交給選解程式。[逐題配對稽核](../results/related_astra_guarded_common_val100/paired_start_audit.json)

跨執行仍須保留限制：本次 Astra 起點與先前單獨執行的 Astra 只有 3/100 布局逐元素完全一致，差異原因尚未隔離。因此不能把先前的 1.087337 直接當成同起點消融；上面的改善以同次執行保存的 1.085102216 為基準。最初另有重建輸入的轉接試驗，已標為非受控版本，沒有拿它作初始化優劣的證據。

這個結果支持「幾何修補不只能接生成模型」，並提供保留原解的重要對照。這段歷史比較只涵蓋 Astra 單起點；文首已加入四起點，結果顯示它是品質更強的基線。不能推論生成模型普遍必要。起點選擇仍應接受獨立資料與同預算前緣的檢驗。

## 6 研究缺口必須縮到哪裡

不能主張「現有方法都不支援限制」：PARSAC、Trinity、解析式論文及公開參賽程式已處理多種限制。也不能主張「尚無人把學習與最佳化結合」或「尚無人對候選重排序」。

目前較有依據的具體問題是：**在只有競賽允許輸入、固定計算預算下，生成或解析式起點經過形狀合法化時，如何避免精確面積還原破壞必要接觸，並只對受影響的小區域改變相對關係？**

這個問題可拆成三個可否證的假說：

| 假說 | 為什麼提出 | 公平對照 | 何時應否定或換方向 |
| --- | --- | --- | --- |
| H1：針對有面積鬆弛且有軟違規的候選，精確面積修補比單純縮放更有效 | 已有面積還原拆開接觸的診斷與 B/C 消融 | 固定起點與主流程，只開關精確面積模組 | 新資料下改善消失，或額外時間使正式時間敏感成本變差 |
| H2：只重建少量違規群組／衝突路徑的相對關係，比固定 topology 微調更划算 | 固定關係限制搜尋，且已有可定位的錨點衝突 | 相同時間下比較不重建、隨機小區域、依衝突定位、額外重新抽樣及短 SA | 定位法未優於隨機／短 SA，或成功率下降 |
| H3：Trinity 起點在經過相同後端後，仍比傳統起點有足夠品質／時間優勢 | 現有簡單 graph 起點弱，但這不能排除 Astra 等強基線 | 起點 × 後端交叉實驗，等時間比較 | Astra、解析式或切割起點達到相同或更好的前緣，則改用較合適起點 |

H1 已有公開開發集上的初步證據；H3 已增加 Astra 共用核心與原解保留的對照，公開設定的單核心品質／時間前緣已補做；H2 局部重建與 H3 共同核心的完整受限時間實驗仍待實作。即使三者得到改善，也仍需對照 Huang 等的接觸／面積公式、Trinity aspect pass、Astra 及 cadc1030 的形狀修補，才能判定是否形成新的學術方法。

## 7 尚待驗證的實作及擴充實驗（不影響已完成的資源比較）

### 7.1 最小可檢驗實作

保留一份已通過硬限制的 incumbent。從未滿足 grouping 的模組、邊界違規模組與預放衝突路徑產生小鄰域，限定變動數量與時間。只釋放該區域必要的左右／上下關係，提出少量替代接觸樹或重新插入順序，再用精確面積幾何流程求解。候選必須通過原始官方硬限制與額外非負檢查；選解只用輸入可計算的線長、面積、違規及時間。

先用可解釋的規則控制鄰域，是因為已有失敗診斷可供定位，而且能隔離「搜尋哪裡」與「如何解局部幾何」。若規則或短 SA 已達到同樣效果，便沒有先訓練 RL 控制器的必要。這是待驗證的實作提案，不保證一定改進。

### 7.2 必要比較矩陣

| 要回答的問題 | 必要實驗 | 原因 |
| --- | --- | --- |
| 改善來自模型還是後端 | Trinity、Astra／解析式、切割起點，各接原後端及共同修補 | 避免把強後處理的功勞全歸給 ML |
| 是否只是花更多時間 | 各法品質對時間曲線，例如每題 0.25、0.5、1、2、5 秒及一致的多核心上限 | 單一低成本結果不足以證明時間效率 |
| 何種限制受益 | 逐題分開記錄 boundary、grouping、MIB、面積、線長、fallback 與失敗原因 | 綜合分數可能掩蓋修了接觸卻增加其他損失 |
| 局部重建是否必要 | 相同額外預算給局部重建、Trinity 多抽樣及短 SA | 避免只和「完全不多做工作」比較 |
| 不看參考值會損失多少 | 對同一候選池離線重放 input-only、gap-aware 及 oracle 選擇 | oracle 僅作分析上界，不能進 solve |
| 是否只適合已開發的 100 題 | 從來源檔案層級凍結 dev／test，核對預訓練模型切分 | 抽樣新 ID 不足以保證模型沒看過來源 |

應報告官方 `exp(n/12)` 加權總成本、合法率、三種軟違規、未截斷線長／面積差距、每題時間分布、初始化時間、候選數、CPU core-seconds／GPU 時間。多次隨機搜尋使用固定的一組 seeds；不能事後只挑有利 seed。公開題與獨立測試分別報告，必要時以逐題 paired 差異或保留 block-count 結構的 bootstrap 表達不確定性。

在每個 block-count 各一題的公開集上，100–120 blocks 的 21 題合計約占 **82.64%** 權重，因此既要看整體總分，也要分層檢查較小案例與尾端失敗；只跑 21／60／120 三題不足以建立完整成效判斷。[本機權重計算](../results/related_methods_review/audit.json)

現有 1M 訓練資料壓縮檔已下載，但尚未重訓模型。若另抽其中資料來測試，應先依 Trinity 的 split seed 與來源追蹤訓練重疊；原始 MIB 與 MIB 修訂版本也要分開標示。無法證明預訓練未見時，仍可做「後處理未參與調參的新案例」測試，但應精確命名。

### 7.3 選解與時間的限制

現有品質接受界對兩個已合法候選，令 `r=max(1,W新/W舊,A新/A舊)`，可用 `r exp(2(V新−V舊)) <= 1` 作為不依賴未知正參考值的充分品質條件；這是保守的充分條件，可能拒絕實際較好的候選。它沒有包含額外執行時間，也不是首次處理候選選擇的證據。[實作與前提](../solvers/quality_bound.py)

例如尚未碰到時間折扣下限時，品質因子降低 3%，但耗時增加一倍，乘上的時間項約為 `2^0.3=1.231`，總成本仍可能變差。不能用 R=1 的品質改善直接聲稱競賽排名改善。沒有公開題的適用正式中位數時，可報明確標示的時間敏感度分析，不可把 beta hidden 中位數配到公開題當作官方結果。

## 8 每項選擇的理由與撤回條件

| 選擇 | 現在的理由 | 必須保留的替代方案／撤回條件 |
| --- | --- | --- |
| 先用 Trinity 公開權重 | 題型直接、能研究形狀、程式與權重可取得，省去先重訓才能檢驗幾何問題的成本 | 若共同後端下傳統起點更好，改用傳統起點；不以作者或會議名氣維持選擇 |
| 先用 Trinity 小模型 | 目前只有 CPU，且可固定較低生成成本分析後端 | 不能假定小模型的失敗等於旗艦模型失敗；GPU／多候選設定另列 |
| 保留強非神經基線 | Astra、切割法、PARSAC 都有與本題相關的能力 | 不用簡單 graph 初始器代表所有傳統方法 |
| 先研究面積與接觸的修補 | 已有具體失敗機制及單一模組消融 | 若獨立測試無收益，不能把開發集的 5 題改善當普遍結論 |
| 接著做小區域 topology 搜尋 | 可針對剩餘違規避免整題重做 | 必須勝過同預算的多抽樣／SA；LNS 本身不是新穎性 |
| 暫不先做大型新訓練／RL | 現有瓶頸可以先用固定模型與幾何對照檢驗 | 只有控制策略或生成起點成為量測瓶頸時才投入訓練 |

## 9 目前可以寫進備審的範圍

可以寫：針對已知問題完成文獻與實作比較、檢查競賽介面、沿用並註明 Trinity 公開權重、分析形狀還原與接觸破壞、完成幾何修補及公開開發集的受控消融，並提出具體後續假說。

不應寫：自主訓練出新模型、完整復現原論文最佳結果、首次使用 SOCP／LNS、全面擊敗現有方法、超越正式得獎者，或把目前分數稱為全域最適差距。既有程式檢查與 23 個合成壓力案例支持工程正確性，無法取代未見官方分布上的品質測試。

可直接使用的完整短稿另見 [備審研究敘述](ADMISSIONS_RESEARCH_STATEMENT.md)。

## 10 檢索與來源版本

檢索包含官方題目頁、Q&A、最終簡報與得獎名單、論文全文與作者頁、GitHub repository 搜尋與程式閱讀。主要 query 包括 Trinity floorplanning、FloorSet floorplanning、ICCAD 2026 floorplanning、Alpha-FloorPlan、SOCP floorplanning，以及前三名隊號。另以已找到論文的 references 追蹤相近方法。這是截至查核日的可核查範圍，不能保證涵蓋所有未索引、未公開或剛更新的工作。

僅有官方 FloorSet 複本或沒有可辨識新方法／實測證據的 repo，不重複列成獨立方法；本人的 `NSYSUTim/iccad2026-floorplanning-baseline-guide` 也不當外部文獻。

| 來源 | 本次查核固定版本 |
| --- | --- |
| Intel FloorSet | `62734a5c14fc50c963dfb994a02e6d4a67695aa1` |
| Trinity 程式 | `51334c5701945fd31f7b7f6797c85f2cb7098a6a` |
| Trinity 公開模型發布 | `06efa43c080bca1bf9712083ba7c2aee3863a1dd` |
| PARSAC | `bff459ba7cc4b71d3d78f016e146f9a71f5b62ab` |
| Astra | `b29f75112e2833b482db86175cb18c8234a6cd5d` |
| OPC | `1718513378918c2bb60b2adaeb2bf6668dbc6450` |
| Alpha-FloorPlan | `9ae9048a23f26fcc956116e66322e7b1a6c52b4c` |
| Alpha 本次單模型權重發布 | `7fb3af03c0b73568fa0c327d329a2f5399705592`；SHA256 `61ef52e30e8a3e4de197a46454485c0a1034df77094c55e57354c85e48901e08` |
| WireMask-BBO | `39ea1722d7c1be34c2cc5c8c1904ef40a571c14b` |
| MaskPlace | `9c7b72fa825eb989a974931fed9114674954c50c` |
| CORE | `458c9d54e0e8cc8f926540253c10eeadd5ddfdfe` |
| ShanLin GNN | `32f0a766ce8eabb4b8745b9d497fea0107cc22f8` |
| FloorSet-Flow | `e7b5e4e46a75c7e842f425e2693852a86c9e7338` |
| gap-aware reranking | `284b9679d6dcaf66d9a9c98f86fc8c370b6ecacd` |
| cadc1030 | `8f9301b5c56f04bd8d835ef142a0fd76856f48cd` |
| Orlando | `e2fe535ec042289f4470a341942440b276caedbd` |
| E169 | `6fe6977167fa5428ce71ab6b6ec9fde92b0d824e` |

數值稽核可執行 `python scripts/audit_related_methods.py`。它重算已存逐題結果的加權總分、比較原始候選及開發集消融，不會執行求解器或修改評分器。來源文字、原論文與檢索快照存於 `tmp/research/related_work_sources/` 及 `tmp/research/related_work_pdfs/`；最後可引用的證據以原始來源連結及 `results/` 紀錄為準。

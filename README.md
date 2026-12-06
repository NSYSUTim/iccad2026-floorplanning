# 最新研究與 AI 審查入口（2026-12-07）

請先閱讀 [AI_REVIEW_START_HERE.md](AI_REVIEW_START_HERE.md)。新的[資源控制比較報告](research/results/fair_comparison/REPORT.md)列出原公開 100 題的品質與實測時間；[比較協定](research/docs/FAIR_COMPARISON_PROTOCOL.md)說明設定選擇、計時範圍及解讀。品質為本機 R=1，並非正式競賽排名。

---

# ICCAD 2026 Problem C：研究現況與題目導讀

**最新研究快照（2026-12-06）**：請先讀 [研究摘要／給其他 AI 的審查說明](RESEARCH_BRIEF.md)，再看 [最新程式與重跑說明](research/README.md)。

- 最新固定求解器：[optimizer.py](research/optimizer.py)；模型沿用 Trinity d192，新增幾何最佳化與修補，沒有重訓模型。
- 公開驗證 100/100 硬限制合法，官方本機成本 **1.0409669612436605**；51 題軟限制全滿足，49 題仍有違規。
- 相同模型的精確面積修補對照：**1.082592 → 1.040967**，5 題改善、95 題相同、0 題退步。
- [官方入口驗證](research/results/official_entrypoint_val100/verification.json)、[完整逐題結果](research/results/joint_exact_native_val100/official_result.json)、[對照圖](research/results/figures/layout111_exact_area.png)。
- **尚未證明追平或超越競賽前三名。** 目前是公開驗證集、CPU、本機 R=1；前三名是隱藏測試集、官方 A100、正式時間因子。總分與總時間不能還原逐題中位數。
- 官方提供 1M 訓練、100 公開驗證與 100 隱藏測試；目前主要評估範圍是公開 100 題，不是資料總共只有 100 題。

以下保留早期官方 SA 三題導讀，與上面的最新研究成果分開閱讀。

---

# ICCAD 2026 Problem C：從輸入資料讀懂 B*-Tree + SA

這是一份中文入門導讀，搭配 **Intel 官方 B*-Tree + 模擬退火（SA）範例的實際結果**。
從「一筆案例是什麼」開始，逐步解釋輸入、輸出、限制、搜尋方式與結果圖。
這裡只收錄官方範例的 3 筆公開驗證案例；這是獨立的學習與結果整理 repo，並非 Intel 官方 repo。

## 依序看這四個部分

1. [從題目、模組、輸入與輸出開始](docs/01-problem-and-inputs.md)。先搞懂圖中的每一塊是什麼。
2. [B*-Tree + SA 如何一步步求解](docs/02-how-bstar-sa-solves.md)。搭配官方原始碼閱讀。
3. [看懂實跑結果與比較圖](docs/03-read-the-results.md)。包含模組 #0、#15、#17 的真實數字。
4. [把 repo 交給其他 AI 的提問範例](docs/04-ask-another-ai.md)。可直接複製。

## 先用一句話理解題目

> 題目給你一批模組的面積、彼此的連線、固定 pin 與擺放限制；你替每個模組決定位置及寬高，讓它們不重疊、符合必要限制，並盡量縮短連線、縮小占用範圍。

這裡的「模組」是用矩形抽象表示的晶片設計區塊，不是單一電晶體。
不能由資料中的 ID 判定它就是某個實際 CPU、GPU 或記憶體；本資料集是合成的基準資料。

```mermaid
flowchart LR
    A[一筆案例：面積、連線、pin、限制] --> B[B*-Tree + SA 求解器]
    B --> C[每個模組的 x、y、w、h]
    C --> D[官方評估器：合法性與分數]
    E[資料集原附參考布局] --> D
```

參考布局用於評估與說明。求解器不會取得自由模組的參考位置；固定形狀與預放模組所需的指定幾何是合法輸入。

## 「第幾題」與「模組編號」

Problem C 是整個競賽題目；它的公開驗證資料含有 **100 筆不同的案例**。
程式用 0 開始的索引選取它們：

| 本 repo 的案例 ID | 在驗證集中的順序 | 這筆案例內的模組數 | 模組 ID |
| --- | --- | ---: | --- |
| 0 | 第 1 筆 | 21 | 0–20 |
| 39 | 第 40 筆 | 60 | 0–59 |
| 99 | 第 100 筆 | 120 | 0–119 |

**案例 0 的模組 #17，是案例 0 裡的第 18 個矩形。**
它不是「第 17 題」，也不是第 17 次迭代。案例 39 的 #17 則是另一個獨立模組。
圖中數字是模組 ID，不是面積、分數、連線數或搜尋順序。

## 第一張圖：同一筆案例的兩份布局

![案例 0：21 個模組的資料集參考布局與官方 SA 實跑結果](figures/case_0_comparison.png)

- **左邊**：資料集原本附的參考布局。
- **右邊**：官方 B*-Tree + SA 這次另外求出的最終布局。
- 左右兩側是同一批模組，使用同一座標比例；相同 ID 就是相同模組。
- `x, y` 是模組左下角座標；`w, h` 是寬、高。座標未宣告物理單位，不能直接標為微米。
- 紅框表示硬限制違規；斜線表示預放模組；橘色虛線表示預放模組應在的位置。

先找 **#17**：題目規定它必須在 `(x, y, w, h) = (71, 0, 18, 26)`。
SA 卻回傳 `(0, 18, 18, 26)`。寬高與面積都正確，但它離開指定位置，因此仍是不可行解。

## 結果概覽

| 案例 ID | 模組數 | 重疊對數 | 自由模組面積超標 | 固定寬高／預放位置不符 | 單題 cost |
| --- | ---: | ---: | ---: | ---: | ---: |
| 0 | 21 | 0 | 0 | 3 | 10 |
| 39 | 60 | 0 | 0 | 3 | 10 |
| 99 | 120 | 0 | 0 | 10 | 10 |

**這三筆都有布局輸出，但都沒有通過全部硬限制。** 官方範例已在註解說明未完整處理固定形狀、預放位置等限制；這些結果不代表 B*-Tree 或 SA 本身無法處理限制。

更多圖片：[60 個模組](figures/case_39_comparison.png) · [120 個模組](figures/case_99_comparison.png)。

## 互動比較圖

下載本 repo 後，在瀏覽器開啟 [demo.html](demo.html)。可切換三筆案例、點選模組同步比對位置與寬高，並顯示硬限制紅框與連線示意。
GitHub 的檔案頁顯示 HTML 原始內容；下載後開啟才會執行互動圖。這裡沒有部署 GitHub Pages。

圖呈現已保存的最終結果。原始實驗沒有記錄退火過程，因此沒有真實搜尋動畫。

## 給其他 AI 讀取的資料

| 檔案 | 內容 |
| --- | --- |
| `data/inputs/case_0.json` 等 | 求解器可取得的七個輸入參數，已移除 padding |
| `data/references/case_0.json` 等 | 獨立保存的參考布局與官方參考指標 |
| `results/official_result.json` | 原始官方評測結果及每個模組的輸出座標，未改寫 |
| `results/per_case.csv` | 三筆結果的精簡表格 |
| `results/run_metadata.json` | 實驗種子、版本、來源與評測條件 |
| `data/demo_data.json` | 繪圖資料、連線與逐模組違規原因；含參考答案，只供離線分析 |
| `official/optimizer_template.py` | 未修改的官方 B*-Tree + SA 程式快照 |
| `official/iccad2026_evaluate.py` | 未修改的官方評估器快照 |

## 驗證與選擇性重跑

只檢查保存資料，不需安裝 PyTorch：

```bash
python scripts/check_saved.py
```

若要重新求解，先準備官方 FloorSet 程式與依賴，再依 [重跑說明](docs/03-read-the-results.md#8-選擇性重跑官方求解器) 執行。
讀取圖片和 demo 不需要重新求解，也不需要訓練模型。

原始三筆結果已由未修改的 Intel 評估函式核對：合法性、線長差距、面積差距、軟限制違反率與單題 cost 均一致。
逐模組診斷的計數也與官方一致。互動邏輯通過離線 DOM 檢查；靜態圖片已檢視。本機瀏覽器預覽受存取政策限制，未完成實際瀏覽器互動測試。

CPU 時間是本機探索性實驗，曾與其他工作重疊；本地 `RuntimeFactor=1`。這不是隱藏測資或正式排行榜成績，也不是對方法品質的完整 100 筆測試。

## 官方來源與授權

- [Intel FloorSet 競賽說明](https://github.com/IntelLabs/FloorSet/tree/main/iccad2026contest)
- [官方求解器範例](https://github.com/IntelLabs/FloorSet/blob/main/iccad2026contest/optimizer_template.py)
- [官方評估器](https://github.com/IntelLabs/FloorSet/blob/main/iccad2026contest/iccad2026_evaluate.py)
- [FloorSet 資料集](https://huggingface.co/datasets/IntelLabs/FloorSet)
- 本 repo 保存的上游 commit：`62734a5c14fc50c963dfb994a02e6d4a67695aa1`；對應檔案 SHA-256 見 metadata。
- 第三方來源與授權見 [THIRD_PARTY.md](THIRD_PARTY.md) 與 [official/LICENSE](official/LICENSE)。

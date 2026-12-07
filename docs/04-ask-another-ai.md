# 如何請其他 AI 審查目前研究

提供此 repo 連結，並請它優先閱讀 [完整審查入口](../AI_REVIEW_START_HERE.md) 與 [正式文件](../reports/README.md)。

```text
請依此 repo 的 README.md、reports/README.md 與 AI_REVIEW_START_HERE.md 審查目前階段性研究。
先讀 research/docs/FINAL_REVIEW_NOTES.md 及正式報告，再核對原始實驗。
請區分固定候選的歷史消融與 Linux 單核心三輪比較，確認 50.30%、3.84% 及收益集中度的範圍。
檢查 C 的 0 步精修設定，以及尚待完成的 0/100/400 步 × LP/C 交叉對照。
比較最接近的既有機制，指出哪些是整合、哪些已獨立驗證、哪些仍是研究假說。
以逐題資料、實作及原始來源支持判斷，提出能推翻假說的對照，勿將三題官方教學當作最新研究成果。
```

## 早期三題教學的提問範例

# 把這個 repo 交給其他 AI

先提供 repo 連結，再貼下面這段。若該 AI 無法瀏覽 GitHub，下載 repo ZIP 後上傳給它。
GitHub 不會執行 HTML 檔案頁中的互動程式；AI 仍可直接讀 JSON、Markdown 與 Python。

```text
請把我當成第一次接觸晶片 floorplanning 的學生。
請先讀這個 repo 的 README.md，再依序讀 docs/01、02、03。
請用資料與圖中的真實數字，一步一步解釋：

1. Problem C、公開驗證案例、模組 ID 分別是什麼？
2. 案例 0 為什麼有 21 個模組？#17 為什麼是第 18 個矩形？
3. 請打開 data/inputs/case_0.json，逐一解釋七個 solve 輸入。
4. block-to-block、pin-to-block、固定 pin、五欄 constraints 怎麼讀？
5. 參考布局和求解結果有什麼關係？哪些資訊可以交給求解器？
6. 請對照 figures/case_0_comparison.png 與 results/official_result.json，
   說明 #0、#15、#17 的位置、形狀、限制和成敗。
7. 請對照 official/optimizer_template.py，說明 B*-Tree、pack、
   SA 修改、成本、接受機率、降溫與保存最佳結果。
8. 為什麼沒有重疊、面積也正確，仍可能 cost=10？

請區分：官方範例的行為、這三筆已測到的結果，以及你提出的改善建議。
不要假設這是完整限制求解器，也不要把這三筆結果當作正式排行榜成績。
本 repo 沒有記錄 SA 搜尋歷程，請不要從最終圖杜撰中間步驟。
```

可以分次問，先只問前三項。每次都要求 AI 指出對應檔案與真實資料列。
若 AI 把案例 ID 當成模組數、把 pin ID 當成模組 ID，或把參考位置全部交給求解器，請要求它重新對照輸入檔。

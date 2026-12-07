# 正式研究文件與版本

更新：2026-12-07。此目錄保存本輪核對後的提交文件。研究程式與原始結果的固定版本為 `fd904f6529e3e80bd626f3b0e7619402d5a119f0`；本次沒有新增求解實驗。

| 文件 | PDF | 可編輯 Word |
| --- | --- | --- |
| 備審研究摘要 | [PDF，3 頁](FloorSet_Admissions_Research_Summary_Final.pdf) | [DOCX](FloorSet_Admissions_Research_Summary_Final.docx) |
| 完整階段性研究報告 | [PDF，35 頁](FloorSet_Research_Report_Final.pdf) | [DOCX](FloorSet_Research_Report_Final.docx) |

頁數依本次 Microsoft Word 匯出的 PDF；閱讀固定排版請選 PDF。兩份文件已逐頁檢查。本輪完整報告修正參考文獻 [7] 的作者姓名 `L. Song` 為 `S. Lei`，實驗數據與主要研究內容保持原提交版本。

正式儲存庫網址：[NSYSUTim/iccad2026-floorplanning](https://github.com/NSYSUTim/iccad2026-floorplanning)。本目錄 Word／PDF 的專案超連結已同步新網址；研究正文及數值保持一致。

## 本輪補清楚的研究範圍

- Trinity 原始流程含生成、梯度精修及 LP 合法化。50.30% 是兩邊均為 0 步精修、相同生成候選的後端流程比較。
- C 是否應採 0 步精修尚待驗證；0／100／400 步 × LP／C 的交叉對照列為後續優先工作。
- LP 基準已包含競賽轉接、錨點與非負座標修補。SOCP 之後也有接觸 LP 與接觸整理。
- 精確面積模組的 3.84% 改善高度集中；整組流程的 50.30% 不能歸因於單一機制。
- 84 模組案例的排列矛盾成立於當時相對關係、非負座標及形狀搜尋範圍；後續保留只放寬形狀範圍的對照。
- 先由資料分布與失敗機制決定研究問題；1,000:1 等極端案例保留為補充診斷，未視為具代表性的主要研究方向。

[研究主張與待做對照](../research/docs/FINAL_REVIEW_NOTES.md) · [可讀取的備審正文](../research/docs/ADMISSIONS_RESEARCH_STATEMENT.md) · [AI 審查入口](../AI_REVIEW_START_HERE.md) · [原始實驗結果](../research/results/fair_comparison/REPORT.md) · [文件指紋](manifest.json) · [回首頁](../README.md)

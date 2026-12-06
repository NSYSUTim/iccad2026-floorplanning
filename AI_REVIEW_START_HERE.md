# FloorSet / ICCAD 2026 Problem C：給其他 AI 的完整審查入口

更新：2026-12-06。請獨立檢查證據，不要先假定方法具有新穎性、全面勝出或必須採用 ML。

## 建議閱讀順序

1. [完整相關方法研究](research/docs/RELATED_METHODS_REVIEW.md)：12 類機制、選擇與排除理由、論文來源、公開實作、限制與研究缺口。
2. [研究摘要](research/RESEARCH_BRIEF.md)、[機器可讀狀態](research/RESEARCH_STATUS.json)、[備審正文](research/docs/ADMISSIONS_RESEARCH_STATEMENT.md)。
3. [完整數值稽核](research/results/related_methods_review/audit.json)、[線長消融](research/results/related_methods_review/wire_study.json)、[軟違規分類](research/results/related_methods_review/soft_components.json)、[驗證紀錄](research/results/related_methods_review/validation.json)。
4. [固定入口](research/optimizer.py) → [joint_exact](research/solvers/joint_exact.py)、[joint_socp](research/solvers/joint_socp.py)、[native_socp](research/solvers/native_socp.py)、[exact_area](research/solvers/exact_area.py)。
5. [線長實驗](research/solvers/wire_compaction.py)、[完整 LP 入口](research/solvers/joint_wire_polish.py)、[較小 LP 入口](research/solvers/joint_wire_ordered.py)、[Astra 共用核心與原解保留](research/solvers/astra_joint_exact.py)。

## 結果與解讀邊界

所有成本越低越好。官方原評分器未修改，本機 R=1；資料為公開開發 100 題，已用於調整。部分研究執行並行，沒有相同時間／核心預算的速度結論。

| 實驗 | 成本 | 角色 |
| --- | ---: | --- |
| 相同 Trinity 小模型起點 + LP 轉接 | 2.094535493 | 不是原論文最佳設定；單候選、8 生成步、0 refiner |
| 幾何流程 B | 1.082592313 | 精確面積修補前 |
| 固定流程 C | 1.040966961 | 目前 optimizer.py 預設，100/100 合法且非負 |
| 聯合目標直接加線長 | 1.076388349 | 負面結果，沒有採用 |
| C 加保留形狀／接觸的完整線長 LP | 1.035647106 | 42 改善、58 相同、0 退步；增加計算代價 |
| C 加固定中心排序 LP | 1.038338870 | 較小模型，品質改善較少 |
| Astra 單獨執行 | 1.087336653 | 同題公開非神經程式，含訓練資料統計先驗 |
| Astra + 共用幾何核心 + 原解保留 | 1.078498450 | 同次原解 1.085102216 → 12 改善、88 相同、0 退步 |
| Alpha 公開競賽入口 | 1.164348327 | 原輸出一題負座標；QA 修補後幾何重評 1.164839845 |
| OPC v32 | 1.615378775 | 原輸出一題負座標；QA 修補後幾何重評 1.615413367 |
| 序列 CA-SA 移植，2,000 步 | 7.211965581 | 非完整平行 PARSAC；MIB 形狀鎖定，不能代表整類 SA 的上限 |

每個實驗的 `research/results/<experiment>/` 有原始 `official_result.json`（含全部輸出位置）、`per_case.csv`、參數／環境／來源版本及 profiling（存在者均保留）。離線 QA 重評另名 `quality_audit.json`，沒有冒充重新跑完 100 題推論。兩個修補案例的實際入口重跑與離線輸出完全相同。

Trinity 是預印本；本專題沿用公開小模型 d192（hidden=192、12 層、約 590 萬參數），沒有重訓模型。原論文多候選選解可用參考指標，其最佳 GPU 設定不能與這裡的單候選 CPU 結果直接排名。已有論文使用 SOCP、接觸圖及共用形狀，不能宣稱首次使用這些工具。

B→C 的改善約 91.55% 來自 111-block 一題。Astra 跨程序起點只 3/100 逐元素相同，原因未隔離；Astra 修補效果依同次保存起點配對，不以兩次執行差異冒充消融。47 項測試與 23 合成案例支持工程正確性，不能代替獨立分布品質評估。

## 原始候選、歷史來源與失敗紀錄

[證據封存索引](research/EVIDENCE_ARCHIVES.json) 列出各實驗 `evidence.zip`。為避免數千個重複檔案，`stages/` 的 NPZ 原始候選／修補前後布局與 `source_snapshot/` 的當時程式保存在各實驗 archive 中。請先解壓至 archive 所在的實驗目錄，再跑需要 stages 的稽核。文字結果在 GitHub 可直接讀取。

標記 `INVALID_RUN.md/json` 的實驗不得列入有效比較。`ADAPTER_DIFFERENCE.md` 的第一版 Astra 轉接不得作為只換初始化器的受控比較。負面結果、低品質備用修補與失敗求解狀態都保留，不只展示成功案例。

## 重現與來源

從 [research/README.md](research/README.md) 準備固定版本的 FloorSet、Trinity、依賴及公開權重，在 `research/` 中執行。完整參數在各 run 的 metadata.json。公開外部基線程式保留於 `research/tmp/research/public_baselines/`，沒有混入 Python 環境或權重。Astra 另需 numba 0.67.0、llvmlite 0.49.0；可安裝到 `tmp/research/related_site/`（使用 Python 3.13），相關入口及來源紀錄有細節。

Alpha 的權重下載 URL、固定 revision 和 SHA256 在其 provenance.json。Trinity 的 config 及 revision 保留，模型權重與上游資料集由原作者來源下載。`upstream_overrides/` 保留實際使用的少數 patched upstream 檔案，配合 patches 和各 run 的 source snapshots 供核對。沒有上傳 1M 訓練資料、大型模型、虛擬環境或私人對話快取。

可先重算既存結果（不重新呼叫模型）：

```bash
cd research
python scripts/audit_related_methods.py
python scripts/audit_astra_pairing.py
python scripts/audit_nonnegative_repairs.py
python -m pytest tests -q --capture=sys
```

稽核需依 README 安裝相依套件；後兩個結果重評腳本另需官方公開測資。只有解壓 NPZ 及來源不代表重新執行了推論。

## 請優先評估

- 方法選擇是否由本題的自由形狀、精確面積、預放錨點、固定 pin、群組邊接觸、MIB 與相對邊界需求支持？哪些轉接削弱了原方法？
- 有沒有參考值／標籤進入推論、選解或正規化？請區分離線 evaluator 使用答案與求解器可用輸入。
- 面積 cone 還原、精確接觸、衝突路徑修復及品質證書的數學與數值假設是否成立？
- 單次、已調參的公開集、收益集中與原生執行緒差異，對結論造成哪些限制？
- 對照已有解析式、LP、LNS、reranking 工作後，哪些只是標準整合，哪個窄問題有可能形成需進一步驗證的研究貢獻？
- 請提出能推翻目前假說的獨立測試與同預算強基線，不要僅因成本較低就推定新穎或全面勝出。

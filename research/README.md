# ICCAD 2026 Problem C research workspace

> **最新研究入口**：[首頁](../README.md)、[正式報告與備審摘要](../reports/README.md)、[本輪機制解讀與待做實驗](docs/FINAL_REVIEW_NOTES.md)。以下保留固定程式、依賴與重跑紀錄；三輪比較以 [fair_comparison](results/fair_comparison/REPORT.md) 為準。

目前成本定位與 1M 資料的研究用途，見 [運算成本與資料規模補充](docs/COST_AND_DATA_SCALE.md)；下載壓縮檔與分片標頭已核對，全量統計與百萬筆求解未列為完成成果。

階段結案正文見 [完整研究報告](docs/RESEARCH_CLOSEOUT_REPORT.md)，討論中的重要名詞、數值與結論另有 [逐項核對](docs/DISCUSSION_CLAIM_AUDIT.md)。各方法的 [敏感度分析](results/fair_comparison/SENSITIVITY.md) 與 [數值接觸修補的正反結果](results/contact_canonicalization/REPORT.md) 已補齊。

目前以 Trinity 公開預訓練小模型（作者代號 d192）為起點，加入幾何最佳化與合法性修補。完整問題說明、四方塊範例、方法歸屬、實驗證據與待研究方向，見 [研究摘要](RESEARCH_BRIEF.md)。

相關方法的選擇理由、公開實作、原論文評估差異與研究缺口，見 [相關方法研究](docs/RELATED_METHODS_REVIEW.md)；備審可使用的正文及問答見 [初步研究說明](docs/ADMISSIONS_RESEARCH_STATEMENT.md)。Trinity 目前以預印本引用，未宣稱已發表國際會議或已超越原論文最佳設定。

已補做 [公開 100 題、單核心三輪比較](results/fair_comparison/REPORT.md)：11 個設定、33 組有效完整執行，統一環境與執行緒，品質及時間並列。Astra 四起點提供更強的品質基線；不能再以舊單次分數聲稱本方法全面勝出。設定理由與重現步驟見 [比較協定](docs/FAIR_COMPARISON_PROTOCOL.md)及 [重現說明](docs/REPRODUCING_FAIR_COMPARISON.md)。

下述原始 CLI 數字為較早的 Windows 固定入口紀錄。原始 Intel 評分器未修改。公開驗證 100 題全部硬限制合法，官方本機加權成本 **1.0409669612436605**；其中 51 題軟違規為零，49 題仍有軟違規。原始官方 CLI 重跑 solve 總時間 **107.52 秒**。這些數字不能直接宣稱勝過隱藏測資的得獎者。

本資料夾的固定入口是 `optimizer.py`。目前沒有重新訓練模型，1M 訓練集壓縮檔已下載；主要品質開發與評估仍使用公開 100 題。

## 程式與證據

- `solvers/`：研究用轉接與最佳化程式，`joint_exact.py` 是目前選定流程。
- `scripts/`：評估、分析、穩健性測試、繪圖與封裝。
- `tests/`：目前已完成 47 項程式測試；先前 38 項的歷史紀錄見 `results/tests_exact_pipeline.log`，新增驗證見相關方法研究。
- `patches/`：Trinity 與 PARSAC 的競賽轉接／建置差異。
- `results/official_entrypoint_val100/verification.json`：原始官方入口重跑驗證。
- `results/joint_native_reduced_path_val100/`：精確面積修補前的對照 B。
- `results/joint_exact_native_val100/`：加入修補後的 C，5 題改善、95 題相同、0 題退步。
- `results/figures/`：實驗比較圖及 111-block 布局比較。
- `RESEARCH_STATUS.json`：目前完成事項、限制與待辦。

## 固定來源與重跑

Python 3.13；已測環境為 Windows、PyTorch 2.15.0+cpu、i7-1355U、32 GB RAM，沒有 NVIDIA GPU。`requirements.lock.txt` 記錄測過的環境；跨平台安裝可能需選擇相容的 PyTorch wheel。

以下指令從本資料夾執行；GitHub 上對應 `research/`：

```bash
git clone https://github.com/IntelLabs/FloorSet vendor/FloorSet
git -C vendor/FloorSet checkout 62734a5c14fc50c963dfb994a02e6d4a67695aa1
git clone https://github.com/Kohaku-Lab/Trinity vendor/Trinity
git -C vendor/Trinity checkout 51334c5701945fd31f7b7f6797c85f2cb7098a6a
git -C vendor/Trinity apply ../../patches/trinity_competition_adapter.patch
python -m pip install -r requirements.lock.txt
```

下載已測過的模型發布，而非默認改用最新版本：

```bash
python -c "from huggingface_hub import snapshot_download; snapshot_download('KBlueLeaf/Trinity', revision='06efa43c080bca1bf9712083ba7c2aee3863a1dd', allow_patterns=['d192/config.json','d192/model.safetensors'], local_dir='models/Trinity')"
```

從官方資料來源準備 `data/LiteTensorDataTest/`（公開 100 題），再用未修改的官方入口執行：

```bash
python vendor/FloorSet/iccad2026contest/iccad2026_evaluate.py --validate optimizer.py
python vendor/FloorSet/iccad2026contest/iccad2026_evaluate.py --evaluate optimizer.py --data-path data --output results/new_official_result.json
python -m pytest tests -q --capture=sys
```

部分 PARSAC 專用測試／實驗另需 `vendor/parsac` 及原生編譯，並非選定 d192 求解器的必要路徑。現有獨立封裝驗證使用 Windows CPU 環境，尚未聲稱跨平台或 A100 時間已復現。

## 完整對照與限制

官方本機評分固定 RuntimeFactor=1，是官方程式原有設定。正式競賽要使用同題所有提交的時間中位數；公開驗證、Beta 隱藏與 Final 的資料／時間不能混用。

SOCP、傳遞約簡與凸近似是既有技術。最清楚的單一改動是精確面積修補 B→C，成本 1.082592→1.040967；早期 2.035013 版本與後期模型／步數不同，不能把全部降幅歸因於單一新演算法。

訓練集與模型權重不存入此 GitHub 快照；請從原作者來源下載。求解器不讀案例答案、資料集參考布局或參考指標，所有實例相關最佳化均計入 solve。

下一個品質實驗是局部改變方塊相對排列，再交給連續幾何求解器；尚未實作為完整新搜尋流程，效果待公平對照驗證。ML／RL 是否需要，會依實驗結果決定。

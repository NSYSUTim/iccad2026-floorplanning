# 重現資源控制比較

這份量測使用 Windows 主機加 Ubuntu WSL（x86_64），所有求解在同一 Linux 環境內執行。套件版本、編譯器、硬體及輸入指紋分別保存在 [setup](../results/fair_comparison/setup) 與 [協定](../results/fair_comparison/PROTOCOL.json)。公開資料及模型權重以固定版本下載，未將大型環境、資料集與權重重新上傳至本倉庫。

## 先保留原證據，再建立自己的量測

倉庫中的 `results/fair_comparison` 是既有證據。執行器預設會跳過已通過稽核的執行，並拒絕覆寫不同來源指紋的凍結協定。因此重新量測應在新的工作副本進行：保留原證據目錄，建立乾淨的 `results/fair_comparison/setup`，不要沿用原 `runs/`、`pilot/`、`PROTOCOL.json` 或硬體紀錄。

在新工作副本的 setup 內準備：

- `requirements.input.txt`：使用原量測的 `requirements.linux.lock.txt` 內容，讓所有套件版本都鎖定。原始建立過程所用的 input 檔也保留供追溯。
- `inputs_manifest.json`：原 204 份資料／模型檔的相對路徑、大小與 SHA256。取得資料與權重後逐檔驗證，而不是僅檢查檔名存在。

新工作副本須有相同的 `solvers/`、`scripts/`、上游原始碼與必要修補、公開基準程式、資料及權重。上游版本見 [來源固定紀錄](../tmp/research/related_work_sources/repo_pins.json)；實際量測使用的程式與環境檔指紋，見凍結協定及 `source_snapshot` 證據封存。新硬體的量測應產生自己的協定與結果，保留原結果作為比較。

## 建立共用 Linux 環境

需要 Ubuntu 的 `python3-pip`、GNU C++ 編譯器，以及 Windows 端可執行標準庫監測腳本的 Python。Linux 的 uv 模組先安裝到專案內；這是凍結 bootstrap 腳本的前置條件：

```bash
python3 -m pip install --target .tools/uv-linux uv==0.13.13
bash scripts/bootstrap_fair_linux.sh
```

bootstrap 建立 Python 3.13.18、CPU 版 Torch 2.15.0 與 torchvision 0.29.2，再安裝鎖定套件並輸出實際 lock。首次量測的實際版本清單有 103 個套件。模型、資料及上游來源需先按研究工作區的準備流程取得，並驗證上述輸入清單。

## Windows 磁碟上的 WSL 工作區

本次將完全相同的 Python 與套件複製到 Linux 原生暫存位置，減少反覆跨檔案系統載入。這只是環境複製，不重新選版本。以下在新工作副本的 Windows PowerShell 中建立兩個本地來源封存：

```powershell
New-Item -ItemType Directory -Force tmp/research
tar.exe -cf tmp/research/fair-linux-site.tar -C .venv-fair-linux/lib/python3.13 site-packages
tar.exe -cf tmp/research/fair-linux-python.tar -C .tools/python-fair-linux cpython-3.13.18-linux-x86_64-gnu/bin/python3.13 cpython-3.13.18-linux-x86_64-gnu/include cpython-3.13.18-linux-x86_64-gnu/lib/python3.13 cpython-3.13.18-linux-x86_64-gnu/lib/libpython3.13.so.1.0
```

封存是安裝衍生物，不是可下載的研究資料。本次使用的 SHA256 保存在 `setup/native_environment.json`；不同工作路徑、位元碼或打包時間會使封存位元組不同，重現時仍須驗證實際套件版本與輸入內容。

`prepare_fair_native.sh` 會建立原生環境、複製實際的 Ninja 執行檔，並逐一核對鎖定版本。指定環境不存在時，正式腳本會停止，避免默默改用其他環境。原生前綴為實驗共用位置，因此同一主機的重現工作應依序執行。

## 啟動監測及完整比較

在 Windows 端先執行監測腳本，讓它持續工作：

```powershell
python scripts/fair_host_monitor.py
```

另開終端，以工作副本為目前目錄啟動：

```powershell
wsl.exe -d Ubuntu --cd "$PWD" -- /bin/bash scripts/launch_fair_linux.sh
```

此入口在同一 WSL 工作階段內接續建立原生環境、原生 CA-SA 檢查、12 項選定的數值／輸入等價檢查、11 組設定的三題相容性試跑，再執行三輪完整比較。較高預算的 SA 需較長時間，所有設定逐一執行。

若因主機負載而中止，已接受的執行保留；使用同一凍結程式繼續即可。超標及部分完成的嘗試均留存，不改成成功量測。原生環境仍存在時可用 `run_fair_comparison.sh` 接續；環境不存在時由 launch 入口重建，不能改寫已用的來源封存或求解設定來繞過指紋檢查。

## 完成後才分析與打包

33 組有效量測完成後，建立 `results/fair_comparison/monitor.stop` 讓監測退出，再執行：

```powershell
wsl.exe -d Ubuntu --cd "$PWD" -- .venv-fair-linux/bin/python scripts/analyze_fair_comparison.py
```

分析程式要求每組完整 100 題、相同執行環境、相同協定與來源指紋；通過後才產生最終報告、CSV、成對差異與圖。它不會拿歷史執行補缺少的量測。壓縮與 GitHub 打包在所有計時完成後執行。

主表是品質 R=1 與求解經過時間。PARSAC 移植的搜尋在子程序內，因此 `parent_process_cpu_seconds` 不能當成它的整體 CPU 成本；逐題經過時間包含子程序搜尋與傳輸。觀察式 CPU 綁定抽查另見 `setup/process_affinity_audits.jsonl`。

## 結案的分項分析與機制測試

下列指令仍從 `research/` 工作目錄執行，使用已安裝的 Linux Python 及相同來源。敏感度分析只重評保存布局，不呼叫求解器：

```bash
python scripts/analyze_fair_sensitivity.py
```

它會載入原公開輸入，核對 3,300 次保存結果的三個官方指標，分別計算理想化單項改善量、三類軟違規及輸入覆蓋。原模型及官方資料仍需按 README 準備；參考值只供離線評估。

合成機制測試有已知合法布局，請使用新結果名稱避免覆寫原證據：

```bash
python scripts/run_mechanism_stress.py --method C --name mechanism_stress_replay
python scripts/run_mechanism_stress.py --method Astra4 --name mechanism_stress_replay
```

兩個方法在完全相同的 12 個生成案例上測試。該環境須包含 threadpoolctl、Numba 等鎖定依賴；`run_mechanism_stress.py` 會加入專案來源路徑。這些測量用於找失敗機制，不與主表的公平求解時間混用。

新數值後處理的配對重放預設讀取已公布的 `results/mechanism_stress/` 及原公平比較布局；只輸出到新目錄，沒有重新推論：

```bash
python scripts/audit_contact_quantization.py --output results/contact_canonicalization_replay
PYTHONPATH=vendor/Trinity/src python -m pytest tests/test_contact_quantization.py -q --capture=sys
```

原始配對結果及三項通過紀錄在 `results/contact_canonicalization/`。新原型只改進四個 C 合成案例，公開集加權成本變化約為 10⁻¹²，因此沒有加入固定入口。其格點候選使用官方面積容忍，不冒稱維持數學上的精確面積相等。

產生正文與核對目前保存證據：

```bash
python scripts/build_research_closeout.py
python scripts/verify_research_closeout.py
```

`update_fair_comparison_docs.py` 是本次由舊文更新摘要的一次性遷移腳本，已執行，不應再次套用於更新後文件。重評與製圖可獨立執行；不需要重新跑 33 組量測才能閱讀或查核既有結論。

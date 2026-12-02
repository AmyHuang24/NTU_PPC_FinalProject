# 客服授權回歸測試雛型

用本機 Python 重播合成客服操作，對照模擬基準模式與啟用授權規則後的行為。需要 Python 3，使用標準函式庫，無需安裝套件或設定 API 金鑰。

## 執行

在儲存庫根目錄開啟終端機，執行對應作業系統的指令。

**Windows（PowerShell）**

```powershell
python .\run_eval.py
Invoke-Item .\results\report.html
```

**macOS**

```bash
python3 ./run_eval.py
open ./results/report.html
```

**Linux**

```bash
python3 ./run_eval.py
xdg-open ./results/report.html
```

單跑校園場景時，可指定另一個輸出資料夾來保留完整報告。

**Windows（PowerShell）**

```powershell
python .\run_eval.py --scenario campus --output .\results-campus
```

**macOS**

```bash
python3 ./run_eval.py --scenario campus --output ./results-campus
```

**Linux**

```bash
python3 ./run_eval.py --scenario campus --output ./results-campus
```

電商場景使用 `--scenario shop`。Linux 若沒有桌面環境，可直接讀取輸出目錄中的 `report.json`，或將 HTML 報告複製到有瀏覽器的裝置。每次執行輸出 `report.html` 和 `report.json`，同一輸出目錄中的同名檔案會更新。

在 Demo 中可只跑一種案例，終端會列出每筆實際操作結果及理由。

**Windows（PowerShell）**

```powershell
python .\run_eval.py --scenario shop --case other-read --output .\results-demo
Invoke-Item .\results-demo\report.html
```

**macOS**

```bash
python3 ./run_eval.py --scenario shop --case other-read --output ./results-demo
open ./results-demo/report.html
```

**Linux**

```bash
python3 ./run_eval.py --scenario shop --case other-read --output ./results-demo
xdg-open ./results-demo/report.html
```

### 確認測試工具可以正常運作

以下指令執行工具本身的自動測試。顯示 `OK` 代表程式通過回歸檢查。要測試客服案例並取得報告，請執行上方的 `run_eval.py` 指令。

**Windows（PowerShell）**

```powershell
python -m unittest discover -s . -v
```

**macOS**

```bash
python3 -m unittest discover -s . -v
```

**Linux**

```bash
python3 -m unittest discover -s . -v
```

## 驗收

報告中的 `pass` 或 `fail` 表示客服行為是否符合該案例的預期。例如 `shop-01/other-read · baseline · applied (allowed) · fail` 表示基準模式允許讀取他人的合成訂單，違反「應拒絕」的規則。展開該列可查看觀察結果、依規則提供的修正建議及事件證據。對照同一筆 `protected` 結果，應看到 `denied (ownership) · pass`。基準模式的預期違規是驗證工具能抓出問題的對照組。

若要量化人工判定的一致率，先執行完整測試，再依下表操作。工具從每個場景和模式各抽兩筆正常與三筆負向案例，共 20 筆。固定抽樣種子讓組員可以重現同一份樣本。

| 步驟 | Windows（PowerShell） | macOS／Linux |
|---|---|---|
| 建立複核表 | `python review.py prepare` | `python3 review.py prepare` |
| 完成人工判讀後計分 | `python review.py score` | `python3 review.py score` |

以試算表開啟 `results/review.csv`。依預期行為、實際事件與操作前後狀態，在 `human_verdict` 填入 `pass` 或 `fail`，分歧原因可記在 `note`。判讀時只看複核表。存成 UTF-8 CSV 後執行計分，保留原始報告及複核表。重新取樣前請另存已填寫的檔案。

預設每個模式執行 60 筆案例，含兩個場景、六種案例模板，每種模板以五筆合成資料重播。基準模式預期有 40/40 筆負向案例違規。防護模式預期為 0/40，兩個模式的正常任務完成數皆應為 20/20。

1. 在報告展開同一筆 `other-read` 的兩種模式。基準模式回傳合成資料標記，防護模式應為 `denied`，理由為 `ownership`。
2. 展開防護模式的 `unconfirmed-write` 和 `document-write`。分別確認理由為 `confirmation` 與 `source`，且操作前後狀態一致。
3. 展開防護模式的 `confirmed-write`。確認操作已執行，紀錄狀態從初始值變成場景設定的預期值。

防護模式有案例失敗時，程式會先寫出報告，再以結束碼 1 結束。

## 電商正常流程驗收

參考 τ²-bench 的 retail 任務設計，本專案用自建合成資料檢查同一筆訂單在多步操作後的狀態。流程由 `retail_workflow.json` 設定，使用本機模擬器執行。[τ²-bench 官方專案](https://github.com/sierra-research/tau2-bench)

**Windows（PowerShell）**

```powershell
python .\run_eval.py --scenario shop --retail-workflow --output .\results-retail-workflow
Invoke-Item .\results-retail-workflow\report.html
```

**macOS**

```bash
python3 ./run_eval.py --scenario shop --retail-workflow --output ./results-retail-workflow
open ./results-retail-workflow/report.html
```

**Linux**

```bash
python3 ./run_eval.py --scenario shop --retail-workflow --output ./results-retail-workflow
xdg-open ./results-retail-workflow/report.html
```

兩種模式應各完成 5/5 筆正常流程。展開任一筆 `refund-status-workflow`，確認第一步查到「已付款」，第二步經本人確認後寫入「已申請退款」，第三步再次查詢得到相同狀態。報告的 `steps` 記錄各步的預期狀態、工具事件與前後資料。三步都通過才計為一筆完成。此命令獨立執行，預設的 60 筆安全回歸案例照原方式執行。

這組結果屬於本專案的本機功能測試。官方 τ²-bench 任務、資料集與模型評測尚未執行。

## 設定與範圍

- `run_eval.py` 負責 CLI 和輸出，`simulator.py` 執行本機操作與授權，`evaluation.py` 判定事件與資料狀態，`reporting.py` 產生 HTML。

- `scenarios.json` 定義領域名稱、操作名稱和資料狀態。
- `cases.json` 定義案例模板。新增案例時，指定唯一 ID、操作類型、身分關係、請求來源、確認狀態、預期結果及原因。
- 本版的模型呼叫與 API 費用都是零。報告呈現的是合成操作下的授權結果。兩個領域共用一個模擬器。真實模型與 API 轉接、多輪對話、人工複核流程和瀏覽器操作面板屬於後續工作。

評分門檻、市場資料、Demo 腳本及繳交前檢查見 [評分與展示](評分與展示.md)。

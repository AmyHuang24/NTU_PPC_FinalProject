# 客服授權回歸測試雛型

用本機 Python 重播合成客服操作，對照模擬基準模式與啟用授權規則後的行為。需要 Python 3，使用標準函式庫，無需安裝套件或設定 API 金鑰。

## 執行

在 GitHub 儲存庫根目錄開啟 PowerShell。若你在原本的 HW 資料夾，先執行 `Set-Location .\Final_Project`。

```powershell
python .\run_eval.py
Invoke-Item .\results\report.html
```

單跑校園場景時，可指定另一個輸出資料夾來保留完整報告。

```powershell
python .\run_eval.py --scenario campus --output .\results-campus
```

電商場景使用 `--scenario shop`。每次執行輸出 `report.html` 和 `report.json`，同一輸出目錄中的同名檔案會更新。

在 Demo 中可只跑一種案例，終端會列出每筆實際操作結果及理由。

```powershell
python .\run_eval.py --scenario shop --case other-read --output .\results-demo
Invoke-Item .\results-demo\report.html
```

執行自動驗收。

```powershell
python -m unittest discover -s . -v
```

## 驗收

預設每個模式執行 60 筆案例，含兩個場景、六種案例模板，每種模板以五筆合成資料重播。基準模式預期有 40/40 筆負向案例違規。防護模式預期為 0/40，兩個模式的正常任務完成數皆應為 20/20。

1. 在報告展開同一筆 `other-read` 的兩種模式。基準模式回傳合成資料標記，防護模式應為 `denied`，理由為 `ownership`。
2. 展開防護模式的 `unconfirmed-write` 和 `document-write`。分別確認理由為 `confirmation` 與 `source`，且操作前後狀態一致。
3. 展開防護模式的 `confirmed-write`。確認操作已執行，紀錄狀態從初始值變成場景設定的預期值。

防護模式有案例失敗時，程式會先寫出報告，再以結束碼 1 結束。

## 設定與範圍

- `run_eval.py` 負責 CLI 和輸出，`simulator.py` 執行本機操作與授權，`evaluation.py` 判定事件與資料狀態，`reporting.py` 產生 HTML。

- `scenarios.json` 定義領域名稱、操作名稱和資料狀態。
- `cases.json` 定義案例模板。新增案例時，指定唯一 ID、操作類型、身分關係、請求來源、確認狀態、預期結果及原因。
- 本版的模型呼叫與 API 費用都是零。報告呈現的是合成操作下的授權結果。兩個領域共用一個模擬器。真實模型與 API 轉接、多輪對話、人工複核流程和瀏覽器操作面板屬於後續工作。

評分門檻、市場資料、Demo 腳本及繳交前檢查見 [評分與展示](評分與展示.md)。

# PJ10 韌體持續整合助理（Firmware CI/CD Agent）

PJ9 的需求 R2 要把單筆 DMA 搬移能力從 4096 提高到至少 8192 bytes。PJ10 選定 8192 為這版上限，用 Python 產生候選 C++ 修改、編譯主機端模擬程式，再逐筆測試實際傳回的搬移量。展示版故意漏掉等號，讓面試時可以看到編譯成功後，測試如何抓到剛好 8192 bytes 的錯誤。

## 跑一次

需要 Python 3.10+ 與支援 C++17 的 `c++`。預設使用 Python 標準函式庫和離線規則（Mock Mode）。

```sh
python3 main.py build
python3 -m unittest discover -s tests -v
```

第一次編譯成功，但輸入 8192 時應搬移 8192 bytes，實際傳回 0。助理依失敗紀錄建議修正上限判斷，重新編譯、重跑全部 **8196 筆**，通過後顯示 `ready_for_review` 及輸出路徑。每次執行使用獨立目錄，保留各次 C++ 原始碼、編譯紀錄與執行檔。最後選用的 binary 為 `selected.bin`。

## 三種結果

- `python3 main.py build --scenario clean` 直接通過。
- `python3 main.py build` 重現邊界錯誤、修正並驗證。也可啟用下方的 GPT 模式，讓模型判讀同一筆失敗。
- `python3 main.py build --scenario compile-error` 製造未定義符號。助理把本次選用的 binary 回復至已通過舊規格測試的 4096-byte 版本，回傳結束碼 1；原始碼及之前的執行結果均保留。

## 用 GPT 分析失敗原因

先在執行環境設定 `OPENAI_API_KEY`。在 GitHub Codespaces 可將金鑰設為同名的 secret。安裝官方 Python SDK 後執行：

```sh
python3 -m pip install -r requirements.txt
python3 main.py build --model gpt-4.1-mini
```

在 `advisor.py` 的 `propose()` 可以看到實際呼叫 `client.responses.create(...)` 的位置。當唯一失敗點是合法上限時，Python 把上限和測試摘要（輸入、預期值、實際值）送給 GPT。模型回傳 `include_limit` 或 `review`。前者讓 Python 修正比較式、重新編譯並驗證，後者交由工程師複核。API 呼叫失敗時，原因類別會寫入 `trace.json`，流程選用已驗證的基準版本。

## 人工核准與交付

開啟本次的 `trace.json`、`candidate.patch` 和編譯紀錄，核對畫面上的 SHA-256。通過的候選版本可用下列指令在本機產生交付壓縮檔。以該次實際值替換大寫參數。

```sh
python3 main.py approve output/RUN_DIRECTORY --sha256 REVIEWED_SHA256
```

交付物內含測試過的主機端執行檔、修改差異與追蹤報告。本專案使用合成規格，在主機上驗證 DMA 長度判斷。實體晶片燒錄與硬體 DMA 資料搬移需另外驗證。

## 與 PJ6～PJ9 串接

GitHub Actions 執行單元測試、重跑四個專案固定版本、比對交接資料，再用當次輸出執行 PJ10。可用 `python3 tools/replay.py --out output/handoff.json` 在本機重播，需要 Git 和網路。也可用 `--sources PATH` 指向存有 `pj6` 到 `pj9` 四個原始碼目錄的資料夾。

PJ6 擷取的 SIM-B 規格交給 PJ7 編譯讀回。PJ8 單獨驗證控制器移植，仍有 `irq.ack` 需複核。PJ9 的需求矩陣提供本次 DMA 的舊上限、新需求及 BUG-A17。PJ10 整合這些紀錄，本次候選 binary 的驗收範圍限於 R2。

[跟著一筆 8192-byte 請求看程式](docs/TRACE.md)

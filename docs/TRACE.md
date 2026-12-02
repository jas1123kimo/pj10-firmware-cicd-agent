# 跟著 8192 bytes 走一次

1. **輸入**。在 `examples/handoff.json` 找到 PJ9 的 R2 與歷史問題 BUG-A17。舊版上限為 4096。需求寫「至少 8192」，這次示範把上限設定為 8192，因此 8193 必須拒絕。PJ7 的型號驗證與 PJ8 的 `irq.ack` 待辦也隨交接檔保留。
2. **修改與編譯（Compile）**。`firmware/dma.cpp` 是基準。執行 `python3 main.py build` 後，`main.py` 的 `build()` 先驗證基準，再將候選上限改為 8192。預設案例刻意在候選版本中使用 `bytes < kMaxBytes`。編譯器接受這段合法的 C++。
3. **測試資料（Test Patterns）**。`verify()` 把 −1、0 到 8193、以及 2147483647 共 8196 筆輸入送進編譯好的程式。Python 獨立計算期望值。合法請求需傳回完整長度，其他輸入需傳回 0，因而也能抓到「超長輸入被截短後繼續搬移」的情況。
4. **分析與重試（Log Analysis / Retry）**。看 `trace.json` 的第一筆 `attempts`。唯一失敗的輸入是 8192，期望 8192，收到 0。`advisor.py` 的離線規則把這個症狀對應到包含上限。加上 `--model gpt-4.1-mini` 時，`propose()` 會呼叫 OpenAI Responses API，把上限和失敗摘要交給 GPT。回傳 `include_limit` 才會進入修正步驟，`review` 會交由人工複核。Python 套用允許的比較式變更，最多重試一次，並重跑整批測試。
5. **回復（Rollback）**。用 `--scenario compile-error` 再跑一次。打開這次的 `attempt-1/compiler.log` 找 `missing_symbol`。因候選編譯失敗，`selected.bin` 取自已驗證的基準，`trace.json` 記錄 `rolled_back`。這個執行結果無法通過交付關卡。
6. **核准（Human Review）**。成功案例的 `candidate.patch` 只需要改常數，因為基準原本就包含等號。兩版中間過程可看 `attempt-1/dma.cpp` 和 `attempt-2/dma.cpp`。工程師審查後執行 `approve`，程式比對指定 SHA-256、檔案內容與成功狀態，才會封裝交付。

面試時可以這樣說：「編譯成功只表示這段 C++ 能建置。我的測試會真的執行 binary，確認要求搬 8192 bytes 時，回傳也是 8192。即使助理提出修正，也要用同一組測試驗證新版，工程師才能核准交付。」

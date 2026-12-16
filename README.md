# DoReMiSo｜生物統計分析

採用粉銀金屬風格的繁體中文統計分析網站，包含分析工作台前的起始頁。提供 HTML／CSS／JavaScript 網頁介面與 Python／Flask 統計後端，支援 CSV、Excel（XLSX／XLS）、缺失值檢視與處理、描述統計、t 檢定、單因子 ANOVA、卡方獨立性檢定、相關分析，以及 Seaborn 圖表 PNG／SVG 匯出。五大分析區皆提供一鍵自動分析；第六區可勾選報告內容並匯出 Word（DOCX）或 PDF 交接報告。

載入資料後，網站會自動整理欄位摘要、依資料型態執行可用的探索性檢定，並產生一張概覽圖。想調整圖表時，可按「手動調整圖表」前往繪圖區；完整設定預設收合，仍可調整圖型、配色、字型、尺寸及座標軸。

交接報告區可選擇資料概覽、缺失值、描述統計、自動檢定、手動執行的檢定、相關分析與已產生的圖表；全選可一次輸出完整報告。各分析區會分段包含統計數據、對應的 Seaborn 圖表及白話判讀；報告不含原始逐筆資料。

## 本機啟動

需要 Python 3.10 或更新版本。

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
py -m pip install -r requirements.txt
py web_app.py
```

啟動後在瀏覽器開啟 `http://127.0.0.1:8000`。也可在首頁載入內建範例資料。舊版 Streamlit 介面仍可用 `py -m streamlit run app.py` 啟動。

## GitHub 與部署

此版本使用 Flask 後端，GitHub Pages 無法執行分析 API，也不適用 Streamlit Community Cloud 的 `app.py` 啟動方式。若要從其他電腦或網路存取，請部署到支援 Python Web 服務的平台，例如 Render：

1. 將 GitHub 上的 `biostatistic` repository 連接到 Render，建立 Web Service。
2. Build Command 設為 `pip install -r requirements.txt`。
3. Start Command 設為 `gunicorn web_app:app --bind 0.0.0.0:$PORT --workers 1 --threads 4`。
4. 部署完成後，使用平台提供的 HTTPS 網址開啟網站。

本機開發仍可執行 `py web_app.py`。目前上傳資料只保存在服務程序記憶體中，服務重啟後會清除；網站尚未加入登入或存取控制，請勿上傳可識別個人的敏感資料。

## 分析說明

- 獨立樣本 t 檢定預設採 Welch，不假設兩組變異數相同；可切換 Student 等變異數檢定。成對檢定以同一列的兩個數值欄位形成配對，並採完整配對刪除。
- 單因子 ANOVA 可選一般等變異數分析或 Welch ANOVA。這裡提供整體檢定與各組描述統計，不自動執行事後比較。
- 卡方分析採 Pearson 卡方獨立性檢定；2×2 列聯表預設套用 Yates 校正，並顯示預期次數與 Cramér's V。
- 相關分析提供 Pearson、Spearman、Kendall 成對係數與未校正 p 值。資料缺失以成對完整觀測計算。
- 自動分析依欄位型態探索數值相關、類別分組差異及類別關聯；分組兩類時使用 Welch t 檢定，多類時使用 Welch ANOVA。這是便利的初步探索，不會推斷配對／重複測量或研究設計，也不會自動校正多重比較。
- 統計軟體的結果只有在資料、缺失值策略、變異數假設、尾數及校正方式一致時才適合直接比較。分析前仍須檢查獨立性、分布與其他檢定假設；本工具不取代專業判讀。
- 所有上傳資料只在目前 Flask 程序的記憶體中處理，不會寫入應用程式的資料檔案；重新啟動服務後資料會清除。

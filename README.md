# 霧嶼｜生物統計分析

簡約莫蘭迪色系的繁體中文統計分析網站。支援 CSV、Excel（XLSX／XLS）、缺失值檢視與處理、描述統計、t 檢定、單因子 ANOVA、卡方獨立性檢定、相關分析，以及 Seaborn 圖表 PNG／SVG 匯出。

## 本機啟動

需要 Python 3.10 或更新版本。

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
py -m pip install -r requirements.txt
py -m streamlit run app.py
```

啟動後依終端機顯示的網址（通常為 `http://localhost:8501`）開啟網站。也可在左側選單載入內建範例資料。

## GitHub 與部署

將本資料夾推送到 GitHub 後，可在 [Streamlit Community Cloud](https://share.streamlit.io/) 選擇此 repository 與 `app.py` 作為入口；雲端服務會依 `requirements.txt` 安裝 Python 套件，並依 `packages.txt` 安裝中文字型。

## 分析說明

- 獨立樣本 t 檢定預設採 Welch，不假設兩組變異數相同；可切換 Student 等變異數檢定。成對檢定以同一列的兩個數值欄位形成配對，並採完整配對刪除。
- 單因子 ANOVA 可選一般等變異數分析或 Welch ANOVA。這裡提供整體檢定與各組描述統計，不自動執行事後比較。
- 卡方分析採 Pearson 卡方獨立性檢定；2×2 列聯表預設套用 Yates 校正，並顯示預期次數與 Cramér's V。
- 相關分析提供 Pearson、Spearman、Kendall 成對係數與未校正 p 值。資料缺失以成對完整觀測計算。
- 統計軟體的結果只有在資料、缺失值策略、變異數假設、尾數及校正方式一致時才適合直接比較。分析前仍須檢查獨立性、分布與其他檢定假設；本工具不取代專業判讀。
- 所有上傳資料只在目前 Streamlit 工作階段記憶體中處理，不會寫入應用程式的資料檔案。

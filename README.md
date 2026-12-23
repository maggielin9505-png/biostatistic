# DoReMiSo｜生物統計分析

採用莫蘭迪色調的繁體中文生物統計分析網站。Flask 網頁版支援 CSV、Excel（XLSX／XLS）、缺失值檢視與處理、描述統計、有母數與無母數檢定、卡方獨立性檢定、相關分析、Kaplan–Meier／Log-Rank／Cox 存活分析，以及 Seaborn 圖表 PNG／SVG 匯出。Streamlit Cloud 工作台提供資料整理、描述統計、假設檢定、相關分析、圖表繪製及報告輸出；報告可勾選內容並匯出 Word（DOCX）或 PDF。

Streamlit 工作台提供資料型態與缺失值檢查、自動探索性分析及推薦圖表。想調整圖表時，可展開「手動調整圖表」，設定圖型、配色、字型、字級、尺寸及座標軸。

交接報告區可選擇資料概覽、缺失值、描述統計、自動檢定、手動執行的檢定、相關分析與已產生的圖表；全選可一次輸出完整報告。各分析區會分段包含統計數據、對應的 Seaborn 圖表及白話判讀；報告不含原始逐筆資料。

## 本機啟動

需要 Python 3.10 或更新版本。

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
py -m pip install -r requirements.txt
py web_app.py
```

Flask 網站啟動後在瀏覽器開啟 `http://127.0.0.1:8000`。Streamlit 工作台則執行：

```powershell
py -m streamlit run app.py
```

兩種介面都可載入一般範例資料。若 `測試檔案` 資料夾內有使用者提供的 Excel 範例，直接執行本機 Flask 時會額外顯示「病患原始資料」與「刪除 NA 後資料」按鈕；這些病患資料僅限本機載入，不會納入 GitHub 或公開部署。該資料夾已加入 `.gitignore`。

## GitHub 與部署

### Streamlit Community Cloud

Streamlit 入口檔位於 repository 根目錄的 `app.py`。部署步驟：

1. 到 [share.streamlit.io](https://share.streamlit.io/) 登入並連結 GitHub。
2. 選擇 repository `maggielin9505-png/biostatistic`、分支 `main`。
3. Main file path 填入 `app.py`，按下 Deploy。
4. 部署成功後使用 Streamlit Cloud 提供的網址。之後推送到 `main` 的變更會觸發重新部署。

本機也可執行 `py -m streamlit run app.py`。GitHub Pages 無法執行 Python 分析程式；若要部署 Flask 網站，可使用支援 Python Web Service 的平台，例如 Render：

1. 將 GitHub 上的 `biostatistic` repository 連接到 Render，建立 Web Service。
2. Build Command 設為 `pip install -r requirements.txt`。
3. Start Command 設為 `gunicorn web_app:app --bind 0.0.0.0:$PORT --workers 1 --threads 4`。
4. 部署完成後，使用平台提供的 HTTPS 網址開啟網站。

Flask 本機開發仍可執行 `py web_app.py`。上傳資料只保存在目前服務程序的記憶體中，重啟後會清除；網站尚未加入登入或存取控制，請勿上傳可識別個人的敏感資料。

## 操作提示

- 刪除含缺失值的列時，只檢查你選取的欄位；若未選欄位，才會檢查全部欄位。刪除含缺失值的欄時，也只會刪除所選欄位中有缺失值的欄。若處理會刪光資料，系統會拒絕操作並保留原資料。
- 假設檢定可選多個數值結果欄位逐一分析；成對 t 檢定會分析所選測量欄位的所有配對；卡方檢定會分析所選類別欄位的兩兩組合。相關分析可複選數值欄位產生矩陣。
- 多選欄位可直接勾選，不需要按住 `Ctrl`／`Command`。多項檢定的 p 值未自動進行多重比較校正。

## 分析說明

- 有母數檢定包含單一樣本 t、獨立樣本 t、成對 t、單因子 ANOVA、雙因子 ANOVA、ANCOVA 與單因子重複量數 ANOVA；無母數檢定包含 Mann–Whitney U、Wilcoxon 符號等級、Sign test、Kruskal–Wallis H 與 Friedman 檢定。
- 類別欄位可執行卡方獨立性檢定，並檢視觀察／期望次數與 Cramér's V；一次選取多欄會執行所有欄位配對。若有期望次數小於 5，請審慎評估卡方近似是否適用。
- 單一樣本 t 檢定需輸入假設母體平均數。雙因子 ANOVA 回報兩因子主效應與交互作用，使用 Type II 平方和，且每個因子組合至少需兩筆完整觀測值。ANCOVA 使用 Type II 平方和與線性數值共變數；需檢查各組斜率同質性。
- 重複量數 ANOVA 使用寬格式：每列一位受試者、每個測量欄位代表一個條件；只分析完整個案，採未校正球形性結果，且目前不支援組間因子。
- 存活分析使用非負數值生存時間，事件欄位必須編碼為 1（事件發生／死亡）或 0（設限）。可先在「資料整理」選擇恰有兩種非缺失類別的欄位，明確指定事件與設限類別並轉換為 1／0；事件狀態欄位只提供已編碼為 0／1 的欄位。分組為選填；選擇分組會產生 Kaplan–Meier 曲線及整體 Log-Rank 檢定。Cox 回歸將數值欄當連續共變數、類別欄以第一類作參照建立指標變數，使用 Efron ties；比例風險假設需另行檢查。各分析依所需欄位採完整觀測值。
- 存活分析另提供連續表現量中位數分群流程：低表現定義為 ≤ 中位數，高表現定義為 > 中位數；產生 Kaplan–Meier 曲線、Log-Rank、低表現為參考組的單變項 Cox HR／95% CI／p 值、Forest Plot，並可直接下載包含兩張圖的 Word 交接報告。
- 無母數配對檢定以同一列形成配對；Wilcoxon 排除零差值，Sign test 排除平手。Mann–Whitney 比較指定兩組，Kruskal–Wallis 使用分組欄位所有組別，Friedman 至少需要三個重複測量條件。
- 獨立樣本 t 檢定預設採 Welch，不假設兩組變異數相同；可切換 Student 等變異數檢定。成對檢定以同一列的兩個數值欄位形成配對，並採完整配對刪除。
- 單因子 ANOVA 可選一般等變異數分析或 Welch ANOVA。這裡提供整體檢定與各組描述統計，不自動執行事後比較。
- 卡方分析採 Pearson 卡方獨立性檢定；2×2 列聯表預設套用 Yates 校正，並顯示預期次數與 Cramér's V。
- 相關分析提供 Pearson、Spearman、Kendall 成對係數與未校正 p 值。資料缺失以成對完整觀測計算。
- 繪圖支援帶狀散點、蜂群、盒鬚、小提琴、增強盒鬚、點估計、長條、計數長條、直方、散佈、回歸散佈及熱圖。分析結果與圖表暫存在目前瀏覽器工作階段，可在報告區逐項勾選納入內容；重新整理頁面或載入新資料會清除暫存結果。
- 自動分析依欄位型態探索數值相關、類別分組差異及類別關聯；分組兩類時使用 Welch t 檢定，多類時使用 Welch ANOVA。這是便利的初步探索，不會推斷配對／重複測量或研究設計，也不會自動校正多重比較。
- 統計軟體的結果只有在資料、缺失值策略、變異數假設、尾數及校正方式一致時才適合直接比較。分析前仍須檢查獨立性、分布與其他檢定假設；本工具不取代專業判讀。
- 所有上傳資料只在目前 Flask 程序的記憶體中處理，不會寫入應用程式的資料檔案；重新啟動服務後資料會清除。

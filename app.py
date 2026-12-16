from __future__ import annotations

import io
from pathlib import Path

import matplotlib.pyplot as plt
import pandas as pd
import seaborn as sns
import streamlit as st
from matplotlib import font_manager

from statistics_utils import (
    anova_test,
    categorical_summary,
    correlation_tests,
    cramers_v,
    describe_numeric,
    independent_t_test,
    paired_t_test,
)


st.set_page_config(page_title="DoReMiSo | Biostatistics Analysis", page_icon="◌", layout="wide")

MORANDI = {
    "background": "#F4F1EC",
    "surface": "#FBF9F6",
    "ink": "#454744",
    "muted": "#777A73",
    "sage": "#9BAA9A",
    "blue": "#9EADB5",
    "rose": "#C6A7A0",
    "sand": "#C9B99F",
    "line": "#E5DED5",
}

st.markdown(
    f"""
    <style>
    .stApp {{ background: {MORANDI["background"]}; color: {MORANDI["ink"]}; }}
    [data-testid="stHeader"] {{ background: transparent; }}
    [data-testid="stSidebar"] {{ background: {MORANDI["surface"]}; }}
    div[data-testid="stMetric"] {{
        background: {MORANDI["surface"]}; border: 1px solid {MORANDI["line"]};
        padding: 14px 18px; border-radius: 12px;
    }}
    div.stButton > button, div.stDownloadButton > button {{
        border-radius: 8px; border-color: {MORANDI["sage"]}; color: {MORANDI["ink"]};
    }}
    h1, h2, h3 {{ color: {MORANDI["ink"]}; }}
    </style>
    """,
    unsafe_allow_html=True,
)


def read_upload(file, sheet_name=0):
    suffix = Path(file.name).suffix.lower()
    content = file.getvalue()
    if suffix == ".csv":
        last_error = None
        for encoding in ("utf-8-sig", "cp950", "big5", "latin1"):
            try:
                return pd.read_csv(
                    io.BytesIO(content),
                    encoding=encoding,
                    sep=None,
                    engine="python",
                    keep_default_na=True,
                    na_values=["", "NA", "N/A", "NULL", "null", "None"],
                )
            except (UnicodeDecodeError, pd.errors.ParserError) as error:
                last_error = error
        raise ValueError(f"無法讀取 CSV：{last_error}") from last_error
    if suffix in (".xlsx", ".xls"):
        return pd.read_excel(
            io.BytesIO(content),
            sheet_name=sheet_name,
            keep_default_na=True,
            na_values=["", "NA", "N/A", "NULL", "null", "None"],
        )
    raise ValueError("支援的格式為 CSV、XLSX、XLS。")


def format_value(value):
    if pd.isna(value):
        return "—"
    if isinstance(value, float):
        return f"{value:.4g}"
    return str(value)


def show_test_result(result):
    st.metric("統計量", format_value(result["statistic"]))
    st.metric("自由度", format_value(result["df"]))
    st.metric("p 值", format_value(result["pvalue"]))
    if result["pvalue"] < 0.05:
        st.info("在 α = 0.05 下，結果達統計顯著。")
    else:
        st.info("在 α = 0.05 下，結果未達統計顯著。")


def missing_value_panel(data):
    st.subheader("缺失值檢查與處理")
    missing = data.isna().sum()
    missing_table = pd.DataFrame(
        {"欄位": missing.index, "缺失數": missing.values, "缺失比例 (%)": (missing / len(data) * 100).round(2)}
    )
    missing_table = missing_table[missing_table["缺失數"] > 0]
    if missing_table.empty:
        st.success("目前資料沒有辨識到缺失值。")
    else:
        st.dataframe(missing_table, hide_index=True, width="stretch")
    action = st.selectbox(
        "缺失值處理方式",
        ["保留原狀", "刪除含缺失值的列", "刪除含缺失值的欄", "平均數補值", "中位數補值", "眾數補值", "指定常數補值"],
    )
    if action == "保留原狀":
        return data
    if action == "刪除含缺失值的列":
        cleaned = data.dropna()
    elif action == "刪除含缺失值的欄":
        cleaned = data.dropna(axis=1)
    else:
        columns = st.multiselect("套用欄位（不選則套用所有適用欄位）", list(data.columns))
        target_columns = columns or list(data.columns)
        cleaned = data.copy()
        if action in ("平均數補值", "中位數補值"):
            numeric_columns = [
                column for column in target_columns if pd.api.types.is_numeric_dtype(cleaned[column])
            ]
            for column in numeric_columns:
                fill_value = cleaned[column].mean() if action == "平均數補值" else cleaned[column].median()
                cleaned[column] = cleaned[column].fillna(fill_value)
            skipped = [column for column in target_columns if column not in numeric_columns]
            if skipped:
                st.caption("非數值欄位未補值：" + "、".join(map(str, skipped)))
        elif action == "眾數補值":
            for column in target_columns:
                modes = cleaned[column].mode(dropna=True)
                if not modes.empty:
                    cleaned[column] = cleaned[column].fillna(modes.iloc[0])
        else:
            constant = st.text_input("補值常數", value="未提供")
            for column in target_columns:
                cleaned[column] = cleaned[column].fillna(constant)
    st.caption(f"處理後資料：{len(cleaned):,} 列 × {len(cleaned.columns):,} 欄")
    return cleaned


def render_descriptive(data):
    numeric = data.select_dtypes(include="number")
    left, right = st.columns(2)
    with left:
        st.markdown("#### 數值欄位")
        if numeric.empty:
            st.info("沒有數值欄位。")
        else:
            st.dataframe(describe_numeric(numeric), width="stretch")
    with right:
        st.markdown("#### 類別欄位")
        categorical = data.select_dtypes(exclude="number")
        if categorical.empty:
            st.info("沒有類別欄位。")
        else:
            column = st.selectbox("檢視欄位", categorical.columns, key="desc_categorical")
            st.dataframe(categorical_summary(categorical[column]), width="stretch")


def render_t_test(data):
    test_type = st.radio("檢定形式", ["獨立樣本 t 檢定", "成對樣本 t 檢定"], horizontal=True)
    alternative = st.selectbox(
        "對立假設", ["雙尾：不相等", "單尾：第一組較大", "單尾：第一組較小"]
    )
    alt = {
        "雙尾：不相等": "two-sided",
        "單尾：第一組較大": "greater",
        "單尾：第一組較小": "less",
    }[alternative]
    numeric_columns = list(data.select_dtypes(include="number").columns)
    if test_type == "獨立樣本 t 檢定":
        categorical = list(data.select_dtypes(exclude="number").columns)
        if not categorical or not numeric_columns:
            st.warning("此分析需要一個類別分組欄位和一個數值欄位。")
            return
        group_column = st.selectbox("分組欄位", categorical, key="tt_group")
        value_column = st.selectbox("數值欄位", numeric_columns, key="tt_value")
        groups = list(data[group_column].dropna().unique())
        if len(groups) < 2:
            st.warning("分組欄位至少需要兩組資料。")
            return
        selected_groups = st.multiselect("比較組別（選兩組）", groups, default=groups[:2], max_selections=2)
        equal_var = st.checkbox("假設兩組變異數相等（Student；未勾選為 Welch）", value=False)
        if len(selected_groups) == 2:
            result = independent_t_test(
                data, group_column, value_column, selected_groups, equal_var=equal_var, alternative=alt
            )
            show_test_result(result)
            st.caption(
                f"樣本數：{result['n1']}、{result['n2']}；平均數："
                f"{format_value(result['mean1'])}、{format_value(result['mean2'])}；"
                f"平均差（第一組 − 第二組）：{format_value(result['mean_difference'])}"
            )
    else:
        if len(numeric_columns) < 2:
            st.warning("成對樣本 t 檢定需要兩個數值欄位；每列視為一對觀測值。")
            return
        first = st.selectbox("第一個測量欄位", numeric_columns, key="paired_first")
        second = st.selectbox("第二個測量欄位", [c for c in numeric_columns if c != first], key="paired_second")
        result = paired_t_test(data[first], data[second], alternative=alt)
        show_test_result(result)
        st.caption(
            f"完整配對數：{result['n']}；平均差（第一欄 − 第二欄）："
            f"{format_value(result['mean_difference'])}"
        )


def render_anova(data):
    numeric_columns = list(data.select_dtypes(include="number").columns)
    categorical = list(data.select_dtypes(exclude="number").columns)
    if not numeric_columns or not categorical:
        st.warning("此分析需要一個類別分組欄位和一個數值欄位。")
        return
    group_column = st.selectbox("分組欄位", categorical, key="anova_group")
    value_column = st.selectbox("數值欄位", numeric_columns, key="anova_value")
    equal_var = st.checkbox("假設各組變異數相等（一般單因子 ANOVA）", value=True)
    result = anova_test(data, group_column, value_column, equal_var=equal_var)
    show_test_result(result)
    st.caption(f"組數：{result['groups']}；總樣本數：{result['n']}")
    st.dataframe(result["group_summary"], hide_index=True, width="stretch")


def render_chi_square(data):
    columns = list(data.columns)
    if len(columns) < 2:
        st.warning("卡方獨立性檢定需要兩個類別欄位。")
        return
    first = st.selectbox("變項一", columns, key="chi_first")
    second = st.selectbox("變項二", [c for c in columns if c != first], key="chi_second")
    correction = st.checkbox("2×2 表使用 Yates 連續性校正", value=True)
    table = pd.crosstab(data[first], data[second])
    if table.shape[0] < 2 or table.shape[1] < 2:
        st.warning("兩個欄位都至少需要兩個有效類別。")
        return
    from scipy.stats import chi2_contingency

    statistic, pvalue, df, expected = chi2_contingency(table, correction=correction)
    result = {"statistic": statistic, "pvalue": pvalue, "df": df}
    show_test_result(result)
    st.caption(f"Cramér's V：{format_value(cramers_v(statistic, table.to_numpy()))}")
    st.markdown("#### 觀察次數")
    st.dataframe(table, width="stretch")
    st.caption("預期次數（若多數格子小於 5，請審慎解讀 Pearson 卡方近似）：")
    st.dataframe(pd.DataFrame(expected, index=table.index, columns=table.columns), width="stretch")


def render_correlation(data):
    numeric = data.select_dtypes(include="number")
    if numeric.shape[1] < 2:
        st.warning("相關分析至少需要兩個數值欄位。")
        return
    method = st.selectbox("相關係數", ["Pearson", "Spearman", "Kendall"])
    columns = st.multiselect("分析欄位", list(numeric.columns), default=list(numeric.columns))
    if len(columns) < 2:
        st.warning("請至少選擇兩個欄位。")
        return
    matrix = numeric[columns].corr(method=method.lower())
    st.dataframe(matrix.style.format("{:.4f}"), width="stretch")
    tests = correlation_tests(numeric[columns], method=method.lower())
    st.markdown("#### 成對檢定")
    st.dataframe(tests, hide_index=True, width="stretch")
    st.caption("p 值為未校正的成對檢定結果；大量比較時請考慮多重比較校正。")


def render_plots(data):
    plot_type = st.selectbox("圖表類型", ["散佈圖", "直方圖", "箱形圖", "小提琴圖", "長條圖", "相關熱圖"])
    numeric = list(data.select_dtypes(include="number").columns)
    columns = list(data.columns)
    palette = st.selectbox("Seaborn 配色", ["deep", "muted", "pastel", "Set2", "Set3", "colorblind", "husl"])
    if plot_type in ("散佈圖", "直方圖", "箱形圖", "小提琴圖", "長條圖") and not numeric:
        st.warning("目前資料沒有數值欄位可供繪圖。")
        return

    x = y = hue = None
    if plot_type in ("散佈圖", "相關熱圖"):
        if len(numeric) < 2:
            st.warning("此圖表至少需要兩個數值欄位。")
            return
        if plot_type == "散佈圖":
            x = st.selectbox("X 軸", numeric, key="plot_scatter_x")
            y = st.selectbox("Y 軸", [c for c in numeric if c != x], key="plot_scatter_y")
            hue_options = ["不分組"] + list(data.select_dtypes(exclude="number").columns)
            hue_choice = st.selectbox("顏色分組", hue_options)
            hue = None if hue_choice == "不分組" else hue_choice
    elif plot_type == "直方圖":
        x = st.selectbox("數值欄位", numeric, key="plot_hist_x")
        hue_options = ["不分組"] + list(data.select_dtypes(exclude="number").columns)
        hue_choice = st.selectbox("顏色分組", hue_options)
        hue = None if hue_choice == "不分組" else hue_choice
        bins = st.slider("分箱數", 5, 100, 30)
        kde = st.checkbox("疊加 KDE 密度曲線", value=False)
    elif plot_type in ("箱形圖", "小提琴圖", "長條圖"):
        x_options = list(data.select_dtypes(exclude="number").columns) or numeric
        x = st.selectbox("X 軸（類別）", x_options, key="plot_category_x")
        y = st.selectbox("Y 軸（數值）", numeric, key="plot_category_y")
        hue_options = ["不分組"] + [c for c in data.select_dtypes(exclude="number").columns if c != x]
        hue_choice = st.selectbox("顏色分組", hue_options)
        hue = None if hue_choice == "不分組" else hue_choice

    with st.expander("圖表外觀與座標軸", expanded=True):
        c1, c2, c3 = st.columns(3)
        with c1:
            title = st.text_input("標題", value=plot_type)
            x_label = st.text_input("X 軸標籤", value=str(x or ""))
            y_label = st.text_input("Y 軸標籤", value=str(y or ("密度" if plot_type == "直方圖" else "")))
            installed_fonts = {font.name for font in font_manager.fontManager.ttflist}
            font_options = [
                name
                for name in (
                    "Microsoft JhengHei",
                    "Microsoft YaHei",
                    "Noto Sans CJK TC",
                    "Noto Sans CJK SC",
                    "PingFang TC",
                    "Heiti TC",
                    "WenQuanYi Zen Hei",
                    "DejaVu Sans",
                )
                if name in installed_fonts
            ] + ["sans-serif", "serif", "monospace"]
            default_font = next(
                (name for name in font_options if name in {"Microsoft JhengHei", "Noto Sans CJK TC", "PingFang TC"}),
                "sans-serif",
            )
            font_family = st.selectbox(
                "字型", font_options, index=font_options.index(default_font)
            )
        with c2:
            font_size = st.slider("字級", 8, 28, 12)
            width = st.slider("圖寬（英吋）", 4, 16, 8)
            height = st.slider("圖高（英吋）", 3, 12, 5)
            rotation = st.slider("X 軸刻度旋轉角度", 0, 90, 0)
        with c3:
            x_min = st.text_input("X 軸下限（留白為自動）")
            x_max = st.text_input("X 軸上限（留白為自動）")
            x_step = st.text_input("X 軸刻度間距（留白為自動）")
            y_min = st.text_input("Y 軸下限（留白為自動）")
            y_max = st.text_input("Y 軸上限（留白為自動）")
            y_step = st.text_input("Y 軸刻度間距（留白為自動）")
        custom_colors = st.checkbox("自訂主要顏色")
        colors = None
        if custom_colors:
            color_cols = st.columns(4)
            colors = [
                color_cols[0].color_picker("色彩 1", "#9BAA9A"),
                color_cols[1].color_picker("色彩 2", "#9EADB5"),
                color_cols[2].color_picker("色彩 3", "#C6A7A0"),
                color_cols[3].color_picker("色彩 4", "#C9B99F"),
            ]

    with plt.rc_context({"font.family": font_family, "font.size": font_size}):
        fig, ax = plt.subplots(figsize=(width, height), layout="constrained")
        sns.set_style("whitegrid", {"grid.color": MORANDI["line"]})
        palette_value = colors if colors else palette
        plot_style = {"hue": hue, "ax": ax}
        if hue:
            plot_style["palette"] = palette_value
        else:
            plot_style["color"] = colors[0] if colors else sns.color_palette(palette, n_colors=1)[0]
        if plot_type == "散佈圖":
            sns.scatterplot(data=data, x=x, y=y, **plot_style)
        elif plot_type == "直方圖":
            sns.histplot(data=data, x=x, bins=bins, kde=kde, **plot_style)
        elif plot_type == "箱形圖":
            sns.boxplot(data=data, x=x, y=y, **plot_style)
        elif plot_type == "小提琴圖":
            sns.violinplot(data=data, x=x, y=y, **plot_style)
        elif plot_type == "長條圖":
            sns.barplot(data=data, x=x, y=y, errorbar=("ci", 95), **plot_style)
        else:
            sns.heatmap(data[numeric].corr(), annot=True, fmt=".2f", cmap="vlag", center=0, ax=ax)
        ax.set_title(title)
        ax.set_xlabel(x_label)
        ax.set_ylabel(y_label)
        ax.tick_params(axis="x", labelrotation=rotation)

        def apply_axis(axis, set_limits, minimum, maximum, step):
            try:
                low = float(minimum) if minimum.strip() else None
                high = float(maximum) if maximum.strip() else None
                interval = float(step) if step.strip() else None
                if low is not None or high is not None:
                    set_limits(bottom=low, top=high)
                if interval is not None:
                    if interval <= 0:
                        raise ValueError("刻度間距必須大於 0")
                    from matplotlib.ticker import MultipleLocator

                    axis.set_major_locator(MultipleLocator(interval))
            except ValueError as error:
                plt.close(fig)
                st.error(f"座標軸設定無效：{error}")
                st.stop()

        apply_axis(ax.xaxis, ax.set_xlim, x_min, x_max, x_step)
        apply_axis(ax.yaxis, ax.set_ylim, y_min, y_max, y_step)
        st.pyplot(fig, width="stretch")
        png = io.BytesIO()
        svg = io.BytesIO()
        fig.savefig(png, format="png", dpi=300, bbox_inches="tight")
        fig.savefig(svg, format="svg", bbox_inches="tight")
        st.download_button("下載 PNG（300 dpi）", png.getvalue(), "biostat_plot.png", "image/png")
        st.download_button("下載 SVG", svg.getvalue(), "biostat_plot.svg", "image/svg+xml")
        plt.close(fig)


st.title("DoReMiSo｜生物統計分析")
st.markdown("以安靜的莫蘭迪色調，整理資料、完成常用統計檢定並輸出圖表。")

with st.sidebar:
    st.header("匯入資料")
    uploaded_file = st.file_uploader("選擇資料檔", type=["csv", "xlsx", "xls"])
    if uploaded_file is not None:
        sheet = 0
        if Path(uploaded_file.name).suffix.lower() in (".xlsx", ".xls"):
            try:
                excel_file = pd.ExcelFile(io.BytesIO(uploaded_file.getvalue()))
                sheet = st.selectbox("工作表", excel_file.sheet_names)
            except (ValueError, OSError, ImportError) as error:
                st.error(f"無法讀取 Excel 工作表：{error}")
                st.stop()
        try:
            st.session_state["raw_data"] = read_upload(uploaded_file, sheet)
            st.session_state["source_name"] = uploaded_file.name
        except (ValueError, OSError, pd.errors.ParserError, ImportError) as error:
            st.error(f"檔案讀取失敗：{error}")
            st.stop()
    if st.button("載入範例資料"):
        st.session_state["raw_data"] = pd.DataFrame(
            {
                "組別": ["對照", "對照", "對照", "對照", "治療", "治療", "治療", "治療"],
                "治療前": [10.2, 9.8, 11.1, 10.5, 10.0, 9.4, 10.2, 10.8],
                "治療後": [10.5, 10.1, 11.0, 10.8, 12.1, 11.5, 12.6, 11.9],
                "年齡": [25, 30, 28, 34, 26, 31, 29, 33],
                "性別": ["女", "男", "女", "女", "男", "女", "男", "女"],
            }
        )
        st.session_state["source_name"] = "範例資料"

if "raw_data" not in st.session_state:
    st.info("請從左側上傳 CSV／Excel，或載入範例資料開始分析。")
    st.stop()

raw_data = st.session_state["raw_data"]
with st.expander("原始資料預覽", expanded=False):
    st.caption(f"來源：{st.session_state.get('source_name', '資料')}　|　{len(raw_data):,} 列 × {len(raw_data.columns):,} 欄")
    st.dataframe(raw_data.head(100), width="stretch")

data = missing_value_panel(raw_data)
csv_bytes = data.to_csv(index=False).encode("utf-8-sig")
st.download_button("下載目前資料（CSV）", csv_bytes, "cleaned_data.csv", "text/csv")

tabs = st.tabs(["描述統計", "t 檢定", "ANOVA", "卡方檢定", "相關分析", "Seaborn 繪圖"])
with tabs[0]:
    render_descriptive(data)
with tabs[1]:
    render_t_test(data)
with tabs[2]:
    render_anova(data)
with tabs[3]:
    render_chi_square(data)
with tabs[4]:
    render_correlation(data)
with tabs[5]:
    render_plots(data)

st.caption(
    "分析採用 SciPy／Statsmodels 標準程序。請確認資料型態、獨立性、分布及檢定假設；"
    "與其他軟體比較時，請統一缺失值政策、變異數假設、單／雙尾選項及連續性校正。"
)

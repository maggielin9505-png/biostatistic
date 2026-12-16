from __future__ import annotations

import base64
import hashlib
import io
import uuid
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd
import streamlit as st
from web_app import (
    DATASETS as API_DATASETS,
    app as API_APP,
    build_report_blocks,
    create_docx_report,
    create_pdf_report,
)
import matplotlib.pyplot as plt
import seaborn as sns
from matplotlib import font_manager

from statistics_utils import (
    anova_test,
    cramers_v,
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


def new_analysis_cache():
    return {
        "automatic": None,
        "descriptive": None,
        "manual_tests": [],
        "correlation": None,
        "charts": [],
        "automatic_chart": None,
    }


def to_report_value(value):
    if isinstance(value, pd.DataFrame):
        return value.to_dict(orient="records")
    if isinstance(value, pd.Series):
        return value.to_dict()
    if isinstance(value, np.ndarray):
        return [to_report_value(item) for item in value.tolist()]
    if isinstance(value, np.generic):
        return to_report_value(value.item())
    if isinstance(value, dict):
        return {str(key): to_report_value(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [to_report_value(item) for item in value]
    if isinstance(value, float) and not np.isfinite(value):
        return None
    return value


def api_response(path, data, payload=None):
    session_id = st.session_state.setdefault("api_session_id", uuid.uuid4().hex)
    API_DATASETS[session_id] = data.copy()
    body = {"session_id": session_id, **(payload or {})}
    try:
        with API_APP.test_client() as client:
            response = client.post(path, json=body)
    finally:
        API_DATASETS.pop(session_id, None)
    if response.status_code != 200:
        error = response.get_json(silent=True) or {}
        raise ValueError(error.get("error", "分析服務發生錯誤。"))
    return response


def sync_analysis_context(raw_data, data, source_name):
    digest = hashlib.sha256()
    digest.update(str(source_name).encode("utf-8"))
    for frame in (raw_data, data):
        digest.update(repr((tuple(map(str, frame.columns)), tuple(map(str, frame.dtypes)))).encode("utf-8"))
        try:
            values = pd.util.hash_pandas_object(frame, index=True, categorize=True)
        except TypeError:
            values = pd.util.hash_pandas_object(frame.astype("string"), index=True, categorize=True)
        digest.update(values.values.tobytes())
    signature = digest.hexdigest()
    if st.session_state.get("analysis_context_signature") != signature:
        st.session_state["analysis_context_signature"] = signature
        st.session_state["analysis_cache"] = new_analysis_cache()
        st.session_state.pop("report_download", None)


def cache_manual_test(name, result):
    cache = st.session_state.setdefault("analysis_cache", new_analysis_cache())
    stored = {"name": name, "result": to_report_value(result)}
    cache["manual_tests"] = [
        item for item in cache["manual_tests"] if item.get("name") != name
    ] + [stored]


def get_manual_test(name):
    cache = st.session_state.setdefault("analysis_cache", new_analysis_cache())
    return next(
        (item["result"] for item in cache["manual_tests"] if item.get("name") == name),
        None,
    )


def ensure_automatic_analysis(data):
    cache = st.session_state.setdefault("analysis_cache", new_analysis_cache())
    if cache["automatic"] is None:
        cache["automatic"] = api_response("/api/analysis/automatic", data).get_json()
    return cache["automatic"]


def ensure_automatic_chart(data):
    cache = st.session_state.setdefault("analysis_cache", new_analysis_cache())
    analysis = ensure_automatic_analysis(data)
    spec = analysis.get("chart")
    if not spec:
        return None
    if cache["automatic_chart"] is None:
        response = api_response(
            "/api/plot",
            data,
            {
                **spec,
                "palette": "morandi",
                "font_family": "Microsoft JhengHei",
                "format": "png",
            },
        )
        cache["automatic_chart"] = {
            "title": spec.get("title", "自動建議圖"),
            "caption": spec.get("description", ""),
            "png": response.data,
        }
    return cache["automatic_chart"]


def render_auto_analysis(data):
    cache = st.session_state.setdefault("analysis_cache", new_analysis_cache())
    if st.button("一鍵自動分析", key="automatic_analysis_button"):
        cache["automatic"] = None
        cache["automatic_chart"] = None
        try:
            with st.spinner("正在依欄位型態分析資料…"):
                ensure_automatic_analysis(data)
        except ValueError as error:
            st.error(f"自動分析失敗：{error}")
    if cache["automatic"] is None:
        st.info("按「一鍵自動分析」，系統會依欄位型態探索適用的統計方法。")
        return
    analysis = cache["automatic"]
    st.markdown("#### 數值欄位摘要")
    if analysis.get("numeric_summary"):
        st.dataframe(pd.DataFrame(analysis["numeric_summary"]), hide_index=True, width="stretch")
    else:
        st.info("沒有數值欄位。")
    st.markdown("#### 類別欄位摘要")
    if analysis.get("categorical_summary"):
        st.dataframe(pd.DataFrame(analysis["categorical_summary"]), hide_index=True, width="stretch")
    else:
        st.info("沒有類別欄位。")
    st.markdown("#### 自動選擇的檢定")
    if analysis.get("tests"):
        st.dataframe(pd.DataFrame(analysis["tests"]), hide_index=True, width="stretch")
    else:
        st.info("目前資料沒有足夠樣本可執行自動檢定。")
    for caution in analysis.get("cautions", []):
        st.caption(caution)
    try:
        chart = ensure_automatic_chart(data)
        if chart:
            st.markdown("#### 自動建議圖表")
            st.image(chart["png"], caption=chart["caption"], use_container_width=True)
            st.download_button(
                "下載自動建議圖（PNG）",
                chart["png"],
                "DoReMiSo_automatic_chart.png",
                "image/png",
                key="automatic_chart_download",
            )
    except ValueError as error:
        st.warning(f"目前無法產生自動建議圖：{error}")


def render_report(data):
    cache = st.session_state.setdefault("analysis_cache", new_analysis_cache())
    st.markdown("#### 選擇報告章節")
    section_labels = [
        ("overview", "資料概覽"),
        ("missing", "缺失值檢查"),
        ("descriptive", "描述統計"),
        ("automatic", "自動檢定與探索結果"),
        ("manual_tests", "已執行的手動假設檢定"),
        ("correlation", "相關分析"),
        ("charts", "已產生的自訂圖表"),
    ]
    selections = [
        key for key, label in section_labels
        if st.checkbox(label, value=True, key=f"report_{key}")
    ]
    title = st.text_input("報告名稱", value="生物統計分析交接報告", max_chars=100)
    file_format = st.selectbox("匯出格式", ["DOCX", "PDF"])
    if st.button("產生交接報告", type="primary", key="generate_report"):
        if not selections:
            st.error("請至少選擇一個報告章節。")
        elif not title.strip():
            st.error("請輸入報告名稱。")
        else:
            try:
                with st.spinner("正在整理分析結果與圖表…"):
                    if "descriptive" in selections and cache["descriptive"] is None:
                        cache["descriptive"] = api_response(
                            "/api/analysis/descriptive", data
                        ).get_json()
                    if "automatic" in selections:
                        ensure_automatic_analysis(data)
                    if "correlation" in selections and cache["correlation"] is None:
                        numeric_columns = list(data.select_dtypes(include="number").columns)
                        if len(numeric_columns) >= 2:
                            cache["correlation"] = api_response(
                                "/api/analysis/correlation",
                                data,
                                {"method": "pearson", "columns": numeric_columns},
                            ).get_json()
                        else:
                            cache["correlation"] = {
                                "matrix": None,
                                "tests": [],
                                "note": "至少需要兩個數值欄位才能執行相關分析。",
                            }
                    results = {
                        "automatic": cache["automatic"],
                        "descriptive": cache["descriptive"],
                        "manual_tests": cache["manual_tests"],
                        "correlation": cache["correlation"],
                        "charts": cache["charts"],
                    }
                    blocks = build_report_blocks(
                        data,
                        selections,
                        results,
                        st.session_state.get("source_name", "工作階段資料"),
                    )
                    generated_at = datetime.now().astimezone().strftime("%Y-%m-%d %H:%M")
                    if file_format == "DOCX":
                        output = create_docx_report(title.strip(), generated_at, blocks)
                        mime = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
                        extension = "docx"
                    else:
                        output = create_pdf_report(title.strip(), generated_at, blocks)
                        mime = "application/pdf"
                        extension = "pdf"
                    st.session_state["report_download"] = {
                        "data": output.getvalue(),
                        "mime": mime,
                        "filename": f"DoReMiSo_交接報告.{extension}",
                    }
            except (ValueError, TypeError, KeyError) as error:
                st.error(f"報告產生失敗：{error}")
    report_file = st.session_state.get("report_download")
    if report_file:
        st.download_button(
            "下載交接報告",
            report_file["data"],
            report_file["filename"],
            report_file["mime"],
            key="report_download_button",
        )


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
        key="missing_action",
    )
    if action == "保留原狀":
        return data
    if action == "刪除含缺失值的列":
        cleaned = data.dropna()
    elif action == "刪除含缺失值的欄":
        cleaned = data.dropna(axis=1)
    else:
        columns = st.multiselect(
            "套用欄位（不選則套用所有適用欄位）",
            list(data.columns),
            key="missing_columns",
        )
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
            constant = st.text_input("補值常數", value="未提供", key="missing_constant")
            for column in target_columns:
                cleaned[column] = cleaned[column].fillna(constant)
    st.caption(f"處理後資料：{len(cleaned):,} 列 × {len(cleaned.columns):,} 欄")
    return cleaned


def render_descriptive(data):
    cache = st.session_state.setdefault("analysis_cache", new_analysis_cache())
    if st.button("一鍵更新描述統計", key="descriptive_auto"):
        cache["descriptive"] = None
    if cache["descriptive"] is None:
        cache["descriptive"] = api_response("/api/analysis/descriptive", data).get_json()
    summary = cache["descriptive"]
    left, right = st.columns(2)
    with left:
        st.markdown("#### 數值欄位")
        numeric_summary = summary.get("numeric", [])
        if not numeric_summary:
            st.info("沒有數值欄位。")
        else:
            st.dataframe(pd.DataFrame(numeric_summary).set_index("欄位"), width="stretch")
            numeric_columns = list(data.select_dtypes(include="number").columns)
            chart_column = st.selectbox("查看數值分布", numeric_columns, key="descriptive_histogram")
            figure, axis = plt.subplots(figsize=(7, 4), layout="constrained")
            sns.histplot(data=data, x=chart_column, kde=data[chart_column].dropna().nunique() > 2, ax=axis, color=MORANDI["rose"])
            axis.set_title(f"{chart_column}分布")
            st.pyplot(figure, width="stretch")
            plt.close(figure)
    with right:
        st.markdown("#### 類別欄位")
        categorical_summary_data = summary.get("categorical", [])
        if not categorical_summary_data:
            st.info("沒有類別欄位。")
        else:
            columns = [entry["column"] for entry in categorical_summary_data]
            column = st.selectbox("檢視欄位", columns, key="desc_categorical")
            selected = next(entry for entry in categorical_summary_data if entry["column"] == column)
            counts = pd.DataFrame(selected["summary"])
            st.dataframe(counts, hide_index=True, width="stretch")
            if not counts.empty:
                st.bar_chart(counts.set_index("類別")["次數"])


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
        test_name = (
            f"獨立樣本 t 檢定：{group_column} × {value_column} "
            f"（{'、'.join(map(str, selected_groups))}；{alternative}；"
            f"{'Student' if equal_var else 'Welch'}）"
        )
        if st.button("執行 t 檢定", key="run_independent_t_test"):
            if len(selected_groups) == 2:
                result = independent_t_test(
                    data, group_column, value_column, selected_groups, equal_var=equal_var, alternative=alt
                )
                cache_manual_test(test_name, result)
            else:
                st.warning("請選擇兩組資料再執行檢定。")
        result = get_manual_test(test_name)
        if result:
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
        test_name = f"成對樣本 t 檢定：{first} × {second}（{alternative}）"
        if st.button("執行成對 t 檢定", key="run_paired_t_test"):
            cache_manual_test(test_name, paired_t_test(data[first], data[second], alternative=alt))
        result = get_manual_test(test_name)
        if result:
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
    test_name = f"ANOVA：{group_column} × {value_column}（{'等變異' if equal_var else 'Welch'}）"
    if st.button("執行 ANOVA", key="run_anova"):
        cache_manual_test(test_name, anova_test(data, group_column, value_column, equal_var=equal_var))
    result = get_manual_test(test_name)
    if result:
        show_test_result(result)
        st.caption(f"組數：{result['groups']}；總樣本數：{result['n']}")
        st.dataframe(pd.DataFrame(result["group_summary"]), hide_index=True, width="stretch")


def render_chi_square(data):
    columns = list(data.select_dtypes(exclude="number").columns)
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
    test_name = f"卡方檢定：{first} × {second}（{'含' if correction else '不含'} Yates 校正）"
    if st.button("執行卡方檢定", key="run_chi_square"):
        from scipy.stats import chi2_contingency

        statistic, pvalue, df, expected = chi2_contingency(table, correction=correction)
        cache_manual_test(
            test_name,
            {
                "statistic": statistic,
                "pvalue": pvalue,
                "df": df,
                "cramers_v": cramers_v(statistic, table.to_numpy()),
                "observed": {
                    "columns": [str(value) for value in table.columns],
                    "index": [str(value) for value in table.index],
                    "data": table.to_numpy().tolist(),
                },
                "expected": {
                    "columns": [str(value) for value in table.columns],
                    "index": [str(value) for value in table.index],
                    "data": expected.tolist(),
                },
            },
        )
    result = get_manual_test(test_name)
    if result:
        show_test_result(result)
        st.caption(f"Cramér's V：{format_value(result['cramers_v'])}")
        st.markdown("#### 觀察次數")
        st.dataframe(table, width="stretch")
        st.caption("預期次數（若多數格子小於 5，請審慎解讀 Pearson 卡方近似）：")
        expected = result["expected"]
        st.dataframe(pd.DataFrame(expected["data"], index=expected["index"], columns=expected["columns"]), width="stretch")


def render_correlation(data):
    numeric = data.select_dtypes(include="number")
    if numeric.shape[1] < 2:
        st.warning("相關分析至少需要兩個數值欄位。")
        return
    cache = st.session_state.setdefault("analysis_cache", new_analysis_cache())
    if st.button("一鍵分析所有數值欄位（Pearson）", key="correlation_auto"):
        cache["correlation"] = api_response(
            "/api/analysis/correlation",
            data,
            {"method": "pearson", "columns": list(numeric.columns)},
        ).get_json()
        st.session_state["correlation_method"] = "Pearson"
        st.session_state["correlation_columns"] = list(numeric.columns)
    method = st.selectbox(
        "相關係數",
        ["Pearson", "Spearman", "Kendall"],
        key="correlation_method",
    )
    columns = st.multiselect(
        "分析欄位",
        list(numeric.columns),
        default=list(numeric.columns),
        key="correlation_columns",
    )
    if len(columns) < 2:
        st.warning("請至少選擇兩個欄位。")
        return
    result = api_response(
        "/api/analysis/correlation",
        data,
        {"method": method.lower(), "columns": columns},
    ).get_json()
    cache["correlation"] = result
    matrix_data = result["matrix"]
    matrix = pd.DataFrame(
        matrix_data["data"],
        columns=matrix_data["columns"],
        index=matrix_data["index"],
    )
    st.dataframe(matrix.style.format("{:.4f}"), width="stretch")
    st.markdown("#### 成對檢定")
    st.dataframe(pd.DataFrame(result["tests"]), hide_index=True, width="stretch")
    figure, axis = plt.subplots(figsize=(7, 5), layout="constrained")
    sns.heatmap(matrix, annot=True, fmt=".2f", cmap="vlag", center=0, ax=axis)
    axis.set_title(f"{method}相關係數矩陣")
    st.pyplot(figure, width="stretch")
    plt.close(figure)
    st.caption("p 值為未校正的成對檢定結果；大量比較時請考慮多重比較校正。")


def render_chart_recommendation(data):
    if st.button("自動推薦並繪製圖表", key="automatic_chart_button"):
        try:
            with st.spinner("正在依資料型態選擇圖表…"):
                ensure_automatic_chart(data)
        except ValueError as error:
            st.error(f"自動繪圖失敗：{error}")
    chart = st.session_state.setdefault("analysis_cache", new_analysis_cache()).get("automatic_chart")
    if chart:
        st.image(chart["png"], caption=chart["caption"], use_container_width=True)
        st.download_button(
            "下載推薦圖表（PNG）",
            chart["png"],
            "DoReMiSo_recommended_chart.png",
            "image/png",
            key="recommended_chart_download",
        )


def render_plots(data):
    plot_type = st.selectbox("圖表類型", ["散佈圖", "直方圖", "箱形圖", "小提琴圖", "長條圖", "相關熱圖"])
    numeric = list(data.select_dtypes(include="number").columns)
    columns = list(data.columns)
    palette = st.selectbox("Seaborn 配色", ["morandi", "deep", "muted", "pastel", "Set2", "Set3", "colorblind", "husl"])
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
        morandi_colors = [
            MORANDI["sage"],
            MORANDI["blue"],
            MORANDI["rose"],
            MORANDI["sand"],
            "#B8AFC0",
            "#A9B7B0",
        ]
        palette_value = colors if colors else (morandi_colors if palette == "morandi" else palette)
        plot_style = {"hue": hue, "ax": ax}
        if hue:
            plot_style["palette"] = palette_value
        else:
            plot_style["color"] = colors[0] if colors else (
                morandi_colors[0] if palette == "morandi" else sns.color_palette(palette, n_colors=1)[0]
            )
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
                if low is not None and not np.isfinite(low):
                    raise ValueError("座標軸下限必須是有限數值")
                if high is not None and not np.isfinite(high):
                    raise ValueError("座標軸上限必須是有限數值")
                if low is not None and high is not None and low >= high:
                    raise ValueError("座標軸下限必須小於上限")
                if low is not None or high is not None:
                    set_limits(low, high)
                if interval is not None:
                    if not np.isfinite(interval) or interval <= 0:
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
        png_bytes = png.getvalue()
        svg_bytes = svg.getvalue()
        cache = st.session_state.setdefault("analysis_cache", new_analysis_cache())
        caption = f"{plot_type} ・ {x or '、'.join(map(str, numeric))}"
        chart_entry = {
            "title": title,
            "caption": caption,
            "image": f"data:image/png;base64,{base64.b64encode(png_bytes).decode('ascii')}",
        }
        cache["charts"] = [
            item for item in cache["charts"] if item.get("title") != title
        ] + [chart_entry]
        st.download_button("下載 PNG（300 dpi）", png_bytes, "biostat_plot.png", "image/png")
        st.download_button("下載 SVG", svg_bytes, "biostat_plot.svg", "image/svg+xml")
        plt.close(fig)


st.title("DoReMiSo｜生物統計分析")
st.markdown("以安靜的莫蘭迪色調，整理資料、完成常用統計檢定並輸出圖表與交接報告。")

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
sync_analysis_context(raw_data, data, st.session_state.get("source_name", "工作階段資料"))
csv_bytes = data.to_csv(index=False).encode("utf-8-sig")
tabs = st.tabs(["資料整理", "描述統計", "假設檢定", "相關分析", "圖表繪製", "報告輸出"])
with tabs[0]:
    st.subheader("資料整理與欄位辨識")
    st.caption("先確認欄位型態與缺失值，再選擇是否處理；下方分析皆使用目前處理後的資料。")
    if st.button("一鍵自動檢查欄位與缺失值", key="automatic_data_check"):
        st.session_state["data_quality_checked"] = True
    if st.session_state.get("data_quality_checked"):
        missing_count = data.isna().sum()
        quality = pd.DataFrame(
            {
                "欄位": data.columns,
                "辨識型態": [
                    "數值" if pd.api.types.is_numeric_dtype(data[column]) else "類別／文字"
                    for column in data.columns
                ],
                "有效筆數": [int(data[column].notna().sum()) for column in data.columns],
                "缺失筆數": [int(missing_count[column]) for column in data.columns],
                "缺失比例 (%)": [
                    round(float(missing_count[column] / len(data) * 100), 2) if len(data) else 0
                    for column in data.columns
                ],
            }
        )
        st.dataframe(quality, hide_index=True, width="stretch")
    st.download_button("下載目前處理後資料（CSV）", csv_bytes, "cleaned_data.csv", "text/csv")
with tabs[1]:
    st.subheader("描述統計")
    render_descriptive(data)
with tabs[2]:
    st.subheader("假設檢定")
    st.markdown("##### 自動分析")
    render_auto_analysis(data)
    st.markdown("##### 手動檢定（可選）")
    test_tabs = st.tabs(["t 檢定", "ANOVA", "卡方檢定"])
    with test_tabs[0]:
        render_t_test(data)
    with test_tabs[1]:
        render_anova(data)
    with test_tabs[2]:
        render_chi_square(data)
with tabs[3]:
    st.subheader("相關分析")
    render_correlation(data)
with tabs[4]:
    st.subheader("Seaborn 圖表")
    st.markdown("先試用系統推薦圖表；如需客製，再展開手動設定。")
    render_chart_recommendation(data)
    with st.expander("手動調整圖表", expanded=False):
        render_plots(data)
with tabs[5]:
    st.subheader("交接報告輸出")
    st.markdown("預設選取全部章節，會將可用分析結果、圖表與判讀整理成完整報告。")
    render_report(data)

st.caption(
    "分析採用 SciPy／Statsmodels 標準程序。請確認資料型態、獨立性、分布及檢定假設；"
    "與其他軟體比較時，請統一缺失值政策、變異數假設、單／雙尾選項及連續性校正。"
)

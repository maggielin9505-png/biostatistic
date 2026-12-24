from __future__ import annotations

import base64
import io
import json
import math
import uuid
from datetime import datetime
from pathlib import Path

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import seaborn as sns
from flask import Flask, jsonify, render_template, request, send_file
from matplotlib import font_manager
from matplotlib.ticker import MultipleLocator
from scipy.stats import chi2_contingency
from docx import Document
from docx.shared import Inches, Pt
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.cidfonts import UnicodeCIDFont
from reportlab.platypus import Image as PDFImage
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from xml.sax.saxutils import escape

from statistics_utils import (
    ancova_test,
    anova_test,
    categorical_summary,
    correlation_tests,
    cramers_v,
    describe_numeric,
    friedman_test,
    independent_t_test,
    kruskal_wallis_test,
    mann_whitney_u_test,
    median_split_survival_analysis,
    paired_t_test,
    sign_test,
    single_sample_t_test,
    repeated_measures_anova_test,
    survival_analysis_test,
    two_way_anova_test,
    wilcoxon_signed_rank_test,
)

# Render 主機沒有中文字型，改用專案內附的字型
font_manager.fontManager.addfont(str(Path(__file__).resolve().parent / "fonts" / "NotoSansTC-Regular.otf"))


app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 200 * 1024 * 1024

DATASETS: dict[str, pd.DataFrame] = {}
MAX_DATASETS = 100
ALLOWED_EXTENSIONS = {".csv", ".xlsx", ".xls"}
MORANDI_COLORS = ["#B86689", "#D8B3C5", "#976B85", "#899AAF", "#D1D8DE", "#C58CA7"]
LOCAL_PATIENT_SAMPLE_FILES = {
    "original": Path(__file__).resolve().parent / "測試檔案" / "patient dirty (1).xls",
    "cleaned": Path(__file__).resolve().parent / "測試檔案" / "pancreatic_cancer_patient (3).xlsx",
}
app.config["ENABLE_LOCAL_PATIENT_SAMPLES"] = False


def json_safe(value):
    if isinstance(value, dict):
        return {str(key): json_safe(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [json_safe(item) for item in value]
    if isinstance(value, np.generic):
        value = value.item()
    if isinstance(value, float) and not math.isfinite(value):
        return None
    return value


def frame_records(frame: pd.DataFrame) -> list[dict]:
    return json.loads(frame.to_json(orient="records", date_format="iso"))


def get_dataset(session_id: str | None) -> pd.DataFrame:
    if not session_id or session_id not in DATASETS:
        raise ValueError("資料工作階段不存在，請重新上傳資料。")
    return DATASETS[session_id]


def uploaded_file_bytes():
    file = request.files.get("file")
    if file is None or not file.filename:
        raise ValueError("請先選擇資料檔案。")
    suffix = Path(file.filename).suffix.lower()
    if suffix not in ALLOWED_EXTENSIONS:
        raise ValueError("僅支援 CSV、XLSX 或 XLS 檔案。")
    return file, suffix, file.read()


def read_csv_bytes(content: bytes) -> pd.DataFrame:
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


def read_dataset(content: bytes, suffix: str, sheet_name: str | None = None) -> pd.DataFrame:
    if suffix == ".csv":
        data = read_csv_bytes(content)
    else:
        excel = pd.ExcelFile(io.BytesIO(content))
        selected_sheet = sheet_name or excel.sheet_names[0]
        if selected_sheet not in excel.sheet_names:
            raise ValueError("指定的工作表不存在。")
        data = pd.read_excel(
            excel,
            sheet_name=selected_sheet,
            keep_default_na=True,
            na_values=["", "NA", "N/A", "NULL", "null", "None"],
        )
    if data.empty or len(data.columns) == 0:
        raise ValueError("檔案沒有可分析的資料列或欄位。")
    return data


def dataset_info(data: pd.DataFrame, source: str) -> dict:
    missing = data.isna().sum()
    binary_categories = {}
    event_columns = []
    for column in data.columns:
        values = data[column].dropna().unique()
        labels = [str(value) for value in values]
        if len(values) == 2 and len(set(labels)) == 2:
            binary_categories[str(column)] = labels
        if pd.api.types.is_numeric_dtype(data[column]):
            numeric_values = set(pd.to_numeric(data[column].dropna(), errors="coerce").unique())
            if numeric_values == {0, 1}:
                event_columns.append(str(column))
    return {
        "source": source,
        "rows": len(data),
        "columns": len(data.columns),
        "column_names": [str(column) for column in data.columns],
        "numeric_columns": [str(column) for column in data.select_dtypes(include="number").columns],
        "categorical_columns": [str(column) for column in data.select_dtypes(exclude="number").columns],
        "binary_categories": binary_categories,
        "event_columns": event_columns,
        "missing": [
            {
                "column": str(column),
                "count": int(missing[column]),
                "percent": round(float(missing[column] / len(data) * 100), 2),
            }
            for column in data.columns
            if missing[column] > 0
        ],
        "preview": frame_records(data.head(100)),
    }


def required_column(data: pd.DataFrame, name: str, label: str | None = None) -> str:
    if not isinstance(name, str) or name not in data.columns:
        raise ValueError(f"{label or '欄位'}無效，請重新選擇。")
    return name


@app.get("/")
def home():
    return render_template(
        "index.html",
        local_patient_samples_enabled=app.config["ENABLE_LOCAL_PATIENT_SAMPLES"],
    )


@app.post("/api/workbook/sheets")
def workbook_sheets():
    try:
        _, suffix, content = uploaded_file_bytes()
        if suffix == ".csv":
            return jsonify({"sheets": []})
        workbook = pd.ExcelFile(io.BytesIO(content))
        return jsonify({"sheets": workbook.sheet_names})
    except (ValueError, OSError, ImportError, pd.errors.ParserError) as error:
        return jsonify({"error": str(error)}), 400


@app.post("/api/data")
def upload_data():
    try:
        file, suffix, content = uploaded_file_bytes()
        data = read_dataset(content, suffix, request.form.get("sheet"))
        session_id = request.form.get("session_id") or str(uuid.uuid4())
        if len(session_id) > 80:
            raise ValueError("無效的資料工作階段識別碼。")
        if session_id not in DATASETS and len(DATASETS) >= MAX_DATASETS:
            raise ValueError("目前工作階段數量已達上限，請稍後再試。")
        DATASETS[session_id] = data
        return jsonify({"session_id": session_id, **dataset_info(data, file.filename)})
    except (ValueError, OSError, ImportError, pd.errors.ParserError) as error:
        return jsonify({"error": str(error)}), 400


@app.post("/api/example")
def example_data():
    data = pd.DataFrame(
        {
            "組別": ["對照", "對照", "對照", "對照", "治療", "治療", "治療", "治療"],
            "治療前": [10.2, 9.8, 11.1, 10.5, 10.0, 9.4, 10.2, 10.8],
            "治療後": [10.5, 10.1, 11.0, 10.8, 12.1, 11.5, 12.6, 11.9],
            "年齡": [25, 30, 28, 34, 26, 31, 29, 33],
            "性別": ["女", "男", "女", "女", "男", "女", "男", "女"],
        }
    )
    session_id = request.json.get("session_id") if request.is_json else None
    session_id = session_id or str(uuid.uuid4())
    DATASETS[session_id] = data
    return jsonify({"session_id": session_id, **dataset_info(data, "範例資料")})


@app.post("/api/example/patient-data")
def local_patient_example_data():
    if not app.config["ENABLE_LOCAL_PATIENT_SAMPLES"]:
        return jsonify({"error": "本機病患範例僅能在本機 Flask 開發伺服器使用。"}), 404
    try:
        body = request.get_json(force=True)
        sample_name = body.get("sample")
        if not isinstance(sample_name, str) or sample_name not in LOCAL_PATIENT_SAMPLE_FILES:
            raise ValueError("指定的本機範例不存在。")
        path = LOCAL_PATIENT_SAMPLE_FILES[sample_name]
        if not path.is_file():
            return jsonify({"error": f"本機範例檔案不存在：{path.name}。"}), 404
        data = read_dataset(path.read_bytes(), path.suffix.lower())
        session_id = body.get("session_id") or str(uuid.uuid4())
        if not isinstance(session_id, str) or len(session_id) > 80:
            raise ValueError("無效的資料工作階段識別碼。")
        if session_id not in DATASETS and len(DATASETS) >= MAX_DATASETS:
            raise ValueError("目前工作階段數量已達上限，請稍後再試。")
        DATASETS[session_id] = data
        label = "本機範例：原始資料（含缺失值）" if sample_name == "original" else "本機範例：刪除 NA 後資料"
        return jsonify({"session_id": session_id, **dataset_info(data, label)})
    except (ValueError, OSError, ImportError, pd.errors.ParserError) as error:
        return jsonify({"error": str(error)}), 400


@app.post("/api/data/clean")
def clean_data():
    try:
        body = request.get_json(force=True)
        session_id = body.get("session_id")
        data = get_dataset(session_id).copy()
        method = body.get("method", "keep")
        columns = body.get("columns")
        if columns is None or columns == []:
            columns = list(data.columns)
        if not isinstance(columns, list):
            raise ValueError("請以欄位清單指定缺失值處理範圍。")
        for column in columns:
            required_column(data, column)
        if method == "keep":
            pass
        elif method == "drop_rows":
            data = data.dropna(subset=columns)
        elif method == "drop_columns":
            columns_to_drop = [column for column in columns if data[column].isna().any()]
            data = data.drop(columns=columns_to_drop)
        elif method in ("mean", "median"):
            for column in columns:
                if pd.api.types.is_numeric_dtype(data[column]):
                    value = data[column].mean() if method == "mean" else data[column].median()
                    data[column] = data[column].fillna(value)
        elif method == "mode":
            for column in columns:
                modes = data[column].mode(dropna=True)
                if not modes.empty:
                    data[column] = data[column].fillna(modes.iloc[0])
        elif method == "constant":
            value = body.get("value", "")
            for column in columns:
                fill_value = value
                if pd.api.types.is_numeric_dtype(data[column]):
                    try:
                        fill_value = float(value)
                    except (TypeError, ValueError) as error:
                        raise ValueError(f"數值欄位「{column}」的補值常數必須是數字。") from error
                data[column] = data[column].fillna(fill_value)
        else:
            raise ValueError("不支援的缺失值處理方式。")
        if data.empty or len(data.columns) == 0:
            raise ValueError("處理後沒有剩餘資料，原資料未變更；請改選欄位或處理方式。")
        DATASETS[session_id] = data
        return jsonify(dataset_info(data, "處理後資料"))
    except (ValueError, TypeError, KeyError) as error:
        return jsonify({"error": str(error)}), 400


@app.post("/api/data/encode-event")
def encode_event_status():
    try:
        body = request.get_json(force=True)
        session_id = body.get("session_id")
        data = get_dataset(session_id).copy()
        column = required_column(data, body.get("column"), "事件狀態欄位")
        values = data[column].dropna().unique()
        labels = [str(value) for value in values]
        if len(values) != 2 or len(set(labels)) != 2:
            raise ValueError("事件狀態欄位必須恰有兩種不同的非缺失類別。")
        event_value = body.get("event_value")
        censored_value = body.get("censored_value")
        if (
            not isinstance(event_value, str)
            or not isinstance(censored_value, str)
            or event_value == censored_value
            or {event_value, censored_value} != set(labels)
        ):
            raise ValueError("請將兩種不同類別分別指定為事件發生／死亡與設限。")
        mapped = data[column].astype("string").map({event_value: 1, censored_value: 0})
        data[column] = mapped.astype("Int64")
        DATASETS[session_id] = data
        return jsonify(dataset_info(data, "已編碼事件狀態"))
    except (ValueError, TypeError, KeyError) as error:
        return jsonify({"error": str(error)}), 400


@app.get("/api/data/<session_id>/download")
def download_data(session_id):
    try:
        data = get_dataset(session_id)
        content = data.to_csv(index=False).encode("utf-8-sig")
        return send_file(
            io.BytesIO(content),
            mimetype="text/csv",
            as_attachment=True,
            download_name="cleaned_data.csv",
        )
    except ValueError as error:
        return jsonify({"error": str(error)}), 404


@app.post("/api/analysis/automatic")
def automatic_analysis():
    try:
        body = request.get_json(force=True)
        data = get_dataset(body.get("session_id"))
        all_numeric_columns = list(data.select_dtypes(include="number").columns)
        all_categorical_columns = list(data.select_dtypes(exclude="number").columns)
        numeric_columns = all_numeric_columns[:20]
        categorical_columns = all_categorical_columns[:20]
        tests = []
        cautions = [
            "此為依欄位型態與可用樣本產生的探索性分析，無法辨識配對、重複測量或研究設計；請依研究問題確認檢定假設。",
            "各項檢定以該次分析的完整觀測值計算；多次比較的 p 值未校正，不應單獨作為結論。",
        ]
        group_test_count = 0
        chi_test_count = 0
        correlation_test_count = 0
        test_limit_reached = False

        def append_test(method, comparison, statistic, pvalue, sample_size, detail=""):
            tests.append(
                {
                    "分析方法": method,
                    "比較內容": comparison,
                    "統計量": statistic,
                    "p 值": pvalue,
                    "有效樣本數": sample_size,
                    "結果提示": detail,
                }
            )

        def result_hint(pvalue):
            if pvalue is None or pd.isna(pvalue):
                return "樣本不足或資料條件不符，無法計算。"
            if pvalue < 0.05:
                return "初步達統計顯著；請同時考量研究設計及多重比較。"
            return "未達 α = 0.05；不代表已證明沒有差異或關聯。"

        numeric_frame = data[numeric_columns]
        numeric_summary = (
            frame_records(describe_numeric(numeric_frame).reset_index(names="欄位"))
            if numeric_columns
            else []
        )
        categorical_summary = []
        for column in categorical_columns:
            counts = data[column].value_counts(dropna=True)
            categorical_summary.append(
                {
                    "欄位": str(column),
                    "類別數": int(data[column].nunique(dropna=True)),
                    "最常見類別": str(counts.index[0]) if not counts.empty else "—",
                    "次數": int(counts.iloc[0]) if not counts.empty else 0,
                }
            )

        for group_column in categorical_columns:
            if data[group_column].nunique(dropna=True) > 10:
                cautions.append(f"「{group_column}」類別超過 10 種，為避免將識別碼誤當分組，略過此欄位的自動組間檢定。")
                continue
            for value_column in numeric_columns:
                if group_test_count >= 40:
                    test_limit_reached = True
                    break
                usable = data[[group_column, value_column]].dropna()
                counts = usable[group_column].value_counts(sort=False)
                groups = counts.index.tolist()
                if len(groups) < 2 or any(count < 2 for count in counts):
                    continue
                try:
                    if len(groups) == 2:
                        result = independent_t_test(
                            data, group_column, value_column, groups, equal_var=False
                        )
                        method = "Welch t 檢定"
                        statistic = result["statistic"]
                        pvalue = result["pvalue"]
                        sample_size = result["n1"] + result["n2"]
                        comparison = (
                            f"{group_column}（{groups[0]}、{groups[1]}）× {value_column}"
                        )
                    else:
                        result = anova_test(data, group_column, value_column, equal_var=False)
                        method = "Welch 單因子 ANOVA"
                        statistic = result["statistic"]
                        pvalue = result["pvalue"]
                        sample_size = result["n"]
                        comparison = f"{group_column}（{len(groups)} 組）× {value_column}"
                except ValueError as error:
                    cautions.append(f"略過「{group_column} × {value_column}」：{error}")
                    continue
                append_test(
                    method,
                    comparison,
                    statistic,
                    pvalue,
                    sample_size,
                    result_hint(pvalue),
                )
                group_test_count += 1
            if test_limit_reached:
                break

        chi_columns = [
            column
            for column in categorical_columns
            if 2 <= data[column].nunique(dropna=True) <= 10
        ]
        for first_index, first in enumerate(chi_columns):
            if chi_test_count >= 20:
                test_limit_reached = True
                break
            for second in chi_columns[first_index + 1:]:
                if chi_test_count >= 20:
                    test_limit_reached = True
                    break
                table = pd.crosstab(data[first], data[second])
                if table.shape[0] < 2 or table.shape[1] < 2:
                    continue
                statistic, pvalue, degrees, expected = chi2_contingency(table)
                detail = result_hint(float(pvalue))
                if (expected < 5).any():
                    detail += " 部分預期次數小於 5，卡方近似需審慎解讀。"
                append_test(
                    "卡方獨立性檢定",
                    f"{first} × {second}",
                    float(statistic),
                    float(pvalue),
                    int(table.to_numpy().sum()),
                    detail,
                )
                chi_test_count += 1

        if len(numeric_columns) >= 2:
            correlation_results = correlation_tests(numeric_frame, method="pearson")
            for row in correlation_results.to_dict(orient="records"):
                if correlation_test_count >= 30:
                    test_limit_reached = True
                    break
                coefficient = row["相關係數"]
                pvalue = row["p 值"]
                if pd.isna(coefficient) or pd.isna(pvalue) or row["有效樣本數"] < 3:
                    continue
                append_test(
                    "Pearson 相關",
                    f"{row['變項一']} × {row['變項二']}",
                    float(coefficient),
                    float(pvalue),
                    int(row["有效樣本數"]),
                    result_hint(float(pvalue)),
                )
                correlation_test_count += 1

        if len(all_numeric_columns) > 20 or len(all_categorical_columns) > 20:
            cautions.append("欄位數較多，為保持分析速度，自動探索僅使用前 20 個數值及類別欄位。")
        if test_limit_reached:
            cautions.append("候選比較數量較多，已限制自動檢定數量；可至各功能區調整欄位進一步分析。")
        if not tests:
            cautions.append("目前資料沒有足夠的欄位組合與有效樣本可執行自動檢定；仍可查看描述摘要並手動調整圖表。")

        chart = None
        chart_group = None
        if numeric_columns:
            for column in categorical_columns:
                if not 2 <= data[column].nunique(dropna=True) <= 10:
                    continue
                counts = data[[column, numeric_columns[0]]].dropna()[column].value_counts(sort=False)
                if len(counts) >= 2 and all(count >= 2 for count in counts):
                    chart_group = column
                    break
        if chart_group:
            chart = {
                "chart_type": "box",
                "x": str(chart_group),
                "y": str(numeric_columns[0]),
                "title": f"{numeric_columns[0]}依{chart_group}分布",
                "x_label": str(chart_group),
                "y_label": str(numeric_columns[0]),
                "description": "以箱形圖比較各組數值分布。",
            }
        elif len(numeric_columns) >= 2:
            chart_columns = [str(column) for column in numeric_columns[:12]]
            chart = {
                "chart_type": "heatmap",
                "columns": chart_columns,
                "title": "數值變項相關熱圖",
                "x_label": "",
                "y_label": "",
                "description": "以熱圖快速查看數值欄位間的線性相關。",
            }
        elif numeric_columns:
            column = str(numeric_columns[0])
            chart = {
                "chart_type": "histogram",
                "x": column,
                "title": f"{column}分布",
                "x_label": column,
                "y_label": "次數",
                "description": "以直方圖查看數值分布。",
            }
        else:
            count_column = next(
                (
                    column
                    for column in categorical_columns
                    if 2 <= data[column].nunique(dropna=True) <= 12
                ),
                None,
            )
            if count_column:
                chart = {
                    "chart_type": "count",
                    "x": str(count_column),
                    "title": f"{count_column}類別次數",
                    "x_label": str(count_column),
                    "y_label": "次數",
                    "description": "以長條圖呈現各類別筆數。",
                }

        return jsonify(
            json_safe(
                {
                    "numeric_summary": numeric_summary,
                    "categorical_summary": categorical_summary,
                    "tests": tests,
                    "chart": chart,
                    "cautions": cautions,
                }
            )
        )
    except (ValueError, TypeError, KeyError) as error:
        return jsonify({"error": str(error)}), 400


@app.post("/api/analysis/<analysis>")
def run_analysis(analysis):
    try:
        body = request.get_json(force=True)
        data = get_dataset(body.get("session_id"))
        if analysis == "descriptive":
            numeric = data.select_dtypes(include="number")
            categorical = data.select_dtypes(exclude="number")
            numeric_summary = describe_numeric(numeric).reset_index(names="欄位") if not numeric.empty else pd.DataFrame()
            if not numeric_summary.empty:
                numeric_summary = numeric_summary[
                    ["欄位", *[column for column in numeric_summary.columns if column != "欄位"]]
                ]
            categorical_summary_data = [
                {"column": str(column), "summary": frame_records(categorical_summary(categorical[column]))}
                for column in categorical.columns
            ]
            return jsonify(
                {
                    "numeric": frame_records(numeric_summary),
                    "categorical": categorical_summary_data,
                }
            )

        if analysis == "one-sample-t":
            value_column = required_column(data, body.get("value"), "數值欄位")
            if not pd.api.types.is_numeric_dtype(data[value_column]):
                raise ValueError("單一樣本 t 檢定欄位必須是數值欄位。")
            try:
                population_mean = float(body.get("population_mean"))
            except (TypeError, ValueError) as error:
                raise ValueError("請輸入有效的檢定母體平均數。") from error
            alternative = body.get("alternative", "two-sided")
            if alternative not in {"two-sided", "greater", "less"}:
                raise ValueError("對立假設選項無效。")
            result = single_sample_t_test(
                data[value_column],
                population_mean,
                alternative=alternative,
            )
            return jsonify(json_safe(result))

        if analysis == "two-way-anova":
            factor_a = required_column(data, body.get("factor_a"), "第一個因子")
            factor_b = required_column(data, body.get("factor_b"), "第二個因子")
            value_column = required_column(data, body.get("value"), "數值結果欄位")
            result = two_way_anova_test(data, factor_a, factor_b, value_column)
            return jsonify(json_safe(result))

        if analysis == "ancova":
            group_column = required_column(data, body.get("group"), "分組欄位")
            value_column = required_column(data, body.get("value"), "數值結果欄位")
            covariates = body.get("covariates")
            if not isinstance(covariates, list):
                raise ValueError("請以欄位清單指定數值共變數。")
            for column in covariates:
                required_column(data, column, "共變數")
            result = ancova_test(data, group_column, value_column, covariates)
            return jsonify(json_safe(result))

        if analysis == "repeated-anova":
            value_columns = body.get("columns")
            if not isinstance(value_columns, list):
                raise ValueError("請以欄位清單指定重複測量欄位。")
            for column in value_columns:
                required_column(data, column, "重複測量欄位")
            result = repeated_measures_anova_test(data, value_columns)
            return jsonify(json_safe(result))

        if analysis == "mann-whitney":
            group_column = required_column(data, body.get("group"), "分組欄位")
            value_column = required_column(data, body.get("value"), "數值結果欄位")
            groups_by_label = {str(value): value for value in data[group_column].dropna().unique()}
            selected = body.get("groups", [])
            if len(selected) != 2 or any(str(value) not in groups_by_label for value in selected):
                raise ValueError("請選擇兩個有效的比較組別。")
            alternative = body.get("alternative", "two-sided")
            if alternative not in {"two-sided", "greater", "less"}:
                raise ValueError("對立假設選項無效。")
            result = mann_whitney_u_test(
                data,
                group_column,
                value_column,
                [groups_by_label[str(value)] for value in selected],
                alternative=alternative,
            )
            return jsonify(json_safe(result))

        if analysis in {"wilcoxon", "sign-test"}:
            first = required_column(data, body.get("first"), "第一個測量欄位")
            second = required_column(data, body.get("second"), "第二個測量欄位")
            if first == second:
                raise ValueError("請選擇兩個不同的測量欄位。")
            if not pd.api.types.is_numeric_dtype(data[first]) or not pd.api.types.is_numeric_dtype(data[second]):
                raise ValueError("配對檢定欄位必須是數值欄位。")
            alternative = body.get("alternative", "two-sided")
            if alternative not in {"two-sided", "greater", "less"}:
                raise ValueError("對立假設選項無效。")
            test = wilcoxon_signed_rank_test if analysis == "wilcoxon" else sign_test
            result = test(data[first], data[second], alternative=alternative)
            return jsonify(json_safe(result))

        if analysis == "kruskal-wallis":
            group_column = required_column(data, body.get("group"), "分組欄位")
            value_column = required_column(data, body.get("value"), "數值結果欄位")
            result = kruskal_wallis_test(data, group_column, value_column)
            result["group_summary"] = frame_records(result["group_summary"])
            return jsonify(json_safe(result))

        if analysis == "friedman":
            value_columns = body.get("columns")
            if not isinstance(value_columns, list):
                raise ValueError("請以欄位清單指定重複測量欄位。")
            for column in value_columns:
                required_column(data, column, "重複測量欄位")
            result = friedman_test(data, value_columns)
            return jsonify(json_safe(result))

        if analysis == "survival":
            time_column = required_column(data, body.get("time"), "生存時間欄位")
            event_column = required_column(data, body.get("event"), "事件狀態欄位")
            group_value = body.get("group")
            group_column = (
                required_column(data, group_value, "分組欄位")
                if group_value not in (None, "")
                else None
            )
            covariates = body.get("covariates", [])
            if not isinstance(covariates, list):
                raise ValueError("Cox 共變數必須以欄位清單指定。")
            for column in covariates:
                required_column(data, column, "Cox 共變數")
            result = survival_analysis_test(
                data,
                time_column,
                event_column,
                group_column,
                covariates,
            )
            result["plot"] = survival_plot_data_url(result["km_curves"], time_column)
            return jsonify(json_safe(result))

        if analysis == "survival-median-split":
            marker_column = required_column(data, body.get("marker"), "表現量欄位")
            time_column = required_column(data, body.get("time"), "生存時間欄位")
            event_column = required_column(data, body.get("event"), "事件狀態欄位")
            result = median_split_survival_analysis(
                data,
                marker_column,
                time_column,
                event_column,
            )
            result["plot"] = survival_plot_data_url(result["km_curves"], time_column)
            result["forest_plot"] = forest_plot_data_url(result["cox"]["coefficients"])
            return jsonify(json_safe(result))

        if analysis == "t-test":
            alternative = body.get("alternative", "two-sided")
            if alternative not in {"two-sided", "greater", "less"}:
                raise ValueError("對立假設選項無效。")
            if body.get("test_type", "independent") == "paired":
                first = required_column(data, body.get("first"), "第一個測量欄位")
                second = required_column(data, body.get("second"), "第二個測量欄位")
                if not pd.api.types.is_numeric_dtype(data[first]) or not pd.api.types.is_numeric_dtype(data[second]):
                    raise ValueError("成對 t 檢定欄位必須是數值欄位。")
                result = paired_t_test(data[first], data[second], alternative=alternative)
            else:
                group_column = required_column(data, body.get("group"), "分組欄位")
                value_column = required_column(data, body.get("value"), "數值欄位")
                if not pd.api.types.is_numeric_dtype(data[value_column]):
                    raise ValueError("t 檢定的結果欄位必須是數值欄位。")
                groups_by_label = {str(value): value for value in data[group_column].dropna().unique()}
                selected = body.get("groups", [])
                if len(selected) != 2 or any(str(value) not in groups_by_label for value in selected):
                    raise ValueError("請選擇兩個有效的分組。")
                result = independent_t_test(
                    data,
                    group_column,
                    value_column,
                    [groups_by_label[str(value)] for value in selected],
                    equal_var=bool(body.get("equal_var", False)),
                    alternative=alternative,
                )
            return jsonify(json_safe(result))

        if analysis == "anova":
            group_column = required_column(data, body.get("group"), "分組欄位")
            value_column = required_column(data, body.get("value"), "數值欄位")
            if not pd.api.types.is_numeric_dtype(data[value_column]):
                raise ValueError("ANOVA 的結果欄位必須是數值欄位。")
            result = anova_test(data, group_column, value_column, equal_var=bool(body.get("equal_var", True)))
            result["group_summary"] = frame_records(result["group_summary"])
            return jsonify(json_safe(result))

        if analysis == "chi-square":
            first = required_column(data, body.get("first"), "變項一")
            second = required_column(data, body.get("second"), "變項二")
            if first == second:
                raise ValueError("請選擇兩個不同欄位。")
            table = pd.crosstab(data[first], data[second])
            if table.shape[0] < 2 or table.shape[1] < 2:
                raise ValueError("兩個欄位都至少需要兩個有效類別。")
            statistic, pvalue, degrees, expected = chi2_contingency(
                table, correction=bool(body.get("correction", True))
            )
            return jsonify(
                json_safe(
                    {
                        "statistic": statistic,
                        "pvalue": pvalue,
                        "df": int(degrees),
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
                    }
                )
            )

        if analysis == "correlation":
            numeric = data.select_dtypes(include="number")
            columns = body.get("columns") or list(numeric.columns)
            for column in columns:
                required_column(numeric, column, "相關分析欄位")
            if len(columns) < 2:
                raise ValueError("相關分析至少需要兩個數值欄位。")
            method = body.get("method", "pearson")
            if method not in {"pearson", "spearman", "kendall"}:
                raise ValueError("不支援的相關方法。")
            result = correlation_tests(numeric[columns], method=method)
            matrix = numeric[columns].corr(method=method)
            return jsonify(
                {
                    "matrix": {
                        "columns": [str(column) for column in matrix.columns],
                        "index": [str(index) for index in matrix.index],
                        "data": json_safe(matrix.to_numpy().tolist()),
                    },
                    "tests": frame_records(result),
                }
            )

        return jsonify({"error": "不支援的分析項目。"}), 404
    except (ValueError, TypeError, KeyError) as error:
        return jsonify({"error": str(error)}), 400


def axis_setting(axis, set_limits, minimum, maximum, step, name):
    low = float(minimum) if minimum not in (None, "") else None
    high = float(maximum) if maximum not in (None, "") else None
    interval = float(step) if step not in (None, "") else None
    if low is not None and high is not None and low >= high:
        raise ValueError(f"{name}軸下限必須小於上限。")
    if interval is not None:
        if interval <= 0:
            raise ValueError(f"{name}軸刻度間距必須大於 0。")
        axis.set_major_locator(MultipleLocator(interval))
    if low is not None or high is not None:
        set_limits(bottom=low, top=high)


@app.post("/api/plot")
def create_plot():
    try:
        body = request.get_json(force=True)
        data = get_dataset(body.get("session_id"))
        chart_type = body.get("chart_type")
        numeric = list(data.select_dtypes(include="number").columns)
        columns = list(data.columns)
        heatmap_columns = numeric
        x = body.get("x")
        y = body.get("y")
        hue = body.get("hue") or None
        chart_types = {
            "strip", "swarm", "box", "violin", "boxen", "point", "bar", "count",
            "histogram", "scatter", "regression", "heatmap",
        }
        if chart_type not in chart_types:
            raise ValueError("不支援的圖表類型。")
        if chart_type == "heatmap":
            selected_columns = body.get("columns")
            if selected_columns:
                if not isinstance(selected_columns, list):
                    raise ValueError("熱圖欄位格式無效。")
                for column in selected_columns:
                    required_column(data, column, "熱圖欄位")
                    if column not in numeric:
                        raise ValueError("熱圖欄位必須是數值欄位。")
                heatmap_columns = selected_columns
            if len(numeric) < 2:
                raise ValueError("相關熱圖至少需要兩個數值欄位。")
            if len(heatmap_columns) < 2:
                raise ValueError("相關熱圖至少需要選擇兩個數值欄位。")
        else:
            required_column(data, x, "X 軸")
            if chart_type in {
                "scatter", "regression", "strip", "swarm", "box", "violin", "boxen", "point", "bar",
            }:
                required_column(data, y, "Y 軸")
                if not pd.api.types.is_numeric_dtype(data[y]):
                    raise ValueError("Y 軸欄位必須是數值欄位。")
            if chart_type in {"scatter", "regression", "histogram"} and not pd.api.types.is_numeric_dtype(data[x]):
                raise ValueError("此圖表的 X 軸欄位必須是數值欄位。")
            if hue:
                required_column(data, hue, "顏色分組")
                if chart_type == "regression":
                    raise ValueError("回歸散佈圖目前不支援顏色分組。")

        palette = body.get("palette", "deep")
        valid_palettes = {"deep", "muted", "pastel", "Set2", "Set3", "colorblind", "husl"}
        custom_colors = body.get("colors") or None
        if custom_colors and (
            not isinstance(custom_colors, list)
            or not custom_colors
            or len(custom_colors) > 12
            or any(not isinstance(color, str) or not color.startswith("#") or len(color) != 7 for color in custom_colors)
        ):
            raise ValueError("自訂色彩格式無效。")
        if not custom_colors and palette not in valid_palettes:
            raise ValueError("不支援的配色。")

        installed_fonts = {font.name for font in font_manager.fontManager.ttflist}
        font_family = body.get("font_family", "Microsoft JhengHei")
        if font_family not in installed_fonts and font_family not in {"sans-serif", "serif", "monospace"}:
            font_family = next(
                (font for font in ("Microsoft JhengHei", "Noto Sans TC", "DejaVu Sans") if font in installed_fonts),
                "sans-serif",
            )
        palette_value = custom_colors if custom_colors else palette
        figure_width = min(max(float(body.get("width", 8)), 4), 16)
        figure_height = min(max(float(body.get("height", 5)), 3), 12)
        with plt.rc_context({"font.family": [font_family, "Noto Sans TC"], "axes.unicode_minus": False, "font.size": min(max(int(body.get("font_size", 12)), 8), 28)}):
            fig, ax = plt.subplots(figsize=(figure_width, figure_height), layout="constrained")
            sns.set_style("whitegrid", {"grid.color": "#E5DED5"})
            if chart_type == "heatmap":
                sns.heatmap(data[heatmap_columns].corr(), annot=True, fmt=".2f", cmap="vlag", center=0, ax=ax)
            else:
                plot_style = {"ax": ax}
                if hue:
                    plot_style.update({"hue": hue, "palette": palette_value})
                else:
                    plot_style["color"] = custom_colors[0] if custom_colors else sns.color_palette(palette, n_colors=1)[0]
                if chart_type == "scatter":
                    sns.scatterplot(data=data, x=x, y=y, **plot_style)
                elif chart_type == "histogram":
                    bins = min(max(int(body.get("bins", 30)), 5), 100)
                    sns.histplot(data=data, x=x, bins=bins, kde=bool(body.get("kde", False)), **plot_style)
                elif chart_type == "box":
                    sns.boxplot(data=data, x=x, y=y, **plot_style)
                elif chart_type == "violin":
                    sns.violinplot(data=data, x=x, y=y, **plot_style)
                elif chart_type == "strip":
                    sns.stripplot(data=data, x=x, y=y, **plot_style)
                elif chart_type == "swarm":
                    sns.swarmplot(data=data, x=x, y=y, **plot_style)
                elif chart_type == "boxen":
                    sns.boxenplot(data=data, x=x, y=y, **plot_style)
                elif chart_type == "point":
                    sns.pointplot(data=data, x=x, y=y, errorbar=("ci", 95), **plot_style)
                elif chart_type == "bar":
                    sns.barplot(data=data, x=x, y=y, errorbar=("ci", 95), **plot_style)
                elif chart_type == "count":
                    sns.countplot(data=data, x=x, **plot_style)
                elif chart_type == "regression":
                    sns.regplot(data=data, x=x, y=y, color=plot_style["color"], ax=ax)
            ax.set_title(str(body.get("title", ""))[:200])
            ax.set_xlabel(str(body.get("x_label", x or ""))[:200])
            ax.set_ylabel(str(body.get("y_label", y or ""))[:200])
            ax.tick_params(axis="x", labelrotation=min(max(int(body.get("rotation", 0)), 0), 90))
            axis_setting(ax.xaxis, ax.set_xlim, body.get("x_min"), body.get("x_max"), body.get("x_step"), "X")
            axis_setting(ax.yaxis, ax.set_ylim, body.get("y_min"), body.get("y_max"), body.get("y_step"), "Y")
            output = io.BytesIO()
            image_format = body.get("format", "png").lower()
            if image_format not in {"png", "svg"}:
                raise ValueError("圖表格式僅支援 PNG 或 SVG。")
            fig.savefig(output, format=image_format, dpi=300, bbox_inches="tight")
            plt.close(fig)
        output.seek(0)
        mimetype = "image/png" if image_format == "png" else "image/svg+xml"
        return send_file(output, mimetype=mimetype, download_name=f"biostat_plot.{image_format}")
    except (ValueError, TypeError, KeyError) as error:
        plt.close("all")
        return jsonify({"error": str(error)}), 400


def survival_plot_data_url(curves, time_column):
    installed_fonts = {font.name for font in font_manager.fontManager.ttflist}
    font_family = next(
        (font for font in ("Microsoft JhengHei", "Noto Sans TC", "DejaVu Sans") if font in installed_fonts),
        "sans-serif",
    )
    with sns.axes_style("whitegrid"), plt.rc_context(
        {"font.family": font_family, "font.size": 10, "axes.unicode_minus": False}
    ):
        figure, axis = plt.subplots(figsize=(8, 5), layout="constrained")
        colors = sns.color_palette("deep", n_colors=len(curves))
        for curve, color in zip(curves, colors):
            points = curve["curve"]
            times = [point["時間"] for point in points]
            survival = [point["存活率"] for point in points]
            lower = [point["95% CI 下限"] for point in points]
            upper = [point["95% CI 上限"] for point in points]
            plot_times = [0.0, *times]
            axis.step(
                plot_times,
                [1.0, *survival],
                where="post",
                color=color,
                label=curve["group"],
            )
            axis.fill_between(
                plot_times,
                [1.0, *lower],
                [1.0, *upper],
                step="post",
                color=color,
                alpha=0.16,
            )
            if curve["censor_times"]:
                axis.scatter(
                    [item["時間"] for item in curve["censor_times"]],
                    [item["存活率"] for item in curve["censor_times"]],
                    marker="+",
                    color=color,
                    zorder=3,
                )
        axis.set_title("Kaplan–Meier 存活曲線")
        axis.set_xlabel(f"{time_column}（時間）")
        axis.set_ylabel("存活機率")
        axis.set_ylim(0, 1.05)
        if len(curves) > 1:
            axis.legend(title="組別")
        output = io.BytesIO()
        figure.savefig(output, format="png", dpi=220, bbox_inches="tight")
        plt.close(figure)
    return f"data:image/png;base64,{base64.b64encode(output.getvalue()).decode('ascii')}"


def forest_plot_data_url(coefficients):
    if not coefficients:
        raise ValueError("Forest plot 需要至少一個 Cox 迴歸係數。")
    installed_fonts = {font.name for font in font_manager.fontManager.ttflist}
    font_family = next(
        (font for font in ("Microsoft JhengHei", "Noto Sans TC", "DejaVu Sans") if font in installed_fonts),
        "sans-serif",
    )
    labels = [str(item["共變數"]) for item in coefficients]
    hazard_ratios = np.asarray([float(item["風險比 HR"]) for item in coefficients])
    lower = np.asarray([float(item["HR 95% CI 下限"]) for item in coefficients])
    upper = np.asarray([float(item["HR 95% CI 上限"]) for item in coefficients])
    if not (
        np.isfinite(hazard_ratios).all()
        and np.isfinite(lower).all()
        and np.isfinite(upper).all()
        and (hazard_ratios > 0).all()
        and (lower > 0).all()
        and (upper > 0).all()
    ):
        raise ValueError("Forest plot 的 HR 與信賴區間必須是有限正值。")

    with sns.axes_style("whitegrid"), plt.rc_context(
        {"font.family": font_family, "font.size": 10, "axes.unicode_minus": False}
    ):
        figure, axis = plt.subplots(figsize=(8, max(2.8, 1.15 * len(labels) + 1.5)), layout="constrained")
        positions = np.arange(len(labels))
        axis.errorbar(
            hazard_ratios,
            positions,
            xerr=np.vstack([hazard_ratios - lower, upper - hazard_ratios]),
            fmt="o",
            color="#586d80",
            ecolor="#91a2b1",
            capsize=4,
            markersize=6,
        )
        axis.axvline(1, color="#a45e53", linestyle="--", linewidth=1)
        axis.set_xscale("log")
        axis.set_yticks(positions, labels)
        axis.invert_yaxis()
        axis.set_xlabel("Hazard Ratio（對數刻度）")
        axis.set_title("Univariate Cox Regression Forest Plot")
        axis.grid(axis="x", which="both", alpha=0.25)
        output = io.BytesIO()
        figure.savefig(output, format="png", dpi=240, bbox_inches="tight")
        plt.close(figure)
    return f"data:image/png;base64,{base64.b64encode(output.getvalue()).decode('ascii')}"


REPORT_SECTIONS = {
    "overview",
    "missing",
    "descriptive",
    "automatic",
    "manual_tests",
    "survival",
    "correlation",
    "charts",
}


def report_value(value) -> str:
    if value is None:
        return "—"
    if isinstance(value, float):
        return f"{value:.5g}" if math.isfinite(value) else "—"
    if isinstance(value, (dict, list)):
        return json.dumps(value, ensure_ascii=False)
    return str(value)


def report_table(heading, records, empty_message="沒有可輸出的結果。"):
    if not isinstance(records, list) or not records:
        return [{"kind": "text", "heading": heading, "text": empty_message}]
    if not all(isinstance(record, dict) for record in records):
        raise ValueError(f"「{heading}」的表格資料格式無效。")
    columns = list(dict.fromkeys(key for record in records for key in record))
    return [
        {
            "kind": "table",
            "heading": heading,
            "columns": columns,
            "rows": [[report_value(record.get(column)) for column in columns] for record in records],
        }
    ]


def report_matrix(heading, matrix):
    if not isinstance(matrix, dict):
        return [{"kind": "text", "heading": heading, "text": "沒有可輸出的矩陣結果。"}]
    columns = matrix.get("columns")
    indexes = matrix.get("index")
    values = matrix.get("data")
    if not isinstance(columns, list) or not isinstance(indexes, list) or not isinstance(values, list):
        raise ValueError(f"「{heading}」的矩陣格式無效。")
    if len(indexes) != len(values) or any(not isinstance(row, list) or len(row) != len(columns) for row in values):
        raise ValueError(f"「{heading}」的矩陣資料不完整。")
    records = [
        {"變項": index, **dict(zip(columns, row))}
        for index, row in zip(indexes, values)
    ]
    return report_table(heading, records)


def report_text(heading, text):
    return {"kind": "text", "heading": heading, "text": text}


def report_png_block(heading, caption, data_url):
    prefix = "data:image/png;base64,"
    if not isinstance(data_url, str) or not data_url.startswith(prefix) or len(data_url) > 8_000_000:
        raise ValueError("報告圖表必須是 6 MB 以下的 PNG 圖片。")
    try:
        image_data = base64.b64decode(data_url[len(prefix):], validate=True)
    except ValueError as error:
        raise ValueError("報告圖表資料無效。") from error
    if not image_data or len(image_data) > 6 * 1024 * 1024 or not image_data.startswith(b"\x89PNG\r\n\x1a\n"):
        raise ValueError("報告圖表必須是有效且 6 MB 以下的 PNG 圖片。")
    return {
        "kind": "image",
        "heading": str(heading or "分析圖表")[:200],
        "caption": str(caption or ""),
        "image": image_data,
    }


def report_chart(data, chart_type, title, x=None, y=None, columns=None):
    installed_fonts = {font.name for font in font_manager.fontManager.ttflist}
    font_family = next(
        (font for font in ("Microsoft JhengHei", "Noto Sans TC", "DejaVu Sans") if font in installed_fonts),
        "sans-serif",
    )
    with sns.axes_style("whitegrid"), plt.rc_context({"font.family": font_family, "font.size": 9}):
        figure, axis = plt.subplots(figsize=(7.2, 4.2), layout="constrained")
        if chart_type == "box":
            sns.boxplot(data=data, x=x, y=y, color=MORANDI_COLORS[0], ax=axis)
            sns.stripplot(data=data, x=x, y=y, color="#39343A", alpha=0.65, size=3, ax=axis)
            axis.set_xlabel(str(x))
            axis.set_ylabel(str(y))
        elif chart_type == "histogram":
            sns.histplot(data=data, x=x, bins="auto", kde=data[x].dropna().nunique() > 2, color=MORANDI_COLORS[0], ax=axis)
            axis.set_xlabel(str(x))
            axis.set_ylabel("次數")
        elif chart_type == "count":
            sns.countplot(data=data, x=x, order=data[x].value_counts().index, color=MORANDI_COLORS[0], ax=axis)
            axis.set_xlabel(str(x))
            axis.set_ylabel("次數")
            axis.tick_params(axis="x", labelrotation=25)
        elif chart_type == "correlation":
            sns.heatmap(data[columns].corr(), annot=True, fmt=".2f", cmap="vlag", center=0, ax=axis)
        elif chart_type == "contingency":
            table = pd.crosstab(data[x], data[y])
            sns.heatmap(table, annot=True, fmt="g", cmap="vlag", ax=axis)
            axis.set_xlabel(str(y))
            axis.set_ylabel(str(x))
        elif chart_type == "scatter":
            sns.scatterplot(data=data, x=x, y=y, color=MORANDI_COLORS[0], ax=axis)
            axis.set_xlabel(str(x))
            axis.set_ylabel(str(y))
        elif chart_type == "missing":
            missing = data.isna().sum()
            missing = missing[missing > 0].sort_values()
            axis.barh(missing.index.astype(str), missing.values, color=MORANDI_COLORS[0])
            axis.set_xlabel("缺失筆數")
            axis.set_ylabel("欄位")
        elif chart_type == "paired":
            pairs = data[[x, y]].dropna()
            for first_value, second_value in pairs.itertuples(index=False, name=None):
                axis.plot([0, 1], [first_value, second_value], color=MORANDI_COLORS[0], alpha=0.55, marker="o")
            axis.set_xticks([0, 1], [str(x), str(y)])
            axis.set_ylabel("測量值")
        else:
            plt.close(figure)
            raise ValueError("不支援的報告圖表類型。")
        axis.set_title(str(title)[:200])
        output = io.BytesIO()
        figure.savefig(output, format="png", dpi=180, bbox_inches="tight")
        plt.close(figure)
    return output.getvalue()


def append_report_chart(blocks, data, chart_type, title, caption, x=None, y=None, columns=None):
    blocks.append(
        {
            "kind": "image",
            "heading": title,
            "caption": caption,
            "image": report_chart(data, chart_type, title, x=x, y=y, columns=columns),
        }
    )


def test_interpretation(method, pvalue, statistic=None):
    if pvalue is None:
        return "此項檢定未能計算 p 值，請檢查有效樣本數與資料條件。"
    try:
        pvalue = float(pvalue)
    except (TypeError, ValueError):
        return "此項檢定未提供有效 p 值，請檢查分析結果。"
    if not math.isfinite(pvalue):
        return "此項檢定未能計算有效 p 值，請檢查有效樣本數與資料條件。"
    if pvalue < 0.05:
        if "卡方" in method:
            return "在 α = 0.05 下，兩個類別變項呈現統計上的關聯證據；此結果不代表因果關係。"
        if "Log-Rank" in method:
            return "在 α = 0.05 下，不同組別的存活曲線有統計差異；仍須配合研究設計判讀。"
        if "相關" in method:
            direction = "正向" if isinstance(statistic, (int, float)) and statistic >= 0 else "負向"
            return f"在 α = 0.05 下，兩個數值變項的{direction}相關達統計顯著；相關不代表因果關係。"
        return "在 α = 0.05 下，組間差異達統計顯著；仍需配合效果量、研究設計與臨床意義判讀。"
    return "在 α = 0.05 下未達統計顯著；目前證據不足以確認差異或關聯，不代表已證明完全相同。"


def build_report_blocks(data, selections, results, source):
    blocks = []
    missing = data.isna().sum()
    missing_rows = [
        {
            "欄位": str(column),
            "缺失數": int(count),
            "缺失比例 (%)": round(float(count / len(data) * 100), 2),
        }
        for column, count in missing.items()
    ]
    numeric_columns = [str(column) for column in data.select_dtypes(include="number").columns]
    categorical_columns = [str(column) for column in data.select_dtypes(exclude="number").columns]

    if "overview" in selections:
        blocks.extend(
            report_table(
                "資料概覽",
                [
                    {"項目": "資料來源", "內容": source or "工作階段資料"},
                    {"項目": "資料列數", "內容": len(data)},
                    {"項目": "欄位數", "內容": len(data.columns)},
                    {"項目": "數值欄位", "內容": "、".join(numeric_columns) or "無"},
                    {"項目": "類別欄位", "內容": "、".join(categorical_columns) or "無"},
                    {"項目": "缺失儲存格", "內容": int(missing.sum())},
                ],
            )
        )

    if "missing" in selections:
        blocks.extend(
            report_table(
                "缺失值檢查",
                missing_rows,
                "目前資料沒有辨識到缺失值。",
            )
        )
        if missing.any():
            append_report_chart(
                blocks,
                data,
                "missing",
                "各欄位缺失值筆數",
                "圖：僅呈現有缺失值的欄位。",
            )
            blocks.append(report_text("判讀", f"資料共有 {int(missing.sum())} 個缺失儲存格；比例依各欄位有效資料列數計算。分析前請確認缺失機制並記錄採用的處理方式。"))
        else:
            blocks.append(report_text("判讀", "未偵測到缺失值，無需進行缺失值補值或刪除。"))

    if "descriptive" in selections:
        descriptive = results.get("descriptive") or {}
        blocks.extend(
            report_table(
                "數值欄位描述統計",
                descriptive.get("numeric", []),
                "尚未產生數值欄位摘要。",
            )
        )
        categorical = descriptive.get("categorical", [])
        if not isinstance(categorical, list):
            raise ValueError("類別描述統計資料格式無效。")
        for entry in categorical:
            if not isinstance(entry, dict):
                raise ValueError("類別描述統計資料格式無效。")
            blocks.extend(
                report_table(
                    f"類別欄位：{entry.get('column', '未命名')}",
                    entry.get("summary", []),
                )
            )
        descriptive_notes = []
        for column in numeric_columns:
            values = pd.to_numeric(data[column], errors="coerce").dropna()
            if values.empty:
                continue
            descriptive_notes.append(
                f"{column}：有效樣本數 {len(values)}，平均數 {values.mean():.4g}，"
                f"中位數 {values.median():.4g}，標準差 {values.std():.4g}，"
                f"範圍 {values.min():.4g}–{values.max():.4g}。"
            )
            append_report_chart(
                blocks,
                data,
                "histogram",
                f"{column}分布",
                "圖：直方圖呈現數值分布；請留意偏態與極端值。",
                x=column,
            )
        for column in categorical_columns:
            counts = data[column].value_counts(dropna=True)
            if not counts.empty and counts.size <= 30:
                descriptive_notes.append(
                    f"{column}：共 {counts.size} 個非缺失類別，最多的類別為「{counts.index[0]}」"
                    f"（{int(counts.iloc[0])} 筆）。"
                )
                append_report_chart(
                    blocks,
                    data,
                    "count",
                    f"{column}類別次數",
                    "圖：長條高度代表各類別筆數。",
                    x=column,
                )
        blocks.append(
            report_text(
                "描述統計判讀",
                "\n".join(descriptive_notes) if descriptive_notes else "沒有可用的非缺失值可供摘要。",
            )
        )
        if not numeric_columns and not categorical:
            blocks.extend([{"kind": "text", "heading": "描述統計", "text": "目前沒有可輸出的描述統計。"}])

    if "automatic" in selections:
        automatic = results.get("automatic") or {}
        blocks.extend(
            report_table(
                "自動分析：數值欄位摘要",
                automatic.get("numeric_summary", []),
                "尚未產生數值欄位摘要。",
            )
        )
        blocks.extend(
            report_table(
                "自動分析：類別欄位摘要",
                automatic.get("categorical_summary", []),
                "尚未產生類別欄位摘要。",
            )
        )
        automatic_tests = automatic.get("tests", [])
        blocks.extend(
            report_table(
                "自動選擇的檢定",
                automatic_tests,
                "目前資料沒有足夠樣本可執行自動檢定。",
            )
        )
        if not isinstance(automatic_tests, list):
            raise ValueError("自動檢定結果格式無效。")
        for test in automatic_tests:
            if not isinstance(test, dict):
                raise ValueError("自動檢定結果格式無效。")
            method = str(test.get("分析方法", "統計檢定"))
            comparison = str(test.get("比較內容", ""))
            pvalue = test.get("p 值")
            statistic = test.get("統計量")
            blocks.append(report_text(f"判讀：{comparison}", test_interpretation(method, pvalue, statistic)))
            chart_added = False
            for group_column in categorical_columns:
                for value_column in numeric_columns:
                    usable = data[[group_column, value_column]].dropna()
                    counts = usable[group_column].value_counts(sort=False)
                    expected = f"{group_column}（{'、'.join(map(str, counts.index))}）× {value_column}"
                    if comparison == expected and 2 <= len(counts) <= 10:
                        append_report_chart(
                            blocks,
                            usable,
                            "box",
                            f"{value_column}依{group_column}分布",
                            f"圖：箱形圖及個別觀測值；{method}，統計量 {report_value(statistic)}，p = {report_value(pvalue)}。",
                            x=group_column,
                            y=value_column,
                        )
                        chart_added = True
                        break
                if chart_added:
                    break
            if not chart_added:
                for first_index, first in enumerate(categorical_columns):
                    for second in categorical_columns[first_index + 1:]:
                        if comparison == f"{first} × {second}":
                            append_report_chart(
                                blocks,
                                data,
                                "contingency",
                                f"{first}與{second}交叉分布",
                                f"圖：交叉表觀察次數；{method}，統計量 {report_value(statistic)}，p = {report_value(pvalue)}。",
                                x=first,
                                y=second,
                            )
                            chart_added = True
                            break
                    if chart_added:
                        break
            if not chart_added and " × " in comparison and "相關" in method:
                first, second = comparison.split(" × ", 1)
                if first in data.columns and second in data.columns:
                    append_report_chart(
                        blocks,
                        data,
                        "scatter",
                        f"{first}與{second}散佈圖",
                        f"圖：每點代表一筆觀測值；{method}，係數 {report_value(statistic)}，p = {report_value(pvalue)}。",
                        x=first,
                        y=second,
                    )
        cautions = automatic.get("cautions", [])
        if cautions:
            if not isinstance(cautions, list):
                raise ValueError("自動分析提醒資料格式無效。")
            blocks.append(
                report_text("自動分析提醒", "\n".join(str(caution) for caution in cautions))
            )
        if len(automatic_tests) == 0:
            blocks.append(report_text("自動分析判讀", "沒有找到符合目前欄位型態與樣本數條件的檢定組合。"))

    if "manual_tests" in selections:
        manual_tests = results.get("manual_tests", [])
        if not isinstance(manual_tests, list):
            raise ValueError("手動檢定結果格式無效。")
        if not manual_tests:
            blocks.append(
                {
                    "kind": "text",
                    "heading": "手動執行的假設檢定",
                    "text": "目前工作階段尚未執行手動假設檢定。",
                }
            )
        for test in manual_tests:
            if not isinstance(test, dict) or not isinstance(test.get("result"), dict):
                raise ValueError("手動檢定結果格式無效。")
            result = test["result"]
            test_name = str(test.get("name", "假設檢定"))
            scalar_values = [
                {"指標": key, "結果": value}
                for key, value in result.items()
                if not isinstance(value, (dict, list))
            ]
            blocks.extend(report_table(test_name, scalar_values))
            if "observed" in result:
                blocks.extend(report_matrix(f"{test_name}：觀察次數", result["observed"]))
            if "expected" in result:
                blocks.extend(report_matrix(f"{test_name}：期望次數", result["expected"]))
            effects = result.get("effects")
            if effects:
                blocks.extend(report_table(f"{test_name}：各效應檢定", effects))
                for effect in effects:
                    blocks.append(
                        report_text(
                            f"判讀：{test_name}・{effect.get('效應', '效應')}",
                            test_interpretation(
                                test_name,
                                effect.get("p 值"),
                                effect.get("F 統計量"),
                            ),
                        )
                    )
            else:
                blocks.append(
                    report_text(
                        f"判讀：{test_name}",
                        test_interpretation(test_name, result.get("pvalue"), result.get("statistic")),
                    )
                )
            if "group_summary" in result:
                blocks.extend(report_table(f"{test_name}：各組摘要", result["group_summary"]))
            comparison = test_name.split("：", 1)[-1]
            parts = comparison.split(" × ", 1)
            if len(parts) == 2 and parts[0] in data.columns and parts[1] in data.columns:
                first, second = parts
                if first in categorical_columns and second in numeric_columns:
                    append_report_chart(
                        blocks,
                        data,
                        "box",
                        f"{second}依{first}分布",
                        f"圖：各組箱形圖及個別觀測值；{test_name}。",
                        x=first,
                        y=second,
                    )
                elif first in numeric_columns and second in numeric_columns:
                    chart_type = "paired" if "n" in result and "n1" not in result else "scatter"
                    append_report_chart(
                        blocks,
                        data,
                        chart_type,
                        f"{first}與{second}測量圖",
                        f"圖：依{test_name}呈現兩個數值欄位。",
                        x=first,
                        y=second,
                    )
                elif first in categorical_columns and second in categorical_columns:
                    append_report_chart(
                        blocks,
                        data,
                        "contingency",
                        f"{first}與{second}交叉分布",
                        f"圖：交叉表觀察次數；{test_name}。",
                        x=first,
                        y=second,
                    )
    if "survival" in selections:
        survival_results = results.get("survival", [])
        if not isinstance(survival_results, list):
            raise ValueError("存活分析結果格式無效。")
        if not survival_results:
            blocks.append(report_text("存活分析", "目前尚未執行存活分析。"))
        for analysis in survival_results:
            if not isinstance(analysis, dict) or not isinstance(analysis.get("result"), dict):
                raise ValueError("存活分析結果格式無效。")
            result = analysis["result"]
            name = str(analysis.get("name") or "存活分析")
            survival_summary = [
                {"指標": "生存時間欄位", "結果": result.get("time_column")},
                {"指標": "事件狀態欄位", "結果": result.get("event_column")},
                {"指標": "分組欄位", "結果": result.get("group_column") or "未分組"},
                {"指標": "完整樣本數", "結果": result.get("n")},
                {"指標": "事件數", "結果": result.get("events")},
                {"指標": "設限數", "結果": result.get("censored")},
            ]
            median_split = result.get("median_split")
            if median_split:
                survival_summary.extend(
                    [
                        *([{"指標": "資料來源", "結果": source}] if source else []),
                        {"指標": "表現量欄位", "結果": median_split.get("marker_column")},
                        {"指標": "中位數切點", "結果": median_split.get("median")},
                        {"指標": "分群規則", "結果": median_split.get("tie_rule")},
                        {"指標": "低表現組樣本數", "結果": median_split.get("low_n")},
                        {"指標": "高表現組樣本數", "結果": median_split.get("high_n")},
                        {"指標": "切點同值數", "結果": median_split.get("ties_at_median")},
                        {"指標": "排除樣本數", "結果": median_split.get("n_excluded")},
                    ]
                )
            blocks.extend(
                report_table(
                    f"{name}：資料摘要",
                    survival_summary,
                )
            )
            if median_split:
                blocks.append(
                    report_text(
                        f"{name}：分析方法",
                        f"以 {median_split.get('marker_column')} 的全部非缺失數值計算中位數 "
                        f"{report_value(median_split.get('median'))}；低表現定義為 ≤ 中位數，"
                        "高表現定義為 > 中位數。Overall Survival 時間依原始欄位記錄，"
                        "事件編碼為 1＝死亡、0＝設限。分析採表現量、存活時間及事件狀態完整個案；"
                        "Log-Rank 比較兩組 Kaplan–Meier 曲線；單變項 Cox 僅納入表現量分組，"
                        "低表現組為參考組，使用 Efron 方法處理 ties。",
                    )
                )
            curves = result.get("km_curves", [])
            if not isinstance(curves, list):
                raise ValueError("Kaplan–Meier 曲線資料格式無效。")
            for curve in curves:
                if not isinstance(curve, dict) or not isinstance(curve.get("curve"), list):
                    raise ValueError("Kaplan–Meier 曲線資料格式無效。")
                blocks.extend(
                    report_table(
                        f"{name}：Kaplan–Meier 曲線（{curve.get('group', '全部')}）",
                        curve["curve"],
                    )
                )
            if median_split:
                blocks.extend(
                    report_table(
                        f"{name}：各表現量組別摘要",
                        median_split.get("group_summary", []),
                    )
                )
            logrank = result.get("logrank")
            if logrank:
                blocks.extend(report_table(f"{name}：Log-Rank 檢定", [logrank]))
                blocks.append(
                    report_text(
                        f"判讀：{name}・Log-Rank",
                        test_interpretation("Log-Rank", logrank.get("pvalue"), logrank.get("statistic")),
                    )
                )
            cox = result.get("cox")
            if cox:
                blocks.extend(
                    report_table(
                        f"{name}：Cox 比例風險回歸",
                        [
                            {"項目": "模型樣本數", "結果": cox.get("n")},
                            {"項目": "事件數", "結果": cox.get("events")},
                            {"項目": "ties 處理", "結果": cox.get("ties")},
                            {"項目": "類別參照組", "結果": cox.get("reference_categories", {})},
                        ],
                    )
                )
                coefficients = cox.get("coefficients", [])
                blocks.extend(report_table(f"{name}：Cox 係數與風險比", coefficients))
                blocks.append(
                    report_text(
                        f"{name}：風險比判讀",
                        "風險比 HR 大於 1 表示較高的瞬時事件風險；小於 1 表示較低風險。"
                        "請同時檢視 95% 信賴區間與 p 值，並另行檢查比例風險假設。",
                    )
                )
                if median_split and coefficients:
                    coefficient = coefficients[0]
                    hr = coefficient.get("風險比 HR")
                    pvalue = coefficient.get("p 值")
                    blocks.append(
                        report_text(
                            f"{name}：高表現組相對低表現組",
                            f"低表現組為參考組。高表現組 HR={report_value(hr)}，"
                            f"95% CI {report_value(coefficient.get('HR 95% CI 下限'))}–"
                            f"{report_value(coefficient.get('HR 95% CI 上限'))}，"
                            f"p={report_value(pvalue)}。HR 大於 1 代表高表現組瞬時死亡風險較高；"
                            "信賴區間包含 1 時，不支持兩組風險有明確差異。",
                        )
                    )
                if result.get("forest_plot"):
                    blocks.append(
                        report_png_block(
                            f"{name}：Cox Forest Plot",
                            "點為 HR、橫線為 95% 信賴區間；虛線 HR=1 為無差異參考線。",
                            result["forest_plot"],
                        )
                    )
            if result.get("note"):
                blocks.append(report_text(f"{name}：注意事項", str(result["note"])))
            blocks.append(
                report_png_block(
                    f"{name}：Kaplan–Meier 存活曲線",
                    "曲線以階梯線呈現存活率，陰影為 95% 信賴區間，十字標記為設限觀測。",
                    result.get("plot"),
                )
            )

    if "correlation" in selections:
        correlation = results.get("correlation") or {}
        if correlation.get("note"):
            blocks.append(report_text("相關分析", str(correlation["note"])))
        else:
            blocks.extend(report_matrix("相關係數矩陣", correlation.get("matrix")))
            correlation_matrix = correlation.get("matrix")
            correlation_columns = (
                correlation_matrix.get("columns", [])
                if isinstance(correlation_matrix, dict)
                else []
            )
            correlation_columns = [
                column for column in correlation_columns
                if column in data.columns and column in numeric_columns
            ]
            if len(correlation_columns) >= 2:
                append_report_chart(
                    blocks,
                    data,
                    "correlation",
                    "數值變項相關係數熱圖",
                    "圖：相關係數範圍為 -1 至 1；顏色與數值呈現相關方向及強弱，不表示因果。",
                    columns=correlation_columns[:20],
                )
        correlation_tests_result = correlation.get("tests", [])
        for test in correlation_tests_result:
            if not isinstance(test, dict):
                continue
            blocks.append(
                report_text(
                    f"判讀：{test.get('變項一', '')} × {test.get('變項二', '')}",
                    test_interpretation(
                        "相關分析",
                        test.get("p 值"),
                        test.get("相關係數"),
                    ),
                )
            )
        blocks.extend(
            report_table(
                "相關分析成對檢定",
                correlation_tests_result,
                "尚未產生相關分析結果。",
            )
        )

    if "charts" in selections:
        charts = results.get("charts", [])
        if not isinstance(charts, list):
            raise ValueError("圖表資料格式無效。")
        if not charts:
            blocks.append({"kind": "text", "heading": "圖表", "text": "目前工作階段尚未產生可交接的圖表。"})
        for chart in charts:
            if not isinstance(chart, dict):
                raise ValueError("圖表資料格式無效。")
            blocks.append(
                report_png_block(
                    chart.get("title"),
                    chart.get("caption"),
                    chart.get("image"),
                )
            )

    blocks.append(
        {
            "kind": "text",
            "heading": "交接提醒",
            "text": (
                "本報告為統計分析輔助資料，結果須配合研究問題、抽樣方式、研究設計及檢定假設判讀。"
                "自動分析不會辨識配對或重複測量設計；自動探索的多重比較 p 值未校正。"
                "匯出內容不包含原始逐筆資料。"
            ),
        }
    )
    return blocks


def create_docx_report(title, generated_at, blocks):
    document = Document()
    document.styles["Normal"].font.name = "Microsoft JhengHei"
    document.styles["Normal"].font.size = Pt(9)
    document.add_heading(title, 0)
    document.add_paragraph(f"產生時間：{generated_at}")

    for block in blocks:
        document.add_heading(block["heading"], level=2)
        if block["kind"] == "text":
            document.add_paragraph(block["text"])
        elif block["kind"] == "table":
            table = document.add_table(rows=1, cols=len(block["columns"]))
            table.style = "Table Grid"
            for cell, heading in zip(table.rows[0].cells, block["columns"]):
                cell.text = str(heading)
            for row in block["rows"]:
                cells = table.add_row().cells
                for cell, value in zip(cells, row):
                    cell.text = value
        elif block["kind"] == "image":
            document.add_picture(io.BytesIO(block["image"]), width=Inches(6.1))
            if block["caption"]:
                document.add_paragraph(block["caption"])

    output = io.BytesIO()
    document.save(output)
    output.seek(0)
    return output


def create_pdf_report(title, generated_at, blocks):
    if "MSung-Light" not in pdfmetrics.getRegisteredFontNames():
        pdfmetrics.registerFont(UnicodeCIDFont("MSung-Light"))
    styles = getSampleStyleSheet()
    styles.add(ParagraphStyle(name="ReportTitleCJK", parent=styles["Title"], fontName="MSung-Light", fontSize=20, leading=27, alignment=TA_CENTER, textColor=colors.HexColor("#34404b"), spaceAfter=12))
    styles.add(ParagraphStyle(name="ReportHeadingCJK", parent=styles["Heading2"], fontName="MSung-Light", fontSize=13, leading=19, textColor=colors.HexColor("#74455d"), spaceBefore=13, spaceAfter=7))
    styles.add(ParagraphStyle(name="ReportBodyCJK", parent=styles["BodyText"], fontName="MSung-Light", fontSize=9, leading=15, wordWrap="CJK"))
    styles.add(ParagraphStyle(name="ReportCellCJK", parent=styles["BodyText"], fontName="MSung-Light", fontSize=7.5, leading=11, wordWrap="CJK"))
    story = [
        Paragraph(escape(title), styles["ReportTitleCJK"]),
        Paragraph(escape(f"產生時間：{generated_at}"), styles["ReportBodyCJK"]),
        Spacer(1, 5 * mm),
    ]
    page_width = A4[0] - 34 * mm
    for block in blocks:
        story.append(Paragraph(escape(block["heading"]), styles["ReportHeadingCJK"]))
        if block["kind"] == "text":
            story.append(Paragraph(escape(block["text"]).replace("\n", "<br/>"), styles["ReportBodyCJK"]))
        elif block["kind"] == "table":
            cells = [[Paragraph(escape(str(value)), styles["ReportCellCJK"]) for value in block["columns"]]]
            cells.extend(
                [Paragraph(escape(str(value)), styles["ReportCellCJK"]) for value in row]
                for row in block["rows"]
            )
            table = Table(cells, colWidths=[page_width / len(block["columns"])] * len(block["columns"]), repeatRows=1, hAlign="LEFT")
            table.setStyle(
                TableStyle(
                    [
                        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#eadde4")),
                        ("TEXTCOLOR", (0, 0), (-1, 0), colors.HexColor("#34404b")),
                        ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#d3dbe2")),
                        ("VALIGN", (0, 0), (-1, -1), "TOP"),
                        ("LEFTPADDING", (0, 0), (-1, -1), 5),
                        ("RIGHTPADDING", (0, 0), (-1, -1), 5),
                        ("TOPPADDING", (0, 0), (-1, -1), 5),
                        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
                    ]
                )
            )
            story.append(table)
        elif block["kind"] == "image":
            image = PDFImage(io.BytesIO(block["image"]), width=page_width, height=page_width * 0.62, kind="proportional")
            story.append(image)
            if block["caption"]:
                story.append(Paragraph(escape(block["caption"]), styles["ReportBodyCJK"]))

    output = io.BytesIO()
    SimpleDocTemplate(
        output,
        pagesize=A4,
        rightMargin=17 * mm,
        leftMargin=17 * mm,
        topMargin=17 * mm,
        bottomMargin=17 * mm,
        title=title,
        author="DoReMiSo",
    ).build(story)
    output.seek(0)
    return output


@app.post("/api/report/export")
def export_report():
    try:
        body = request.get_json(force=True)
        data = get_dataset(body.get("session_id"))
        sections = body.get("sections")
        if not isinstance(sections, list) or not sections or any(section not in REPORT_SECTIONS for section in sections):
            raise ValueError("請選擇至少一項有效的報告內容。")
        results = body.get("results") or {}
        if not isinstance(results, dict):
            raise ValueError("報告分析結果格式無效。")
        file_format = body.get("format")
        if file_format not in {"docx", "pdf"}:
            raise ValueError("報告格式僅支援 Word（DOCX）或 PDF。")
        title = str(body.get("title") or "生物統計分析交接報告").strip()[:100]
        if not title:
            raise ValueError("請輸入報告名稱。")
        generated_at = datetime.now().astimezone().strftime("%Y-%m-%d %H:%M")
        blocks = build_report_blocks(data, sections, results, body.get("source"))
        if file_format == "docx":
            output = create_docx_report(title, generated_at, blocks)
            mimetype = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
        else:
            output = create_pdf_report(title, generated_at, blocks)
            mimetype = "application/pdf"
        return send_file(
            output,
            mimetype=mimetype,
            as_attachment=True,
            download_name=f"DoReMiSo_handoff_report_{datetime.now().strftime('%Y%m%d')}.{file_format}",
        )
    except (ValueError, TypeError, KeyError) as error:
        return jsonify({"error": str(error)}), 400


@app.errorhandler(413)
def request_too_large(_error):
    return jsonify({"error": "上傳資料或報告超過 200 MB 上限。"}), 413


if __name__ == "__main__":
    app.config["ENABLE_LOCAL_PATIENT_SAMPLES"] = all(
        path.is_file() for path in LOCAL_PATIENT_SAMPLE_FILES.values()
    )
    app.run(host="127.0.0.1", port=8000, debug=False)

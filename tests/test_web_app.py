import base64
import io

import numpy as np
import pandas as pd
import pytest
from docx import Document

import web_app
from web_app import DATASETS, app


@pytest.fixture()
def client():
    app.config.update(TESTING=True)
    DATASETS.clear()
    with app.test_client() as test_client:
        yield test_client
    DATASETS.clear()


def load_example(client):
    response = client.post("/api/example", json={"session_id": "test-session"})
    assert response.status_code == 200
    return response.get_json()


def test_html_homepage_serves_the_site(client):
    response = client.get("/")
    html = response.get_data(as_text=True)
    assert response.status_code == 200
    assert "DoReMiSo" in html
    assert b"DoReiMiSo" not in response.data
    assert b"Seaborn" in response.data
    assert b'id="landing"' in response.data
    assert b'class="landing-stars"' in response.data
    assert b'class="holiday-snowflake snowflake-one"' in response.data
    assert b'class="holiday-greeting"' in response.data
    assert b'id="patient-original-example-button"' not in response.data
    assert response.data.count(b'class="outline-butterfly"') == 8
    assert response.data.count(b'class="heading-butterfly"') == 6
    assert b'data-panel="report-panel"' in response.data
    assert b'id="tests-auto-button"' in response.data
    assert b'id="correlation-auto-button"' in response.data
    assert b'data-panel="survival-panel"' in response.data
    assert b'id="run-median-survival"' in response.data
    assert b'id="export-median-survival-report"' in response.data
    assert b'id="one-sample-values" multiple' in response.data
    assert b'id="paired-t-columns" multiple' in response.data
    assert b'id="two-way-values" multiple' in response.data
    assert b'id="sign-test-columns" multiple' in response.data
    assert b'id="chi-square-columns" multiple' in response.data
    assert b'data-test="categorical-form"' in response.data
    assert b'value="morandi"' not in response.data
    for chart_type in (b'value="strip"', b'value="swarm"', b'value="boxen"', b'value="point"', b'value="regression"'):
        assert chart_type in response.data
    assert b'id="correlation-columns" multiple' in response.data
    assert b'id="binary-source-column"' in response.data
    assert b'id="survival-event"' in response.data
    assert "事件狀態選單只會列出已編碼為 0／1".encode() in response.data
    assert "按住 Ctrl".encode() not in response.data
    assert b'id="chart-auto-button"' in response.data
    assert b'value="manual_tests"' in response.data
    assert '<div class="page-heading"><div><span class="eyebrow">' not in html
    assert response.data.count(b'class="dot-art dot-star') == 2
    assert response.data.count(b'class="dot-art dot-note') == 2
    assert b'class="dot-note-piece dot-note-stem"' in response.data
    assert "🦋".encode() not in response.data
    assert b'class="workspace-decor"' in response.data
    assert b'id="magic-effects"' in response.data
    assert b'id="app-shell" class="app-shell" hidden' in response.data
    assert "資料整理 <span class=\"heading-english\">Data Preparation</span>" in html
    assert "描述統計 <span class=\"heading-english\">Descriptive Statistics</span>" in html
    assert "假設檢定 <span class=\"heading-english\">Hypothesis Testing</span>" in html
    assert "相關分析 <span class=\"heading-english\">Correlation Analysis</span>" in html
    assert "圖表繪製 <span class=\"heading-english\">Seaborn Charts</span>" in html
    assert b"Make Data" in response.data
    assert b"Sense" in response.data
    assert b">Start</span>" in response.data
    assert 'class="cta-arrow">✦'.encode() in response.data


def test_local_patient_examples_are_disabled_by_default(client):
    response = client.post(
        "/api/example/patient-data",
        json={"session_id": "test-session", "sample": "original"},
    )
    assert response.status_code == 404
    assert "本機病患範例" in response.get_json()["error"]


def test_local_patient_examples_load_only_when_enabled(client, monkeypatch, tmp_path):
    original_path = tmp_path / "patient dirty (1).xls"
    cleaned_path = tmp_path / "pancreatic_cancer_patient (3).xlsx"
    original_path.touch()
    cleaned_path.touch()
    monkeypatch.setitem(app.config, "ENABLE_LOCAL_PATIENT_SAMPLES", True)
    monkeypatch.setattr(
        web_app,
        "LOCAL_PATIENT_SAMPLE_FILES",
        {"original": original_path, "cleaned": cleaned_path},
    )
    monkeypatch.setattr(
        web_app,
        "read_dataset",
        lambda content, suffix: pd.DataFrame(
            {"time": [1, 2], "event": [1, None if suffix == ".xls" else 0]}
        ),
    )

    homepage = client.get("/")
    assert b'id="patient-original-example-button"' in homepage.data
    assert b'id="patient-cleaned-example-button"' in homepage.data

    invalid_sample = client.post(
        "/api/example/patient-data",
        json={"session_id": "local-patient-example", "sample": []},
    )
    assert invalid_sample.status_code == 400

    original = client.post(
        "/api/example/patient-data",
        json={"session_id": "local-patient-example", "sample": "original"},
    )
    cleaned = client.post(
        "/api/example/patient-data",
        json={"session_id": "local-patient-example", "sample": "cleaned"},
    )

    assert original.status_code == 200
    assert original.get_json()["source"] == "本機範例：原始資料（含缺失值）"
    assert cleaned.status_code == 200
    assert cleaned.get_json()["source"] == "本機範例：刪除 NA 後資料"
    assert not DATASETS["local-patient-example"]["event"].isna().any()


def test_upload_missing_value_handling_and_csv_download(client):
    response = client.post(
        "/api/data",
        data={
            "session_id": "upload-session",
            "file": (io.BytesIO(b"group,value\nA,1\nA,\nB,4\nB,6\n"), "study.csv"),
        },
        content_type="multipart/form-data",
    )
    assert response.status_code == 200
    assert response.get_json()["missing"] == [{"column": "value", "count": 1, "percent": 25.0}]

    cleaned = client.post(
        "/api/data/clean",
        json={"session_id": "upload-session", "method": "mean", "columns": ["value"]},
    )
    assert cleaned.status_code == 200
    assert cleaned.get_json()["missing"] == []

    download = client.get("/api/data/upload-session/download")
    assert download.status_code == 200
    assert b"value" in download.data


def test_binary_event_encoding_maps_categories_and_preserves_missing_values(client):
    uploaded = client.post(
        "/api/data",
        data={
            "session_id": "event-encoding-session",
            "file": (
                io.BytesIO(b"status,time\nDied,5\nCensored,8\nDied,10\n,12\n"),
                "study.csv",
            ),
        },
        content_type="multipart/form-data",
    )
    assert uploaded.status_code == 200
    info = uploaded.get_json()
    assert info["binary_categories"]["status"] == ["Died", "Censored"]
    assert "status" not in info["event_columns"]

    encoded = client.post(
        "/api/data/encode-event",
        json={
            "session_id": "event-encoding-session",
            "column": "status",
            "event_value": "Died",
            "censored_value": "Censored",
        },
    )
    assert encoded.status_code == 200
    result = encoded.get_json()
    assert "status" in result["event_columns"]
    assert [row["status"] for row in result["preview"]] == [1, 0, 1, None]
    assert DATASETS["event-encoding-session"]["status"].tolist()[:3] == [1, 0, 1]
    assert pd.isna(DATASETS["event-encoding-session"]["status"].iloc[3])
    analysis = client.post(
        "/api/analysis/survival",
        json={
            "session_id": "event-encoding-session",
            "time": "time",
            "event": "status",
        },
    )
    assert analysis.status_code == 200
    assert analysis.get_json()["events"] == 2


def test_binary_event_encoding_requires_two_distinct_levels_and_complete_mapping(client):
    load_example(client)
    invalid_levels = client.post(
        "/api/data/encode-event",
        json={
            "session_id": "test-session",
            "column": "治療前",
            "event_value": "10.2",
            "censored_value": "9.8",
        },
    )
    assert invalid_levels.status_code == 400
    assert "恰有兩種" in invalid_levels.get_json()["error"]

    invalid_mapping = client.post(
        "/api/data/encode-event",
        json={
            "session_id": "test-session",
            "column": "性別",
            "event_value": "女",
            "censored_value": "女",
        },
    )
    assert invalid_mapping.status_code == 400
    assert "分別指定" in invalid_mapping.get_json()["error"]


def test_drop_rows_only_uses_selected_columns_and_preserves_unrelated_missing_values(client):
    uploaded = client.post(
        "/api/data",
        data={
            "session_id": "selected-cleaning-session",
            "file": (
                io.BytesIO(
                    b"group,outcome,unrelated\n"
                    b"A,1,\n"
                    b"A,,x\n"
                    b"B,4,\n"
                    b"B,6,y\n"
                ),
                "study.csv",
            ),
        },
        content_type="multipart/form-data",
    )
    assert uploaded.status_code == 200

    cleaned = client.post(
        "/api/data/clean",
        json={
            "session_id": "selected-cleaning-session",
            "method": "drop_rows",
            "columns": ["outcome"],
        },
    )

    assert cleaned.status_code == 200
    assert cleaned.get_json()["rows"] == 3
    assert [row["group"] for row in cleaned.get_json()["preview"]] == ["A", "B", "B"]
    assert [row["unrelated"] for row in cleaned.get_json()["preview"]][:2] == [None, None]


def test_drop_columns_only_drops_selected_missing_columns(client):
    uploaded = client.post(
        "/api/data",
        data={
            "session_id": "selected-column-cleaning-session",
            "file": (
                io.BytesIO(b"complete,selected,unselected\n1,x,\n2,,y\n3,z,z\n"),
                "study.csv",
            ),
        },
        content_type="multipart/form-data",
    )
    assert uploaded.status_code == 200

    cleaned = client.post(
        "/api/data/clean",
        json={
            "session_id": "selected-column-cleaning-session",
            "method": "drop_columns",
            "columns": ["selected"],
        },
    )

    assert cleaned.status_code == 200
    assert cleaned.get_json()["column_names"] == ["complete", "unselected"]
    assert cleaned.get_json()["rows"] == 3


def test_cleaning_that_would_remove_all_data_is_rejected_without_changing_dataset(client):
    uploaded = client.post(
        "/api/data",
        data={
            "session_id": "empty-cleaning-session",
            "file": (io.BytesIO(b"group,value\nA,\nB,\n"), "study.csv"),
        },
        content_type="multipart/form-data",
    )
    assert uploaded.status_code == 200

    cleaned = client.post(
        "/api/data/clean",
        json={
            "session_id": "empty-cleaning-session",
            "method": "drop_rows",
            "columns": ["value"],
        },
    )

    assert cleaned.status_code == 400
    assert "原資料未變更" in cleaned.get_json()["error"]
    download = client.get("/api/data/empty-cleaning-session/download")
    assert download.status_code == 200
    assert b"A," in download.data and b"B," in download.data


def test_example_supports_t_test_and_welch_anova(client):
    load_example(client)
    t_test = client.post(
        "/api/analysis/t-test",
        json={
            "session_id": "test-session",
            "test_type": "independent",
            "group": "組別",
            "value": "治療後",
            "groups": ["對照", "治療"],
        },
    )
    assert t_test.status_code == 200
    assert 0 <= t_test.get_json()["pvalue"] <= 1

    anova = client.post(
        "/api/analysis/anova",
        json={"session_id": "test-session", "group": "組別", "value": "治療後", "equal_var": False},
    )
    assert anova.status_code == 200
    assert anova.get_json()["groups"] == 2


def test_additional_parametric_and_nonparametric_analysis_endpoints(client):
    DATASETS["test-session"] = pd.DataFrame(
        {
            "group": ["A1"] * 6 + ["A2"] * 6,
            "factor_b": ["B1"] * 3 + ["B2"] * 3 + ["B1"] * 3 + ["B2"] * 3,
            "score": [1, 2, 3, 3, 4, 5, 5, 6, 7, 7, 8, 9],
            "baseline": [1, 2, 3, 2, 3, 4, 4, 5, 6, 5, 6, 7],
            "time1": [1, 2, 2, 3, 4, 4, 5, 6, 6, 7, 8, 8],
            "time2": [2, 3, 4, 4, 5, 6, 7, 8, 9, 9, 10, 11],
            "time3": [3, 5, 5, 6, 7, 8, 8, 10, 11, 12, 12, 14],
        }
    )
    requests = {
        "one-sample-t": {
            "value": "score",
            "population_mean": 4,
        },
        "two-way-anova": {
            "factor_a": "group",
            "factor_b": "factor_b",
            "value": "score",
        },
        "ancova": {
            "group": "group",
            "value": "score",
            "covariates": ["baseline"],
        },
        "repeated-anova": {"columns": ["time1", "time2", "time3"]},
        "mann-whitney": {
            "group": "group",
            "groups": ["A1", "A2"],
            "value": "score",
        },
        "wilcoxon": {"first": "time1", "second": "time2"},
        "sign-test": {"first": "time1", "second": "time2"},
        "kruskal-wallis": {"group": "group", "value": "score"},
        "friedman": {"columns": ["time1", "time2", "time3"]},
    }

    responses = {
        analysis: client.post(
            f"/api/analysis/{analysis}",
            json={"session_id": "test-session", **payload},
        )
        for analysis, payload in requests.items()
    }

    assert all(response.status_code == 200 for response in responses.values()), {
        analysis: response.get_json()
        for analysis, response in responses.items()
    }
    for analysis, response in responses.items():
        result = response.get_json()
        if analysis in {"two-way-anova", "ancova"}:
            assert result["effects"]
            assert all(0 <= effect["p 值"] <= 1 for effect in result["effects"])
        else:
            assert 0 <= result["pvalue"] <= 1


def test_survival_analysis_endpoint_and_report(client):
    rng = np.random.default_rng(42)
    sample_count = 120
    DATASETS["survival-session"] = pd.DataFrame(
        {
            "time": rng.exponential(scale=10, size=sample_count),
            "event": rng.binomial(1, 0.65, size=sample_count),
            "group": np.tile(["A", "B", "C"], sample_count // 3),
            "age": rng.normal(50, 10, size=sample_count),
        }
    )
    response = client.post(
        "/api/analysis/survival",
        json={
            "session_id": "survival-session",
            "time": "time",
            "event": "event",
            "group": "group",
            "covariates": ["age", "group"],
        },
    )
    assert response.status_code == 200, response.get_json()
    result = response.get_json()
    assert result["n"] == sample_count
    assert len(result["km_curves"]) == 3
    assert result["logrank"]["df"] == 2
    assert result["cox"]["coefficients"]
    assert result["cox"]["reference_categories"]["group"] == "A"
    assert result["plot"].startswith("data:image/png;base64,")

    report = client.post(
        "/api/report/export",
        json={
            "session_id": "survival-session",
            "format": "docx",
            "sections": ["survival"],
            "results": {"survival": [{"name": "time", "result": result}]},
        },
    )
    assert report.status_code == 200
    document = Document(io.BytesIO(report.data))
    content = "\n".join(paragraph.text for paragraph in document.paragraphs)
    content += "\n" + "\n".join(cell.text for table in document.tables for row in table.rows for cell in row.cells)
    assert "Kaplan–Meier" in content
    assert "Log-Rank" in content
    assert "Cox 比例風險回歸" in content
    assert "類別參照組" in content
    assert "較高的瞬時事件風險" in content
    assert len(document.inline_shapes) == 1


def test_median_split_survival_endpoint_and_detailed_docx_report(client):
    rng = np.random.default_rng(16)
    sample_count = 120
    DATASETS["median-survival-session"] = pd.DataFrame(
        {
            "Overall Survival (Months)": rng.uniform(2, 60, sample_count),
            "Overall Survival Status": rng.binomial(1, 0.7, sample_count),
            "MSLN": np.repeat(np.arange(1, 61), 2),
        }
    )
    response = client.post(
        "/api/analysis/survival-median-split",
        json={
            "session_id": "median-survival-session",
            "marker": "MSLN",
            "time": "Overall Survival (Months)",
            "event": "Overall Survival Status",
        },
    )
    assert response.status_code == 200, response.get_json()
    result = response.get_json()
    assert result["median_split"]["median"] == 30.5
    assert result["median_split"]["low_n"] == 60
    assert result["median_split"]["high_n"] == 60
    assert result["logrank"]["pvalue"] is not None
    assert result["cox"]["reference_categories"]["MSLN 中位數分群"] == result["median_split"]["low_group"]
    assert result["cox"]["coefficients"][0]["共變數"] == "高表現 vs 低表現（參考組）"
    assert result["plot"].startswith("data:image/png;base64,")
    assert result["forest_plot"].startswith("data:image/png;base64,")

    report = client.post(
        "/api/report/export",
        json={
            "session_id": "median-survival-session",
            "format": "docx",
            "title": "MSLN 生統分析交接報告",
            "source": "本機 Patient.xls",
            "sections": ["survival"],
            "results": {
                "survival": [
                    {
                        "name": "MSLN 中位數分群 Overall Survival",
                        "result": result,
                    }
                ]
            },
        },
    )
    assert report.status_code == 200
    document = Document(io.BytesIO(report.data))
    content = "\n".join(paragraph.text for paragraph in document.paragraphs)
    content += "\n" + "\n".join(cell.text for table in document.tables for row in table.rows for cell in row.cells)
    assert "中位數切點" in content
    assert "低表現組樣本數" in content
    assert "高表現組樣本數" in content
    assert "Log-Rank" in content
    assert "高表現 vs 低表現（參考組）" in content
    assert "HR 95% CI 下限" in content
    assert "Cox Forest Plot" in content
    assert len(document.inline_shapes) == 2


def test_survival_analysis_rejects_nonbinary_event_state(client):
    DATASETS["survival-session"] = pd.DataFrame({"time": [1, 2, 3], "event": [1, 2, 0]})
    response = client.post(
        "/api/analysis/survival",
        json={
            "session_id": "survival-session",
            "time": "time",
            "event": "event",
        },
    )
    assert response.status_code == 400
    assert "1（事件發生／死亡）" in response.get_json()["error"]


def test_categorical_tests_and_descriptive_analysis(client):
    load_example(client)
    chi_square = client.post(
        "/api/analysis/chi-square",
        json={"session_id": "test-session", "first": "組別", "second": "性別"},
    )
    assert chi_square.status_code == 200
    assert "cramers_v" in chi_square.get_json()

    correlation = client.post(
        "/api/analysis/correlation",
        json={"session_id": "test-session", "method": "spearman", "columns": ["治療前", "治療後"]},
    )
    assert correlation.status_code == 200
    assert len(correlation.get_json()["tests"]) == 1

    descriptive = client.post("/api/analysis/descriptive", json={"session_id": "test-session"})
    assert descriptive.status_code == 200
    assert descriptive.get_json()["numeric"]


def test_automatic_analysis_selects_tests_and_a_chart(client):
    load_example(client)
    response = client.post(
        "/api/analysis/automatic",
        json={"session_id": "test-session"},
    )
    assert response.status_code == 200
    result = response.get_json()
    methods = {item["分析方法"] for item in result["tests"]}
    assert {"Welch t 檢定", "卡方獨立性檢定", "Pearson 相關"} <= methods
    assert result["numeric_summary"]
    assert result["categorical_summary"]
    assert result["chart"]["chart_type"] == "box"
    assert any("無法辨識配對" in caution for caution in result["cautions"])


def test_count_plot_supports_categorical_only_chart(client):
    load_example(client)
    response = client.post(
        "/api/plot",
        json={
            "session_id": "test-session",
            "chart_type": "count",
            "x": "組別",
            "palette": "deep",
            "format": "png",
        },
    )
    assert response.status_code == 200
    assert response.mimetype == "image/png"
    assert response.data


@pytest.mark.parametrize(
    ("chart_type", "selection"),
    [
        ("strip", {"x": "組別", "y": "治療後"}),
        ("swarm", {"x": "組別", "y": "治療後"}),
        ("box", {"x": "組別", "y": "治療後"}),
        ("violin", {"x": "組別", "y": "治療後"}),
        ("boxen", {"x": "組別", "y": "治療後"}),
        ("point", {"x": "組別", "y": "治療後"}),
        ("bar", {"x": "組別", "y": "治療後"}),
        ("count", {"x": "組別"}),
        ("histogram", {"x": "治療後"}),
        ("scatter", {"x": "治療前", "y": "治療後"}),
        ("regression", {"x": "治療前", "y": "治療後"}),
        ("heatmap", {"columns": ["治療前", "治療後", "年齡"]}),
    ],
)
def test_plot_endpoint_supports_requested_chart_types(client, chart_type, selection):
    load_example(client)
    response = client.post(
        "/api/plot",
        json={
            "session_id": "test-session",
            "chart_type": chart_type,
            "palette": "deep",
            **selection,
        },
    )
    assert response.status_code == 200, response.get_json()
    assert response.mimetype == "image/png"
    assert response.data


def test_plot_endpoint_rejects_removed_morandi_palette(client):
    load_example(client)
    response = client.post(
        "/api/plot",
        json={
            "session_id": "test-session",
            "chart_type": "scatter",
            "x": "治療前",
            "y": "治療後",
            "palette": "morandi",
        },
    )
    assert response.status_code == 400


def test_automatic_analysis_uses_count_chart_for_categorical_data(client):
    uploaded = client.post(
        "/api/data",
        data={
            "session_id": "category-session",
            "file": (io.BytesIO(b"group,site\nA,north\nA,south\nB,north\nB,south\nB,south\n"), "groups.csv"),
        },
        content_type="multipart/form-data",
    )
    assert uploaded.status_code == 200
    response = client.post(
        "/api/analysis/automatic",
        json={"session_id": "category-session"},
    )
    assert response.status_code == 200
    assert response.get_json()["chart"]["chart_type"] == "count"


@pytest.mark.parametrize("file_format", ["docx", "pdf"])
def test_report_export_uses_selected_sections(client, file_format):
    load_example(client)
    response = client.post(
        "/api/report/export",
        json={
            "session_id": "test-session",
            "format": file_format,
            "title": "分析交接",
            "sections": ["overview"],
            "results": {},
        },
    )
    assert response.status_code == 200
    assert response.headers["Content-Disposition"].endswith(f".{file_format}")
    if file_format == "docx":
        assert response.mimetype == "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
        document = Document(io.BytesIO(response.data))
        content = "\n".join(paragraph.text for paragraph in document.paragraphs)
        content += "\n" + "\n".join(cell.text for table in document.tables for row in table.rows for cell in row.cells)
        assert "分析交接" in content
        assert "資料概覽" in content
        assert "交接提醒" in content
        assert "缺失值檢查" not in content
    else:
        assert response.mimetype == "application/pdf"
        assert response.data.startswith(b"%PDF-")
        assert b"MSung-Light" in response.data


def test_report_export_rejects_empty_or_unknown_sections(client):
    load_example(client)
    for sections in ([], ["unknown"]):
        response = client.post(
            "/api/report/export",
            json={
                "session_id": "test-session",
                "format": "pdf",
                "sections": sections,
                "results": {},
            },
        )
        assert response.status_code == 400
        assert "報告內容" in response.get_json()["error"]


def test_report_includes_manual_effects_and_chi_square_matrices(client):
    load_example(client)
    chi_square = client.post(
        "/api/analysis/chi-square",
        json={"session_id": "test-session", "first": "組別", "second": "性別"},
    ).get_json()
    response = client.post(
        "/api/report/export",
        json={
            "session_id": "test-session",
            "format": "docx",
            "sections": ["manual_tests"],
            "results": {
                "manual_tests": [
                    {
                        "name": "雙因子 ANOVA",
                        "result": {
                            "effects": [
                                {"效應": "組別", "F 統計量": 4.2, "p 值": 0.04},
                            ],
                        },
                    },
                    {"name": "卡方獨立性檢定", "result": chi_square},
                ],
            },
        },
    )
    assert response.status_code == 200
    document = Document(io.BytesIO(response.data))
    content = "\n".join(paragraph.text for paragraph in document.paragraphs)
    content += "\n" + "\n".join(cell.text for table in document.tables for row in table.rows for cell in row.cells)
    assert "雙因子 ANOVA：各效應檢定" in content
    assert "判讀：雙因子 ANOVA・組別" in content
    assert "卡方獨立性檢定：觀察次數" in content
    assert "卡方獨立性檢定：期望次數" in content


def test_docx_report_embeds_selected_chart(client):
    load_example(client)
    plot = client.post(
        "/api/plot",
        json={
            "session_id": "test-session",
            "chart_type": "box",
            "x": "組別",
            "y": "治療後",
            "format": "png",
        },
    )
    assert plot.status_code == 200
    response = client.post(
        "/api/report/export",
        json={
            "session_id": "test-session",
            "format": "docx",
            "sections": ["charts"],
            "results": {
                "charts": [{
                    "title": "組別比較圖",
                    "caption": "自動產生圖表",
                    "image": f"data:image/png;base64,{base64.b64encode(plot.data).decode('ascii')}",
                }],
            },
        },
    )
    assert response.status_code == 200
    document = Document(io.BytesIO(response.data))
    assert len(document.inline_shapes) == 1
    assert any(paragraph.text == "組別比較圖" for paragraph in document.paragraphs)


@pytest.mark.parametrize("file_format", ["docx", "pdf"])
def test_report_includes_section_interpretations_and_analysis_charts(client, file_format):
    uploaded = client.post(
        "/api/data",
        data={
            "session_id": "detailed-report-session",
            "file": (
                io.BytesIO(
                    b"group,site,measure,baseline\n"
                    b"A,north,10,8\n"
                    b"A,south,12,9\n"
                    b"A,north,,10\n"
                    b"A,south,11,9\n"
                    b"B,north,15,12\n"
                    b"B,south,17,14\n"
                    b"B,north,16,13\n"
                    b"B,south,18,15\n"
                ),
                "study.csv",
            ),
        },
        content_type="multipart/form-data",
    )
    assert uploaded.status_code == 200
    session_id = "detailed-report-session"
    automatic = client.post("/api/analysis/automatic", json={"session_id": session_id})
    descriptive = client.post("/api/analysis/descriptive", json={"session_id": session_id})
    correlation = client.post(
        "/api/analysis/correlation",
        json={"session_id": session_id, "method": "pearson"},
    )
    assert automatic.status_code == descriptive.status_code == correlation.status_code == 200

    response = client.post(
        "/api/report/export",
        json={
            "session_id": session_id,
            "format": file_format,
            "sections": ["missing", "descriptive", "automatic", "correlation"],
            "results": {
                "automatic": automatic.get_json(),
                "descriptive": descriptive.get_json(),
                "correlation": correlation.get_json(),
            },
        },
    )
    assert response.status_code == 200
    if file_format == "docx":
        document = Document(io.BytesIO(response.data))
        content = "\n".join(paragraph.text for paragraph in document.paragraphs)
        content += "\n" + "\n".join(cell.text for table in document.tables for row in table.rows for cell in row.cells)
        assert "描述統計判讀" in content
        assert "自動選擇的檢定" in content
        assert "相關係數熱圖" in content
        assert "判讀：" in content
        assert len(document.inline_shapes) >= 5
    else:
        assert response.data.startswith(b"%PDF-")
        assert b"/Subtype /Image" in response.data


@pytest.mark.parametrize(
    ("image_format", "content_type"),
    [("png", "image/png"), ("svg", "image/svg+xml")],
)
def test_seaborn_plot_download_formats(client, image_format, content_type):
    load_example(client)
    response = client.post(
        "/api/plot",
        json={
            "session_id": "test-session",
            "chart_type": "scatter",
            "x": "治療前",
            "y": "治療後",
            "palette": "muted",
            "format": image_format,
            "font_family": "Microsoft JhengHei",
        },
    )
    assert response.status_code == 200
    assert response.mimetype == content_type
    assert response.data


def test_invalid_analysis_selection_returns_clear_error(client):
    load_example(client)
    response = client.post(
        "/api/analysis/anova",
        json={"session_id": "test-session", "group": "missing", "value": "治療後"},
    )
    assert response.status_code == 400
    assert "欄位" in response.get_json()["error"]

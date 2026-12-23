import numpy as np
import pandas as pd
import pytest

from statistics_utils import (
    ancova_test,
    anova_test,
    categorical_summary,
    correlation_tests,
    cramers_v,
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


def test_independent_t_test_welch_reports_correct_degrees_of_freedom():
    data = pd.DataFrame(
        {"group": ["A"] * 3 + ["B"] * 4, "value": [1, 2, 3, 4, 5, 6, 7]}
    )
    result = independent_t_test(data, "group", "value", ["A", "B"])
    assert result["statistic"] == pytest.approx(-4.0414518843)
    assert result["df"] == pytest.approx(4.9591836735)
    assert result["mean_difference"] == pytest.approx(-3.5)


def test_paired_t_test_drops_incomplete_pairs():
    result = paired_t_test(pd.Series([3, 4, np.nan, 7]), pd.Series([1, 3, 9, 5]))
    assert result["n"] == 3
    assert result["df"] == 2
    assert result["mean_difference"] == pytest.approx(5 / 3)


def test_single_sample_t_test_uses_hypothesized_mean():
    result = single_sample_t_test(pd.Series([2, 4, 6, 8]), 3)
    assert result["n"] == 4
    assert result["df"] == 3
    assert result["sample_mean"] == pytest.approx(5)
    assert result["mean_difference"] == pytest.approx(2)
    assert 0 <= result["pvalue"] <= 1


def test_anova_supports_classical_and_welch_variants():
    data = pd.DataFrame(
        {"group": ["A"] * 3 + ["B"] * 3 + ["C"] * 3, "value": [1, 2, 3, 2, 4, 6, 7, 8, 9]}
    )
    classical = anova_test(data, "group", "value")
    welch = anova_test(data, "group", "value", equal_var=False)
    assert classical["statistic"] == pytest.approx(14.0)
    assert classical["df"] == "2, 6"
    assert 0 <= welch["pvalue"] <= 1
    assert len(classical["group_summary"]) == 3


def test_two_way_anova_reports_both_main_effects_and_interaction():
    data = pd.DataFrame(
        {
            "a": ["A1"] * 6 + ["A2"] * 6,
            "b": ["B1", "B1", "B2", "B2", "B3", "B3"] * 2,
            "value": [1, 2, 2, 3, 3, 4, 4, 5, 5, 6, 6, 7],
        }
    )
    result = two_way_anova_test(data, "a", "b", "value")
    assert len(result["effects"]) == 3
    assert {effect["效應"] for effect in result["effects"]} == {
        "a",
        "b",
        "a × b",
    }
    assert all(0 <= effect["p 值"] <= 1 for effect in result["effects"])


def test_ancova_reports_adjusted_group_and_covariate_effects():
    data = pd.DataFrame(
        {
            "group": ["A"] * 6 + ["B"] * 6,
            "baseline": list(range(1, 13)),
            "outcome": [2, 4, 5, 7, 8, 10, 7, 9, 10, 12, 13, 15],
        }
    )
    result = ancova_test(data, "group", "outcome", ["baseline"])
    assert result["n"] == 12
    assert {effect["效應"] for effect in result["effects"]} == {"group", "baseline"}
    assert all(0 <= effect["p 值"] <= 1 for effect in result["effects"])


def test_repeated_measures_anova_drops_incomplete_subjects():
    data = pd.DataFrame(
        {
            "before": [1, 2, 4, 5, np.nan],
            "after": [2, 4, 5, 8, 9],
            "followup": [4, 5, 7, 9, 10],
        }
    )
    result = repeated_measures_anova_test(data, ["before", "after", "followup"])
    assert result["n"] == 4
    assert result["conditions"] == 3
    assert 0 <= result["pvalue"] <= 1


def test_nonparametric_tests_return_valid_statistics():
    data = pd.DataFrame(
        {
            "group": ["A"] * 4 + ["B"] * 4 + ["C"] * 4,
            "score": [1, 2, 3, 4, 4, 5, 6, 7, 7, 8, 9, 10],
            "time1": [1, 3, 2, 5, 4, 6, 5, 8, 7, 9, 8, 10],
            "time2": [2, 4, 4, 6, 5, 7, 7, 9, 9, 11, 10, 12],
            "time3": [3, 5, 5, 8, 7, 9, 9, 11, 11, 13, 12, 14],
        }
    )
    mann_whitney = mann_whitney_u_test(data, "group", "score", ["A", "B"])
    wilcoxon = wilcoxon_signed_rank_test(data["time1"], data["time2"])
    signs = sign_test(data["time1"], data["time2"])
    kruskal = kruskal_wallis_test(data, "group", "score")
    friedman = friedman_test(data, ["time1", "time2", "time3"])
    for result in (mann_whitney, wilcoxon, signs, kruskal, friedman):
        assert 0 <= result["pvalue"] <= 1
    assert kruskal["groups"] == 3
    assert friedman["conditions"] == 3


def test_survival_analysis_returns_kaplan_meier_and_logrank_results():
    data = pd.DataFrame(
        {
            "time": [1, 2, 3, 4, 1, 2, 3, 4, 5, 6, 7, 8],
            "event": [1, 0, 1, 0, 0, 1, 1, 0, 1, 0, 1, 0],
            "group": ["A"] * 4 + ["B"] * 4 + ["C"] * 4,
            "age": [20, 25, 30, 35, 40, 45, 50, 55, 60, 65, 70, 75],
        }
    )
    result = survival_analysis_test(data, "time", "event", "group")

    assert result["n"] == 12
    assert result["events"] == 6
    assert len(result["km_curves"]) == 3
    group_a_curve = result["km_curves"][0]["curve"]
    assert group_a_curve[0]["存活率"] == pytest.approx(0.75)
    assert group_a_curve[1]["存活率"] == pytest.approx(0.75)
    assert result["logrank"]["df"] == 2
    assert 0 <= result["logrank"]["pvalue"] <= 1


def test_survival_analysis_returns_cox_hazard_ratios():
    rng = np.random.default_rng(42)
    sample_count = 120
    data = pd.DataFrame(
        {
            "time": rng.exponential(scale=10, size=sample_count),
            "event": rng.binomial(1, 0.65, size=sample_count),
            "group": np.tile(["A", "B", "C"], sample_count // 3),
            "age": rng.normal(50, 10, size=sample_count),
        }
    )
    result = survival_analysis_test(data, "time", "event", "group", ["age", "group"])

    assert result["cox"]["ties"] == "Efron"
    assert result["cox"]["coefficients"]
    assert result["cox"]["reference_categories"]["group"] == "A"
    assert all(0 <= item["p 值"] <= 1 for item in result["cox"]["coefficients"])
    assert all(item["HR 95% CI 下限"] <= item["HR 95% CI 上限"] for item in result["cox"]["coefficients"])


def test_survival_analysis_requires_binary_event_status():
    data = pd.DataFrame({"time": [1, 2, 3], "event": [1, 2, 0]})
    with pytest.raises(ValueError, match="1（事件發生／死亡）"):
        survival_analysis_test(data, "time", "event")


def test_median_split_survival_uses_low_expression_as_cox_reference():
    rng = np.random.default_rng(16)
    data = pd.DataFrame(
        {
            "time": rng.uniform(2, 60, 120),
            "event": rng.binomial(1, 0.7, 120),
            "MSLN": np.repeat(np.arange(1, 61), 2),
        }
    )
    result = median_split_survival_analysis(data, "MSLN", "time", "event")

    assert result["median_split"]["median"] == 30.5
    assert result["median_split"]["low_n"] == 60
    assert result["median_split"]["high_n"] == 60
    assert result["median_split"]["ties_at_median"] == 0
    assert result["logrank"]["groups"] == [
        result["median_split"]["low_group"],
        result["median_split"]["high_group"],
    ]
    assert result["cox"]["reference_categories"] == {
        "MSLN 中位數分群": result["median_split"]["low_group"]
    }
    assert result["cox"]["coefficients"][0]["共變數"] == "高表現 vs 低表現（參考組）"


def test_chi_square_effect_size_and_categorical_missing_summary():
    assert cramers_v(10, np.array([[10, 0], [0, 10]])) == pytest.approx(np.sqrt(0.5))
    summary = categorical_summary(pd.Series(["x", None, "x"]))
    assert summary["次數"].tolist() == [2, 1]
    assert "缺失" in summary["類別"].values


def test_correlation_tests_use_pairwise_complete_observations():
    data = pd.DataFrame({"x": [1, 2, 3, 4], "y": [2, 4, np.nan, 8]})
    result = correlation_tests(data, "pearson").iloc[0]
    assert result["有效樣本數"] == 3
    assert result["相關係數"] == pytest.approx(1.0)

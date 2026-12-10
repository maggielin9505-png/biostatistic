import numpy as np
import pandas as pd
import pytest

from statistics_utils import (
    anova_test,
    categorical_summary,
    correlation_tests,
    cramers_v,
    independent_t_test,
    paired_t_test,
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

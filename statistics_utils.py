from __future__ import annotations

from itertools import combinations

import numpy as np
import pandas as pd
from scipy import stats
from statsmodels.stats.oneway import anova_oneway


def describe_numeric(data: pd.DataFrame) -> pd.DataFrame:
    summary = data.describe().T
    summary = summary.rename(
        columns={
            "count": "有效樣本數",
            "mean": "平均數",
            "std": "標準差（樣本）",
            "min": "最小值",
            "25%": "第 1 四分位數",
            "50%": "中位數",
            "75%": "第 3 四分位數",
            "max": "最大值",
        }
    )
    return summary


def categorical_summary(series: pd.Series) -> pd.DataFrame:
    counts = series.value_counts(dropna=False)
    return pd.DataFrame(
        {
            "類別": counts.index.map(lambda value: "缺失" if pd.isna(value) else value),
            "次數": counts.values,
            "比例 (%)": (counts.values / len(series) * 100).round(2),
        }
    )


def independent_t_test(
    data: pd.DataFrame,
    group_column: str,
    value_column: str,
    groups: list,
    equal_var: bool = False,
    alternative: str = "two-sided",
) -> dict:
    first = data.loc[data[group_column] == groups[0], value_column].dropna().astype(float)
    second = data.loc[data[group_column] == groups[1], value_column].dropna().astype(float)
    if len(first) < 2 or len(second) < 2:
        raise ValueError("每組至少需要兩筆有效觀測值。")
    test = stats.ttest_ind(first, second, equal_var=equal_var, alternative=alternative)
    if equal_var:
        df = len(first) + len(second) - 2
    else:
        first_var = first.var(ddof=1) / len(first)
        second_var = second.var(ddof=1) / len(second)
        df = (first_var + second_var) ** 2 / (
            first_var**2 / (len(first) - 1) + second_var**2 / (len(second) - 1)
        )
    return {
        "statistic": float(test.statistic),
        "pvalue": float(test.pvalue),
        "df": float(df),
        "n1": len(first),
        "n2": len(second),
        "mean1": float(first.mean()),
        "mean2": float(second.mean()),
        "mean_difference": float(first.mean() - second.mean()),
    }


def paired_t_test(first: pd.Series, second: pd.Series, alternative: str = "two-sided") -> dict:
    pairs = pd.concat([first, second], axis=1).dropna().astype(float)
    if len(pairs) < 2:
        raise ValueError("至少需要兩組完整配對觀測值。")
    test = stats.ttest_rel(pairs.iloc[:, 0], pairs.iloc[:, 1], alternative=alternative)
    return {
        "statistic": float(test.statistic),
        "pvalue": float(test.pvalue),
        "df": len(pairs) - 1,
        "n": len(pairs),
        "mean_difference": float((pairs.iloc[:, 0] - pairs.iloc[:, 1]).mean()),
    }


def anova_test(data: pd.DataFrame, group_column: str, value_column: str, equal_var: bool = True) -> dict:
    usable = data[[group_column, value_column]].dropna()
    groups = [
        group[value_column].astype(float).to_numpy()
        for _, group in usable.groupby(group_column, observed=True)
    ]
    if len(groups) < 2:
        raise ValueError("ANOVA 至少需要兩組有效資料。")
    if any(len(group) < 2 for group in groups):
        raise ValueError("ANOVA 的每組至少需要兩筆有效觀測值。")
    if equal_var:
        test = stats.f_oneway(*groups)
        statistic, pvalue, df_num, df_denom = (
            float(test.statistic),
            float(test.pvalue),
            len(groups) - 1,
            len(usable) - len(groups),
        )
    else:
        test = anova_oneway(groups, use_var="unequal")
        statistic, pvalue = float(test.statistic), float(test.pvalue)
        df_num, df_denom = float(test.df_num), float(test.df_denom)
    summary = (
        usable.groupby(group_column, observed=True)[value_column]
        .agg(["count", "mean", "std"])
        .reset_index()
        .rename(columns={group_column: "組別", "count": "樣本數", "mean": "平均數", "std": "標準差"})
    )
    return {
        "statistic": statistic,
        "pvalue": pvalue,
        "df": f"{df_num:g}, {df_denom:g}",
        "groups": len(groups),
        "n": len(usable),
        "group_summary": summary,
    }


def cramers_v(chi_square: float, observed: np.ndarray) -> float:
    total = observed.sum()
    denominator = total * min(observed.shape[0] - 1, observed.shape[1] - 1)
    if denominator <= 0:
        return float("nan")
    return float(np.sqrt(chi_square / denominator))


def correlation_tests(data: pd.DataFrame, method: str = "pearson") -> pd.DataFrame:
    functions = {
        "pearson": stats.pearsonr,
        "spearman": stats.spearmanr,
        "kendall": stats.kendalltau,
    }
    if method not in functions:
        raise ValueError(f"不支援的相關方法：{method}")
    rows = []
    for first, second in combinations(data.columns, 2):
        pair = data[[first, second]].dropna()
        if len(pair) < 2:
            coefficient, pvalue = float("nan"), float("nan")
        elif method == "pearson" and len(pair) < 3:
            coefficient, pvalue = float("nan"), float("nan")
        else:
            result = functions[method](pair[first], pair[second])
            coefficient, pvalue = float(result.statistic), float(result.pvalue)
        rows.append(
            {
                "變項一": first,
                "變項二": second,
                "相關係數": coefficient,
                "p 值": pvalue,
                "有效樣本數": len(pair),
            }
        )
    return pd.DataFrame(rows)

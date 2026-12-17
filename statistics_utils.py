from __future__ import annotations

from itertools import combinations

import numpy as np
import pandas as pd
from scipy import stats
from statsmodels.formula.api import ols
from statsmodels.stats.anova import AnovaRM, anova_lm
from statsmodels.stats.oneway import anova_oneway


def single_sample_t_test(
    values: pd.Series,
    population_mean: float,
    alternative: str = "two-sided",
) -> dict:
    sample = values.dropna().astype(float)
    if len(sample) < 2:
        raise ValueError("單一樣本 t 檢定至少需要兩筆有效觀測值。")
    if not np.isfinite(population_mean):
        raise ValueError("檢定母體平均數必須是有限數值。")
    test = stats.ttest_1samp(sample, popmean=population_mean, alternative=alternative)
    return {
        "statistic": float(test.statistic),
        "pvalue": float(test.pvalue),
        "df": len(sample) - 1,
        "n": len(sample),
        "sample_mean": float(sample.mean()),
        "population_mean": float(population_mean),
        "mean_difference": float(sample.mean() - population_mean),
    }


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


def two_way_anova_test(
    data: pd.DataFrame,
    factor_a: str,
    factor_b: str,
    value_column: str,
) -> dict:
    if len({factor_a, factor_b, value_column}) != 3:
        raise ValueError("兩個因子與結果欄位必須是不同欄位。")
    usable = data[[factor_a, factor_b, value_column]].dropna().copy()
    if not pd.api.types.is_numeric_dtype(usable[value_column]):
        raise ValueError("ANOVA 結果欄位必須是數值欄位。")
    counts = usable.groupby([factor_a, factor_b], observed=True).size()
    levels_a = usable[factor_a].nunique()
    levels_b = usable[factor_b].nunique()
    if levels_a < 2 or levels_b < 2:
        raise ValueError("雙因子 ANOVA 的兩個因子都至少需要兩個有效類別。")
    if len(counts) != levels_a * levels_b or (counts < 2).any():
        raise ValueError("雙因子 ANOVA 每個因子組合至少需要兩筆完整觀測值。")
    model_data = pd.DataFrame(
        {
            "outcome": usable[value_column].to_numpy(dtype=float),
            "factor_a": usable[factor_a].astype("category").to_numpy(),
            "factor_b": usable[factor_b].astype("category").to_numpy(),
        }
    )
    model = ols("outcome ~ C(factor_a) * C(factor_b)", data=model_data).fit()
    table = anova_lm(model, typ=2).rename(
        columns={"sum_sq": "平方和", "df": "自由度", "F": "F 統計量", "PR(>F)": "p 值"}
    )
    residual_ss = float(table.loc["Residual", "平方和"])
    effect_labels = {
        "C(factor_a)": factor_a,
        "C(factor_b)": factor_b,
        "C(factor_a):C(factor_b)": f"{factor_a} × {factor_b}",
    }
    effects = []
    for effect in table.index:
        if effect == "Residual":
            continue
        sum_squares = float(table.loc[effect, "平方和"])
        effects.append(
            {
                "效應": effect_labels[effect],
                "平方和": sum_squares,
                "自由度": float(table.loc[effect, "自由度"]),
                "F 統計量": float(table.loc[effect, "F 統計量"]),
                "p 值": float(table.loc[effect, "p 值"]),
                "partial_eta_squared": sum_squares / (sum_squares + residual_ss),
            }
        )
    return {
        "effects": effects,
        "n": len(usable),
        "factor_a": factor_a,
        "factor_b": factor_b,
        "value": value_column,
        "sum_of_squares": "Type II",
    }


def ancova_test(
    data: pd.DataFrame,
    group_column: str,
    value_column: str,
    covariate_columns: list[str],
) -> dict:
    if not covariate_columns:
        raise ValueError("共變數分析至少需要選擇一個數值共變數。")
    if len(set(covariate_columns)) != len(covariate_columns):
        raise ValueError("共變數欄位不可重複。")
    if group_column == value_column or group_column in covariate_columns or value_column in covariate_columns:
        raise ValueError("分組、結果與共變數欄位必須彼此不同。")
    selected = [group_column, value_column, *covariate_columns]
    usable = data[selected].dropna().copy()
    if not pd.api.types.is_numeric_dtype(usable[value_column]):
        raise ValueError("共變數分析的結果欄位必須是數值欄位。")
    for column in covariate_columns:
        if not pd.api.types.is_numeric_dtype(usable[column]):
            raise ValueError(f"共變數「{column}」必須是數值欄位。")
        if usable[column].nunique() < 2:
            raise ValueError(f"共變數「{column}」必須有至少兩個不同數值。")
    if usable[group_column].nunique() < 2:
        raise ValueError("共變數分析的分組欄位至少需要兩組。")
    model_data = pd.DataFrame(
        {
            "outcome": usable[value_column].to_numpy(dtype=float),
            "factor": usable[group_column].astype("category").to_numpy(),
            **{
                f"covariate_{index}": usable[column].to_numpy(dtype=float)
                for index, column in enumerate(covariate_columns)
            },
        }
    )
    terms = ["C(factor)", *[f"covariate_{index}" for index in range(len(covariate_columns))]]
    model = ols(f"outcome ~ {' + '.join(terms)}", data=model_data).fit()
    table = anova_lm(model, typ=2)
    residual_ss = float(table.loc["Residual", "sum_sq"])
    effects = []
    for term in table.index:
        if term == "Residual":
            continue
        sum_squares = float(table.loc[term, "sum_sq"])
        effects.append(
            {
                "效應": group_column if term == "C(factor)" else covariate_columns[int(term.split("_")[-1])],
                "平方和": sum_squares,
                "自由度": float(table.loc[term, "df"]),
                "F 統計量": float(table.loc[term, "F"]),
                "p 值": float(table.loc[term, "PR(>F)"]),
                "partial_eta_squared": sum_squares / (sum_squares + residual_ss),
            }
        )
    return {
        "effects": effects,
        "n": len(usable),
        "group": group_column,
        "value": value_column,
        "covariates": covariate_columns,
        "sum_of_squares": "Type II",
        "note": "模型假設各組共變數斜率相同；請檢查組別與共變數交互作用。",
    }


def repeated_measures_anova_test(data: pd.DataFrame, value_columns: list[str]) -> dict:
    if len(value_columns) < 2:
        raise ValueError("重複量數 ANOVA 至少需要兩個不同時間點／條件欄位。")
    if len(set(value_columns)) != len(value_columns):
        raise ValueError("測量欄位不可重複。")
    if any(not pd.api.types.is_numeric_dtype(data[column]) for column in value_columns):
        raise ValueError("重複量數測量欄位必須全部為數值欄位。")
    wide = data[value_columns].dropna()
    if len(wide) < 2:
        raise ValueError("至少需要兩位在所有測量條件下都有完整資料的受試者。")
    long = (
        wide.assign(subject=np.arange(len(wide)))
        .melt(id_vars="subject", var_name="condition", value_name="outcome")
    )
    result = AnovaRM(
        long,
        depvar="outcome",
        subject="subject",
        within=["condition"],
    ).fit()
    row = result.anova_table.iloc[0]
    df_num = float(row["Num DF"])
    df_denom = float(row["Den DF"])
    statistic = float(row["F Value"])
    return {
        "statistic": statistic,
        "pvalue": float(row["Pr > F"]),
        "df": f"{df_num:g}, {df_denom:g}",
        "n": len(wide),
        "conditions": len(value_columns),
        "value_columns": value_columns,
        "partial_eta_squared": (statistic * df_num) / (statistic * df_num + df_denom),
        "note": "以寬格式欄位代表同一受試者的重複測量；採未校正球形性結果，AnovaRM 不支援組間因子。",
    }


def _two_group_samples(
    data: pd.DataFrame,
    group_column: str,
    value_column: str,
    groups: list,
) -> tuple[pd.Series, pd.Series]:
    if len(groups) != 2 or groups[0] == groups[1]:
        raise ValueError("請選擇兩個不同的比較組別。")
    if not pd.api.types.is_numeric_dtype(data[value_column]):
        raise ValueError("結果欄位必須是數值欄位。")
    first = data.loc[data[group_column] == groups[0], value_column].dropna().astype(float)
    second = data.loc[data[group_column] == groups[1], value_column].dropna().astype(float)
    if len(first) < 2 or len(second) < 2:
        raise ValueError("每組至少需要兩筆有效觀測值。")
    return first, second


def mann_whitney_u_test(
    data: pd.DataFrame,
    group_column: str,
    value_column: str,
    groups: list,
    alternative: str = "two-sided",
) -> dict:
    first, second = _two_group_samples(data, group_column, value_column, groups)
    test = stats.mannwhitneyu(first, second, alternative=alternative, method="auto")
    return {
        "statistic": float(test.statistic),
        "pvalue": float(test.pvalue),
        "df": None,
        "n1": len(first),
        "n2": len(second),
        "median1": float(first.median()),
        "median2": float(second.median()),
        "alternative": alternative,
    }


def wilcoxon_signed_rank_test(
    first: pd.Series,
    second: pd.Series,
    alternative: str = "two-sided",
) -> dict:
    pairs = pd.concat([first, second], axis=1).dropna().astype(float)
    differences = pairs.iloc[:, 0] - pairs.iloc[:, 1]
    nonzero = differences[differences != 0]
    if len(nonzero) < 2:
        raise ValueError("Wilcoxon 符號等級檢定至少需要兩筆非零配對差值。")
    test = stats.wilcoxon(
        pairs.iloc[:, 0],
        pairs.iloc[:, 1],
        alternative=alternative,
        zero_method="wilcox",
        method="auto",
    )
    return {
        "statistic": float(test.statistic),
        "pvalue": float(test.pvalue),
        "df": None,
        "n": len(pairs),
        "nonzero_pairs": len(nonzero),
        "median_difference": float(differences.median()),
        "alternative": alternative,
    }


def sign_test(
    first: pd.Series,
    second: pd.Series,
    alternative: str = "two-sided",
) -> dict:
    pairs = pd.concat([first, second], axis=1).dropna().astype(float)
    differences = pairs.iloc[:, 0] - pairs.iloc[:, 1]
    differences = differences[differences != 0]
    if differences.empty:
        raise ValueError("符號檢定至少需要一筆非零配對差值。")
    positive = int((differences > 0).sum())
    test = stats.binomtest(positive, len(differences), p=0.5, alternative=alternative)
    return {
        "statistic": positive,
        "pvalue": float(test.pvalue),
        "df": None,
        "n": len(differences),
        "positive": positive,
        "negative": int((differences < 0).sum()),
        "ties": int(len(pairs) - len(differences)),
        "median_difference": float(pairs.iloc[:, 0].sub(pairs.iloc[:, 1]).median()),
        "alternative": alternative,
    }


def kruskal_wallis_test(data: pd.DataFrame, group_column: str, value_column: str) -> dict:
    if not pd.api.types.is_numeric_dtype(data[value_column]):
        raise ValueError("結果欄位必須是數值欄位。")
    usable = data[[group_column, value_column]].dropna()
    groups = [
        group[value_column].astype(float).to_numpy()
        for _, group in usable.groupby(group_column, observed=True)
    ]
    if len(groups) < 2:
        raise ValueError("Kruskal-Wallis 檢定至少需要兩組有效資料。")
    if any(len(group) < 2 for group in groups):
        raise ValueError("Kruskal-Wallis 檢定的每組至少需要兩筆有效觀測值。")
    test = stats.kruskal(*groups)
    summary = (
        usable.groupby(group_column, observed=True)[value_column]
        .agg(["count", "median"])
        .reset_index()
        .rename(columns={group_column: "組別", "count": "樣本數", "median": "中位數"})
    )
    return {
        "statistic": float(test.statistic),
        "pvalue": float(test.pvalue),
        "df": len(groups) - 1,
        "groups": len(groups),
        "n": len(usable),
        "group_summary": summary,
    }


def friedman_test(data: pd.DataFrame, value_columns: list[str]) -> dict:
    if len(value_columns) < 3:
        raise ValueError("Friedman 檢定至少需要三個重複測量條件。")
    if len(set(value_columns)) != len(value_columns):
        raise ValueError("測量欄位不可重複。")
    if any(not pd.api.types.is_numeric_dtype(data[column]) for column in value_columns):
        raise ValueError("Friedman 測量欄位必須全部為數值欄位。")
    complete = data[value_columns].dropna().astype(float)
    if len(complete) < 2:
        raise ValueError("至少需要兩位完整配對的受試者。")
    test = stats.friedmanchisquare(*(complete[column] for column in value_columns))
    return {
        "statistic": float(test.statistic),
        "pvalue": float(test.pvalue),
        "df": len(value_columns) - 1,
        "n": len(complete),
        "conditions": len(value_columns),
        "value_columns": value_columns,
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

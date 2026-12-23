from __future__ import annotations

import math
import warnings
from itertools import combinations

import numpy as np
import pandas as pd
from scipy import stats
from statsmodels.duration.hazard_regression import PHReg
from statsmodels.formula.api import ols
from statsmodels.stats.anova import AnovaRM, anova_lm
from statsmodels.stats.oneway import anova_oneway
from statsmodels.tools.sm_exceptions import ConvergenceWarning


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


def _kaplan_meier_curve(observations: pd.DataFrame) -> dict:
    survival = 1.0
    greenwood_sum = 0.0
    points = []
    z_value = float(stats.norm.ppf(0.975))

    for time in np.sort(observations["time"].unique()):
        at_risk = int((observations["time"] >= time).sum())
        at_time = observations["time"] == time
        events = int((at_time & (observations["event"] == 1)).sum())
        censored = int((at_time & (observations["event"] == 0)).sum())
        if events:
            survival *= 1 - events / at_risk
            if at_risk > events:
                greenwood_sum += events / (at_risk * (at_risk - events))

        if survival <= 0:
            lower = upper = 0.0
        elif survival >= 1 or greenwood_sum == 0:
            lower = upper = survival
        else:
            log_negative_log = math.log(-math.log(survival))
            standard_error = math.sqrt(greenwood_sum) / abs(math.log(survival))
            lower = math.exp(-math.exp(log_negative_log + z_value * standard_error))
            upper = math.exp(-math.exp(log_negative_log - z_value * standard_error))

        points.append(
            {
                "時間": float(time),
                "風險集人數": at_risk,
                "事件數": events,
                "設限數": censored,
                "存活率": float(survival),
                "95% CI 下限": float(lower),
                "95% CI 上限": float(upper),
            }
        )

    return {
        "curve": points,
        "censor_times": [
            {"時間": row["時間"], "存活率": row["存活率"]}
            for row in points
            if row["設限數"] > 0
        ],
    }


def _logrank_test(observations: pd.DataFrame) -> dict | None:
    groups = list(pd.unique(observations["group"]))
    if len(groups) < 2:
        return None

    score = np.zeros(len(groups), dtype=float)
    covariance = np.zeros((len(groups), len(groups)), dtype=float)
    event_times = np.sort(observations.loc[observations["event"] == 1, "time"].unique())

    for time in event_times:
        risk_set = observations[observations["time"] >= time]
        at_risk = np.array(
            [(risk_set["group"] == group).sum() for group in groups],
            dtype=float,
        )
        events = observations[
            (observations["time"] == time) & (observations["event"] == 1)
        ]
        observed = np.array(
            [(events["group"] == group).sum() for group in groups],
            dtype=float,
        )
        total_at_risk = at_risk.sum()
        total_events = observed.sum()
        if total_at_risk == 0 or total_events == 0:
            continue

        proportions = at_risk / total_at_risk
        score += observed - total_events * proportions
        if total_at_risk > 1:
            covariance += (
                total_events
                * (total_at_risk - total_events)
                / (total_at_risk - 1)
                * (np.diag(proportions) - np.outer(proportions, proportions))
            )

    reduced_score = score[:-1]
    reduced_covariance = covariance[:-1, :-1]
    degrees = len(groups) - 1
    if not np.any(reduced_covariance):
        statistic = 0.0
        pvalue = 1.0
    else:
        statistic = max(
            0.0,
            float(reduced_score @ np.linalg.pinv(reduced_covariance) @ reduced_score),
        )
        pvalue = float(stats.chi2.sf(statistic, degrees))
    return {
        "statistic": statistic,
        "df": degrees,
        "pvalue": pvalue,
        "groups": [str(group) for group in groups],
    }


def _cox_regression(observations: pd.DataFrame, covariates: pd.DataFrame) -> dict:
    model_data = pd.concat([observations[["time", "event"]], covariates], axis=1).dropna()
    if len(model_data) < 3:
        raise ValueError("Cox 回歸至少需要三筆完整觀測值。")
    if not model_data["event"].any():
        raise ValueError("Cox 回歸至少需要一筆事件發生資料。")

    numeric = [column for column in covariates if pd.api.types.is_numeric_dtype(covariates[column])]
    categorical = [column for column in covariates if column not in numeric]
    design = model_data[covariates.columns].copy()
    reference_categories = {}
    for column in numeric:
        design[column] = pd.to_numeric(design[column], errors="coerce")
    if categorical:
        for column in categorical:
            levels = (
                list(design[column].cat.categories)
                if isinstance(design[column].dtype, pd.CategoricalDtype)
                else list(pd.unique(design[column]))
            )
            observed_levels = set(pd.unique(design[column].dropna()))
            levels = [level for level in levels if level in observed_levels]
            if len(levels) < 2:
                raise ValueError(f"Cox 類別共變數「{column}」至少需要兩個有效類別。")
            reference_categories[column] = str(levels[0])
            design[column] = pd.Categorical(design[column], categories=levels)
        design = pd.get_dummies(
            design,
            columns=categorical,
            drop_first=True,
            dtype=float,
        )
    design = design.astype(float)
    if design.empty or design.shape[1] == 0:
        raise ValueError("所選 Cox 共變數無法建立有效模型，請選擇有變異的欄位。")
    if not np.isfinite(design.to_numpy()).all():
        raise ValueError("Cox 共變數含有非有限數值，請先整理資料。")
    if np.linalg.matrix_rank(design.to_numpy()) < design.shape[1]:
        raise ValueError("Cox 共變數存在完全共線性，請移除重複或冗餘欄位。")
    if int(model_data["event"].sum()) <= design.shape[1]:
        raise ValueError("Cox 回歸的事件數不足以估計所選共變數，請減少欄位或增加事件資料。")

    try:
        with warnings.catch_warnings(record=True) as model_warnings:
            warnings.simplefilter("always", ConvergenceWarning)
            fitted = PHReg(
                model_data["time"].to_numpy(dtype=float),
                design.to_numpy(dtype=float),
                status=model_data["event"].to_numpy(dtype=int),
                ties="efron",
            ).fit(disp=0)
    except (ValueError, np.linalg.LinAlgError) as error:
        raise ValueError("Cox 回歸無法收斂，請檢查樣本數、事件數與共變數。") from error

    confidence_intervals = fitted.conf_int()
    if any(issubclass(item.category, ConvergenceWarning) for item in model_warnings):
        raise ValueError("Cox 回歸未收斂，請檢查樣本數、事件數與共變數。")
    if not (
        np.isfinite(fitted.params).all()
        and np.isfinite(fitted.bse).all()
        and np.isfinite(fitted.pvalues).all()
        and np.isfinite(confidence_intervals).all()
    ):
        raise ValueError("Cox 回歸無法產生有限的估計值，請檢查事件數與共變數。")
    coefficients = []
    for index, name in enumerate(design.columns):
        coefficient = float(fitted.params[index])
        lower = float(confidence_intervals[index, 0])
        upper = float(confidence_intervals[index, 1])
        coefficients.append(
            {
                "共變數": str(name),
                "迴歸係數": coefficient,
                "標準誤": float(fitted.bse[index]),
                "風險比 HR": float(np.exp(np.clip(coefficient, -700, 700))),
                "HR 95% CI 下限": float(np.exp(np.clip(lower, -700, 700))),
                "HR 95% CI 上限": float(np.exp(np.clip(upper, -700, 700))),
                "p 值": float(fitted.pvalues[index]),
            }
        )
    return {
        "n": int(len(model_data)),
        "events": int(model_data["event"].sum()),
        "ties": "Efron",
        "reference_categories": reference_categories,
        "coefficients": coefficients,
    }


def survival_analysis_test(
    data: pd.DataFrame,
    time_column: str,
    event_column: str,
    group_column: str | None = None,
    covariate_columns: list[str] | None = None,
) -> dict:
    covariate_columns = covariate_columns or []
    selected_columns = [time_column, event_column, *([group_column] if group_column else []), *covariate_columns]
    if (
        time_column == event_column
        or time_column in covariate_columns
        or event_column in covariate_columns
        or time_column == group_column
        or event_column == group_column
        or len(set(covariate_columns)) != len(covariate_columns)
    ):
        raise ValueError("生存時間與事件狀態須使用不同欄位；共變數不可重複或與時間／事件欄位相同。")
    if any(column not in data.columns for column in selected_columns):
        raise ValueError("存活分析欄位不存在於資料中。")

    times = pd.to_numeric(data[time_column], errors="coerce")
    invalid_times = data[time_column].notna() & times.isna()
    if invalid_times.any():
        raise ValueError("生存時間必須是數值欄位。")
    if not np.isfinite(times.dropna().to_numpy(dtype=float)).all():
        raise ValueError("生存時間不得包含無限值。")
    if (times.dropna() < 0).any():
        raise ValueError("生存時間不可為負值。")

    events = pd.to_numeric(data[event_column], errors="coerce")
    invalid_events = data[event_column].notna() & (
        events.isna() | ~events.isin([0, 1])
    )
    if invalid_events.any():
        raise ValueError("事件狀態只能使用 1（事件發生／死亡）或 0（設限）。")

    observations = pd.DataFrame({"time": times, "event": events}, index=data.index)
    if group_column:
        observations["group"] = data[group_column]
    observations = observations.dropna(subset=["time", "event"])
    observations["event"] = observations["event"].astype(int)
    if group_column:
        observations = observations.dropna(subset=["group"])
    if observations.empty:
        raise ValueError("生存時間與事件狀態至少需要一筆完整資料。")

    if group_column:
        group_values = (
            list(observations["group"].cat.categories)
            if isinstance(observations["group"].dtype, pd.CategoricalDtype)
            else list(pd.unique(observations["group"]))
        )
        observed_groups = set(pd.unique(observations["group"].dropna()))
        group_values = [value for value in group_values if value in observed_groups]
        if len(group_values) > 20:
            raise ValueError("存活曲線分組最多支援 20 個組別。")
    else:
        group_values = ["全部"]
        observations["group"] = "全部"

    curves = []
    for group in group_values:
        subset = observations[observations["group"] == group]
        curve = _kaplan_meier_curve(subset)
        curves.append({"group": str(group), **curve})

    logrank = _logrank_test(observations) if group_column else None
    cox = None
    if covariate_columns:
        cox_observations = pd.DataFrame(
            {"time": times, "event": events},
            index=data.index,
        )
        covariates = data[covariate_columns].copy()
        cox = _cox_regression(cox_observations, covariates)

    return {
        "time_column": time_column,
        "event_column": event_column,
        "group_column": group_column,
        "n": int(len(observations)),
        "events": int(observations["event"].sum()),
        "censored": int((observations["event"] == 0).sum()),
        "km_curves": curves,
        "logrank": logrank,
        "cox": cox,
        "note": "事件狀態採 1=事件發生／死亡、0=設限。Cox 模型使用 Efron ties；比例風險假設需另行檢查。",
    }


def median_split_survival_analysis(
    data: pd.DataFrame,
    marker_column: str,
    time_column: str,
    event_column: str,
) -> dict:
    if marker_column not in data.columns:
        raise ValueError("表現量欄位不存在於資料中。")
    if not pd.api.types.is_numeric_dtype(data[marker_column]):
        raise ValueError("表現量欄位必須是數值欄位。")

    marker = pd.to_numeric(data[marker_column], errors="coerce")
    if not np.isfinite(marker.dropna().to_numpy(dtype=float)).all():
        raise ValueError("表現量欄位不得包含無限值。")
    median = float(marker.median())
    if not math.isfinite(median):
        raise ValueError("表現量欄位沒有可用的數值。")

    group_column = f"{marker_column} 中位數分群"
    low_label = "低表現組"
    high_label = "高表現組"
    analysis_data = data[[time_column, event_column]].copy()
    analysis_data[marker_column] = marker
    analysis_data = analysis_data.dropna(subset=[time_column, event_column, marker_column])
    analysis_data[group_column] = pd.Categorical(
        np.where(analysis_data[marker_column] <= median, low_label, high_label),
        categories=[low_label, high_label],
        ordered=True,
    )
    group_counts = analysis_data[group_column].value_counts(sort=False)
    if len(group_counts) != 2 or (group_counts == 0).any():
        raise ValueError("表現量無法分成兩個有效組別，請檢查數值分布。")

    result = survival_analysis_test(
        analysis_data,
        time_column,
        event_column,
        group_column,
        [group_column],
    )
    group_summary = []
    event_values = pd.to_numeric(analysis_data[event_column], errors="coerce")
    for label in (low_label, high_label):
        group_mask = analysis_data[group_column] == label
        subset = analysis_data[group_mask]
        curve = next(item for item in result["km_curves"] if item["group"] == label)
        median_survival = next(
            (point["時間"] for point in curve["curve"] if point["存活率"] <= 0.5),
            None,
        )
        group_summary.append(
            {
                "表現量組別": label,
                "樣本數": int(len(subset)),
                "死亡事件數": int((event_values[group_mask] == 1).sum()),
                "設限數": int((event_values[group_mask] == 0).sum()),
                "KM 中位 OS（時間單位同原欄位）": median_survival,
            }
        )
    for coefficient in result["cox"]["coefficients"]:
        coefficient["共變數"] = f"高表現 vs 低表現（參考組）"
    result["median_split"] = {
        "marker_column": marker_column,
        "median": median,
        "low_group": low_label,
        "high_group": high_label,
        "low_n": int(group_counts.iloc[0]),
        "high_n": int(group_counts.iloc[1]),
        "n_with_marker": int(marker.notna().sum()),
        "n_excluded": int(len(data) - len(analysis_data)),
        "tie_rule": "低表現 ≤ 中位數；高表現 > 中位數",
        "ties_at_median": int((marker == median).sum()),
        "group_summary": group_summary,
    }
    return result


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

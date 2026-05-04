import argparse
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

import numpy as np
import pandas as pd


FIELD_ALIASES: Dict[str, List[str]] = {
    "product_name": ["产品名称", "基金名称", "名称", "产品", "基金"],
    "manager": ["管理人", "基金管理人", "投顾", "管理机构"],
    "strategy": ["策略类型", "策略", "投资策略"],
    "return_1y": ["近一年收益", "近1年收益", "一年收益", "近12月收益", "近一年回报", "近1年回报"],
    "max_drawdown": ["最大回撤", "回撤", "近一年最大回撤"],
    "sharpe": ["夏普比率", "夏普", "Sharpe", "夏普值"],
    "inception_date": ["成立时间", "成立日期", "成立日"],
    "aum": ["规模", "管理规模", "产品规模", "资产规模", "AUM"],
}


@dataclass
class ScoreWeights:
    ret: float = 0.4
    drawdown: float = 0.25
    sharpe: float = 0.25
    age: float = 0.10


def normalize_col_name(name: str) -> str:
    return str(name).strip().lower().replace(" ", "")


def detect_columns(df: pd.DataFrame) -> Dict[str, Optional[str]]:
    col_map = {normalize_col_name(c): c for c in df.columns}
    detected: Dict[str, Optional[str]] = {}

    for field, aliases in FIELD_ALIASES.items():
        detected[field] = None
        for alias in aliases:
            key = normalize_col_name(alias)
            if key in col_map:
                detected[field] = col_map[key]
                break

    return detected


def to_numeric(series: pd.Series) -> pd.Series:
    s = series.astype(str).str.replace(",", "", regex=False).str.replace("%", "", regex=False)
    out = pd.to_numeric(s, errors="coerce")

    # 如果原数据是百分号，例如 12.5% -> 12.5，这里转换到 0.125
    has_percent = series.astype(str).str.contains("%", regex=False, na=False)
    out = out.where(~has_percent, out / 100.0)

    # 若绝对值大于 2，且未带百分号，可能是 12.5 代表 12.5%
    out = out.where(out.abs() <= 2, out / 100.0)
    return out


def parse_date(series: pd.Series) -> pd.Series:
    return pd.to_datetime(series, errors="coerce")


def min_max_scale(series: pd.Series, reverse: bool = False) -> pd.Series:
    s = series.copy()
    if s.notna().sum() == 0:
        return pd.Series(np.nan, index=series.index)

    min_v, max_v = s.min(skipna=True), s.max(skipna=True)
    if pd.isna(min_v) or pd.isna(max_v) or min_v == max_v:
        score = pd.Series(0.5, index=series.index)
    else:
        score = (s - min_v) / (max_v - min_v)

    if reverse:
        score = 1 - score
    return score.clip(lower=0, upper=1)


def age_penalty(inception_dates: pd.Series, ref_date: pd.Timestamp) -> pd.Series:
    age_days = (ref_date - inception_dates).dt.days
    age_years = age_days / 365.25

    # >=3年满分，1-3年线性，<1年大幅惩罚
    score = pd.Series(0.0, index=inception_dates.index)
    score = score.where(age_years.isna(), 0.0)
    score = score.mask(age_years >= 3, 1.0)
    between = (age_years >= 1) & (age_years < 3)
    score = score.mask(between, (age_years - 1) / 2)
    young = age_years < 1
    score = score.mask(young, age_years * 0.3)
    return score.fillna(0.3)


def compute_score(df: pd.DataFrame, col: Dict[str, Optional[str]], weights: ScoreWeights) -> pd.DataFrame:
    work = df.copy()
    work["_ret"] = to_numeric(work[col["return_1y"]]) if col["return_1y"] else np.nan
    work["_dd"] = to_numeric(work[col["max_drawdown"]]).abs() if col["max_drawdown"] else np.nan
    work["_sharpe"] = to_numeric(work[col["sharpe"]]) if col["sharpe"] else np.nan
    work["_inception"] = parse_date(work[col["inception_date"]]) if col["inception_date"] else pd.NaT

    ret_score = min_max_scale(work["_ret"], reverse=False)
    dd_score = min_max_scale(work["_dd"], reverse=True)
    sharpe_score = min_max_scale(work["_sharpe"], reverse=False)
    age_score = age_penalty(work["_inception"], pd.Timestamp.today())

    weighted = (
        ret_score * weights.ret
        + dd_score * weights.drawdown
        + sharpe_score * weights.sharpe
        + age_score * weights.age
    )

    work["score_return"] = ret_score
    work["score_drawdown"] = dd_score
    work["score_sharpe"] = sharpe_score
    work["score_age"] = age_score
    work["score_total"] = weighted.round(6)

    return work


def filter_macro_strategy(df: pd.DataFrame, strategy_col: Optional[str]) -> pd.DataFrame:
    if strategy_col is None:
        return df.iloc[0:0].copy()
    mask = df[strategy_col].astype(str).str.contains("量化宏观|宏观", regex=True, na=False)
    return df[mask].copy()


def build_notes(detected: Dict[str, Optional[str]], weights: ScoreWeights) -> pd.DataFrame:
    rows = [
        ["字段识别结果", ""],
    ]
    for k, v in detected.items():
        rows.append([k, v if v else "未识别"])

    rows += [
        ["", ""],
        ["评分公式", "总分=收益得分*0.40 + 回撤得分*0.25 + 夏普得分*0.25 + 存续期得分*0.10"],
        ["收益得分", "近一年收益做 Min-Max 归一化，越高越好"],
        ["回撤得分", "最大回撤（取绝对值）做 Min-Max 反向归一化，越低越好"],
        ["夏普得分", "夏普比率做 Min-Max 归一化，越高越好"],
        ["存续期得分", "成立>=3年得1分，1-3年线性，<1年显著降权"],
        ["策略筛选条件", "策略类型包含“量化宏观”或“宏观”"],
    ]

    return pd.DataFrame(rows, columns=["说明项", "内容"])


def run(input_path: str, output_path: str) -> Tuple[int, Dict[str, Optional[str]]]:
    raw = pd.read_excel(input_path)
    detected = detect_columns(raw)

    scored = compute_score(raw, detected, ScoreWeights())
    filtered = filter_macro_strategy(scored, detected["strategy"])
    top5 = filtered.sort_values("score_total", ascending=False).head(5)

    notes = build_notes(detected, ScoreWeights())

    with pd.ExcelWriter(output_path, engine="openpyxl") as writer:
        raw.to_excel(writer, sheet_name="原始数据", index=False)
        filtered.to_excel(writer, sheet_name="筛选后数据", index=False)
        top5.to_excel(writer, sheet_name="前五产品", index=False)
        notes.to_excel(writer, sheet_name="评分说明", index=False)

    return len(top5), detected


def main() -> None:
    parser = argparse.ArgumentParser(description="私募产品筛选工具（Excel版）")
    parser.add_argument("--input", required=True, help="输入 Excel 文件路径")
    parser.add_argument("--output", default="output/screened_products.xlsx", help="输出 Excel 文件路径")
    args = parser.parse_args()

    top_count, detected = run(args.input, args.output)
    print(f"处理完成，Top 产品数：{top_count}")
    print("字段识别：")
    for k, v in detected.items():
        print(f"  - {k}: {v if v else '未识别'}")
    print(f"输出文件：{args.output}")


if __name__ == "__main__":
    main()

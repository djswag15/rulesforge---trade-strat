from __future__ import annotations

from pathlib import Path
import json

import duckdb
import numpy as np
import pandas as pd


ROOT = Path(__file__).resolve().parents[1]
ORIGINAL = ROOT / "results" / "E001-L-PROVISIONAL"
STAGED = ROOT / "sp500-data" / "data" / "snapshots" / "snapshot-2026-11" / "e001-l-provisional-1996-2024"
OUT = Path(__file__).resolve().parent
START = "1996-01-01"
END = "2024-12-31"
POSITION_LIMIT = 0.05
GROSS_LIMIT = 1.0


def qpath(path: Path) -> str:
    return path.as_posix().replace("'", "''")


def holdings_from_snapshots() -> pd.DataFrame:
    snapshots = pd.read_csv(ORIGINAL / "holdings.csv", parse_dates=["date"])
    rows = []
    for row in snapshots.itertuples(index=False):
        value = row.holdings
        if not isinstance(value, str):
            continue
        for token in value.split():
            ticker, weight = token.rsplit(":", 1)
            rows.append((row.date.date(), ticker, float(weight)))
    holdings = pd.DataFrame(rows, columns=["date", "ticker", "weight"])
    if holdings.empty:
        raise ValueError("No positions parsed from original daily holdings snapshots")
    holdings.to_csv(OUT / "daily_positions_from_holdings.csv", index=False)
    return holdings


def _missing_price_counts(holdings: pd.DataFrame) -> pd.DataFrame:
    con = duckdb.connect()
    pairs = holdings[["date", "ticker"]].assign(
        date=lambda frame: pd.to_datetime(frame.date)
    ).drop_duplicates()
    con.register("held_pairs", pairs)
    return con.execute(f"""
        SELECT h.date::DATE AS date, count(*) AS missing_price_positions
        FROM held_pairs h
        LEFT JOIN read_parquet('{qpath(STAGED / 'prices.parquet')}') p
          ON p.date::DATE = h.date::DATE AND p.ticker = h.ticker
        WHERE p.adj_close IS NULL
        GROUP BY h.date::DATE
    """).fetchdf()


def calculate_exposure(holdings: pd.DataFrame) -> pd.DataFrame:
    original_equity = pd.read_csv(ORIGINAL / "equity.csv", parse_dates=["date"])
    original_equity["date"] = original_equity.date.dt.date
    grouped = holdings.groupby("date", sort=True)
    exposure = grouped.apply(
        lambda rows: pd.Series({
            "gross_exposure": rows.weight.abs().sum(),
            "net_exposure": rows.weight.sum(),
            "long_exposure": rows.loc[rows.weight > 0, "weight"].sum(),
            "short_exposure": -rows.loc[rows.weight < 0, "weight"].sum(),
            "active_positions": int((rows.weight.abs() > 1e-10).sum()),
            "max_position_weight": rows.weight.abs().max(),
        }), include_groups=False
    ).reset_index()
    daily = original_equity.merge(exposure, on="date", how="left", validate="one_to_one")
    for column in (
        "gross_exposure", "net_exposure", "long_exposure", "short_exposure",
        "active_positions", "max_position_weight",
    ):
        daily[column] = daily[column].fillna(0)
    daily["cash_pct"] = daily.cash / daily.strategy
    daily["average_position_weight"] = (
        daily.gross_exposure / daily.active_positions.replace(0, np.nan)
    ).fillna(0)

    missing = _missing_price_counts(holdings)
    missing["date"] = pd.to_datetime(missing.date).dt.date
    daily = daily.merge(missing, on="date", how="left", validate="one_to_one")
    daily["missing_price_positions"] = daily.missing_price_positions.fillna(0).astype(int)
    daily["incomplete_price_coverage"] = daily.missing_price_positions > 0
    daily["daily_return"] = daily.strategy.pct_change().fillna(0)
    daily["realized_volatility_21d"] = (
        daily.daily_return.rolling(21, min_periods=5).std(ddof=0) * np.sqrt(252)
    )

    trades = pd.read_csv(ORIGINAL / "trade_ledger.csv", parse_dates=["execution_date"])
    trades["date"] = trades.execution_date.dt.date
    daily["turnover_notional"] = daily.date.map(trades.groupby("date").notional.sum()).fillna(0)
    daily["turnover"] = daily.turnover_notional / daily.strategy.shift(1).fillna(daily.strategy.iloc[0])
    daily["transaction_cost"] = daily.date.map(
        trades.groupby("date").total_execution_cost.sum()
    ).fillna(0)
    daily["gross_exposure_violation"] = daily.gross_exposure > GROSS_LIMIT + 1e-6
    daily["position_limit_violation"] = daily.max_position_weight > POSITION_LIMIT + 1e-4
    daily["any_exposure_violation"] = daily.gross_exposure_violation | daily.position_limit_violation
    daily.to_csv(OUT / "daily_exposure.csv", index=False)
    return daily


def exposure_summary(daily: pd.DataFrame) -> dict:
    summary = {
        "days": int(len(daily)),
        "average_gross_exposure": float(daily.gross_exposure.mean()),
        "maximum_gross_exposure": float(daily.gross_exposure.max()),
        "average_net_exposure": float(daily.net_exposure.mean()),
        "maximum_individual_position_weight": float(daily.max_position_weight.max()),
        "average_holdings": float(daily.active_positions.mean()),
        "maximum_holdings": int(daily.active_positions.max()),
        "average_cash_percentage": float(daily.cash_pct.mean()),
        "percentage_days_gross_limit_violation": float(daily.gross_exposure_violation.mean() * 100),
        "percentage_days_position_limit_violation": float(daily.position_limit_violation.mean() * 100),
        "percentage_days_any_exposure_violation": float(daily.any_exposure_violation.mean() * 100),
        "percentage_days_with_incomplete_price_coverage": float(daily.incomplete_price_coverage.mean() * 100),
        "days_with_incomplete_price_coverage": int(daily.incomplete_price_coverage.sum()),
        "maximum_incomplete_positions_in_a_day": int(daily.missing_price_positions.max()),
        "average_annualized_21d_realized_volatility": float(daily.realized_volatility_21d.mean()),
        "average_daily_turnover": float(daily.turnover.mean()),
        "annualized_turnover_252d": float(daily.turnover.mean() * 252),
        "total_execution_cost": float(daily.transaction_cost.sum()),
        "sector_concentration": None,
        "sector_concentration_limitation": "No point-in-time sector classifications are present in the pinned release; sector concentration is not estimable from the released assets.",
        "exposure_precision": "Daily holdings strings contain weights rounded to four decimal places; exposure aggregates are approximate by that rounding precision.",
        "exposure_policy": {
            "target_long_exposure": 1.0,
            "nominal_max_position_weight": POSITION_LIMIT,
            "position_cap_is_hard_or_target": "target only in the executed implementation; end-of-day weights can drift",
        },
        "trade_quantity_reconstruction": "Not used for exposure: qbt logs sell shares computed from close-marked notional divided by open fill price, then drops a position on zero target. The recorded sell quantity therefore does not reliably equal the removed holding quantity.",
    }
    (OUT / "phase2_exposure_summary.json").write_text(
        json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    return summary


def main() -> None:
    holdings = holdings_from_snapshots()
    daily = calculate_exposure(holdings)
    summary = exposure_summary(daily)
    lines = [
        "# Phase 2: Portfolio Exposure Audit",
        "",
        "Exposure uses the preserved daily holdings snapshots, with per-name weights rounded to four decimals. Cash and NAV come from the original daily equity file. The original experiment was not changed.",
        "",
        f"- Average gross exposure: {summary['average_gross_exposure']:.2%}; maximum: {summary['maximum_gross_exposure']:.2%}.",
        f"- Average net exposure: {summary['average_net_exposure']:.2%}.",
        f"- Average holdings: {summary['average_holdings']:.2f}; maximum: {summary['maximum_holdings']}.",
        f"- Maximum individual position weight: {summary['maximum_individual_position_weight']:.2%}.",
        f"- Mean cash allocation: {summary['average_cash_percentage']:.2%}.",
        f"- Days above gross exposure 100%: {summary['percentage_days_gross_limit_violation']:.2f}%.",
        f"- Days with an end-of-day position above the nominal 5% target: {summary['percentage_days_position_limit_violation']:.2f}%.",
        f"- Days with any held position lacking a same-day adjusted-price row: {summary['percentage_days_with_incomplete_price_coverage']:.2f}% ({summary['days_with_incomplete_price_coverage']} days). The engine carries its prior mark on such dates.",
        f"- Turnover from logged notionals: {summary['annualized_turnover_252d']:.2f}x NAV/year under the diagnostic one-way convention.",
        f"- Slippage/commission diagnostic cost field total: ${summary['total_execution_cost']:,.2f}.",
        "- Sector concentration is not estimable: the pinned release has no point-in-time sector-classification asset.",
        "- Quantity-based exposure was rejected: qbt logs sells as close-marked dollar reductions divided by open fill price, then drops a zero-target position. That can leave a logged share delta different from the quantity actually removed.",
        "",
        "## Interpretation",
        "The holdings snapshots show whether daily NAV was leveraged and how many names were active. The 5% figure is a target, not a hard post-fill cap; daily drift above 5% is reported rather than corrected. Precision is limited by the four-decimal snapshot strings.",
        "",
        "See `daily_exposure.csv` for every date and `daily_positions_from_holdings.csv` for daily ticker weights. `phase2_exposure_summary.json` contains machine-readable aggregates.",
    ]
    (OUT / "PORTFOLIO_EXPOSURE.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
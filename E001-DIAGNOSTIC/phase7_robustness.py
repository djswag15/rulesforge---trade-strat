from __future__ import annotations

from pathlib import Path
import json

import numpy as np
import pandas as pd


ROOT = Path(__file__).resolve().parents[1]
ORIGINAL = ROOT / "results" / "E001-L-PROVISIONAL"
OUT = Path(__file__).resolve().parent
COST_SCENARIOS_BPS = (0, 2, 5, 10, 20, 40)
BASE_SLIPPAGE_BPS = 5


def metrics(nav: pd.Series, benchmark: pd.Series) -> dict:
    aligned = pd.concat([nav.rename("strategy_nav"), benchmark.rename("spy_nav")], axis=1).dropna()
    non_positive = aligned.loc[aligned.strategy_nav <= 0]
    if not non_positive.empty:
        return {
            "aligned_sessions": int(len(aligned)),
            "start": aligned.index[0].date().isoformat(),
            "end": aligned.index[-1].date().isoformat(),
            "path_status": "INVALID_STATIC_OVERLAY_NAV_NON_POSITIVE",
            "non_positive_nav_days": int(len(non_positive)),
            "first_non_positive_nav_date": non_positive.index[0].date().isoformat(),
            "minimum_nav": float(aligned.strategy_nav.min()),
            "cagr": None,
            "annualized_volatility": None,
            "sharpe": None,
            "sortino": None,
            "maximum_drawdown": None,
            "calmar": None,
            "beta_vs_spy": None,
            "annualized_alpha_arithmetic": None,
            "tracking_error": None,
            "information_ratio_arithmetic": None,
            "excess_cagr_vs_spy": None,
            "total_return": float(aligned.strategy_nav.iloc[-1]/aligned.strategy_nav.iloc[0]-1),
            "benchmark_comparison": "Standard return/risk ratios suppressed because static overlay NAV becomes non-positive; a full path-dependent rerun is required.",
        }
    strategy_returns = aligned.strategy_nav.pct_change().dropna()
    spy_returns = aligned.spy_nav.pct_change().dropna()
    returns = pd.concat([strategy_returns.rename("strategy"), spy_returns.rename("spy")], axis=1).dropna()
    elapsed_years = (aligned.index[-1] - aligned.index[0]).days / 365.25
    cagr = (aligned.strategy_nav.iloc[-1] / aligned.strategy_nav.iloc[0]) ** (1 / elapsed_years) - 1
    volatility = float(returns.strategy.std(ddof=1) * np.sqrt(252))
    spy_volatility = float(returns.spy.std(ddof=1) * np.sqrt(252))
    downside = returns.loc[returns.strategy < 0, "strategy"]
    sortino_denominator = float(downside.std(ddof=1) * np.sqrt(252)) if len(downside) > 1 else np.nan
    spy_downside = returns.loc[returns.spy < 0, "spy"]
    spy_sortino_denominator = float(spy_downside.std(ddof=1) * np.sqrt(252)) if len(spy_downside) > 1 else np.nan
    variance = float(returns.spy.var(ddof=1))
    beta = float(returns.cov().loc["strategy", "spy"] / variance) if variance > 0 else np.nan
    alpha = float((returns.strategy.mean() - beta * returns.spy.mean()) * 252) if np.isfinite(beta) else np.nan
    active = returns.strategy - returns.spy
    tracking_error = float(active.std(ddof=1) * np.sqrt(252))
    active_mean = float(active.mean() * 252)
    strategy_drawdown = aligned.strategy_nav / aligned.strategy_nav.cummax() - 1
    spy_drawdown = aligned.spy_nav / aligned.spy_nav.cummax() - 1
    strategy_total = float(aligned.strategy_nav.iloc[-1] / aligned.strategy_nav.iloc[0] - 1)
    spy_cagr = float((aligned.spy_nav.iloc[-1] / aligned.spy_nav.iloc[0]) ** (1 / elapsed_years) - 1)
    return {
        "aligned_sessions": int(len(aligned)),
        "start": aligned.index[0].date().isoformat(),
        "end": aligned.index[-1].date().isoformat(),
        "cagr": float(cagr),
        "annualized_volatility": volatility,
        "sharpe": float(returns.strategy.mean() * 252 / volatility) if volatility else None,
        "sortino": float(returns.strategy.mean() * 252 / sortino_denominator) if sortino_denominator and np.isfinite(sortino_denominator) else None,
        "maximum_drawdown": float(strategy_drawdown.min()),
        "calmar": float(cagr / abs(strategy_drawdown.min())) if strategy_drawdown.min() else None,
        "beta_vs_spy": beta,
        "annualized_alpha_arithmetic": alpha,
        "tracking_error": tracking_error,
        "information_ratio_arithmetic": active_mean / tracking_error if tracking_error else None,
        "excess_cagr_vs_spy": float(cagr - spy_cagr),
        "total_return": strategy_total,
        "spy_cagr": spy_cagr,
        "spy_annualized_volatility": spy_volatility,
        "spy_sharpe": float(returns.spy.mean() * 252 / spy_volatility) if spy_volatility else None,
        "spy_sortino": float(returns.spy.mean() * 252 / spy_sortino_denominator)
        if spy_sortino_denominator and np.isfinite(spy_sortino_denominator) else None,
        "spy_maximum_drawdown": float(spy_drawdown.min()),
        "win_rate_daily": float((returns.strategy > 0).mean()),
        "method": "independently recomputed from exactly aligned daily NAV series; arithmetic alpha and information ratio conventions stated",
    }


def main() -> None:
    daily = pd.read_csv(ORIGINAL / "daily_returns.csv", parse_dates=["date"]).set_index("date").sort_index()
    daily.index = pd.DatetimeIndex(daily.index)
    portfolio_nav = daily.portfolio_nav
    spy_nav = daily.spy_nav
    base_metrics = metrics(portfolio_nav, spy_nav)

    trades = pd.read_csv(ORIGINAL / "trade_ledger.csv", parse_dates=["execution_date"])
    trades = trades.loc[trades.side.isin(["BUY", "SELL"])].copy()
    trades["date"] = trades.execution_date.dt.normalize()
    daily_slippage = trades.groupby("date").slippage_cost.sum()
    base_daily = daily.reset_index().rename(columns={"index": "date"})
    base_daily["date"] = pd.to_datetime(base_daily.date)
    base_daily["base_recorded_slippage"] = base_daily.date.map(daily_slippage).fillna(0)
    base_daily.to_csv(OUT / "performance_benchmark_aligned_daily.csv", index=False)

    sensitivity_rows = []
    cost_navs = {}
    for scenario_bps in COST_SCENARIOS_BPS:
        delta_cost = daily_slippage * ((scenario_bps - BASE_SLIPPAGE_BPS) / BASE_SLIPPAGE_BPS)
        cumulative_adjustment = delta_cost.reindex(daily.index, fill_value=0).cumsum()
        adjusted_nav = portfolio_nav - cumulative_adjustment
        result = metrics(adjusted_nav, spy_nav)
        result.update({
            "cost_scenario_bps_per_open_fill": scenario_bps,
            "base_embedded_slippage_bps": BASE_SLIPPAGE_BPS,
            "static_incremental_cost_overlay": True,
            "incremental_cost_dollars_uncompounded": float(delta_cost.sum()),
            "caveat": "Not a full execution rerun: quantities, target weights, cash constraints, and subsequent trades remain those from the original 5 bps run. Missing open prices are never given synthetic fills; scenarios reprice only existing logged open fills.",
        })
        sensitivity_rows.append(result)
        cost_navs[scenario_bps] = adjusted_nav
    sensitivity = pd.DataFrame(sensitivity_rows)
    sensitivity.to_csv(OUT / "cost_sensitivity_static_overlay.csv", index=False)
    pd.DataFrame(cost_navs, index=daily.index).rename_axis("date").to_csv(OUT / "cost_sensitivity_nav_static_overlay.csv")

    monthly = pd.DataFrame({"portfolio_nav": portfolio_nav, "spy_nav": spy_nav}).resample("ME").last()
    monthly_returns = monthly.pct_change().dropna()
    monthly_returns["excess_return"] = monthly_returns.portfolio_nav - monthly_returns.spy_nav
    monthly_returns.to_csv(OUT / "monthly_returns_aligned.csv")
    annual = pd.DataFrame({"portfolio_nav": portfolio_nav, "spy_nav": spy_nav}).resample("YE").last()
    annual_returns = annual.pct_change().dropna()
    annual_returns["excess_return"] = annual_returns.portfolio_nav - annual_returns.spy_nav
    annual_returns.to_csv(OUT / "annual_returns_aligned.csv")

    round_trips = pd.read_csv(ORIGINAL / "round_trips.csv")
    winning = round_trips.loc[round_trips.pnl > 0, "pnl"]
    losing = round_trips.loc[round_trips.pnl < 0, "pnl"]
    gross_profit = float(winning.sum())
    gross_loss = float(-losing.sum())
    trade_diagnostics = {
        "reported_round_trip_win_rate_unverified": float((round_trips.pnl > 0).mean()),
        "reported_round_trip_profit_factor_unverified": gross_profit / gross_loss if gross_loss else None,
        "round_trip_statistics_reliability": "unverified; phase 4 found zero-target sell quantity inconsistencies and failed daily share-ledger NAV reconciliation",
        "reported_average_holding_days_unverified": float(round_trips.days.mean()),
        "reported_median_holding_days_unverified": float(round_trips.days.median()),
    }
    report = {
        "method": "Independent metrics from original daily NAV and SPY, exact date alignment; no parameter or signal changes.",
        "base_run": base_metrics,
        "reported_trade_metrics_unverified": trade_diagnostics,
        "cost_sensitivity": {
            "scenarios_bps": list(COST_SCENARIOS_BPS),
            "baseline_actual_slippage_bps": BASE_SLIPPAGE_BPS,
            "mode": "static incremental cash-cost overlay on existing executed fills; not a full resimulation",
            "missing_prices": "No fills are added for missing opens; only successfully logged BUY/SELL fills are cost-adjusted.",
        },
    }
    (OUT / "phase7_robustness_summary.json").write_text(
        json.dumps(report, indent=2, sort_keys=True, default=str) + "\n", encoding="utf-8"
    )
    lines = [
        "# Phase 7: Performance Robustness",
        "",
        "Metrics below were independently calculated from the original NAV series and SPY on exactly aligned dates. Daily convention is 252 sessions/year; alpha and information ratio use arithmetic daily means. This does not validate the underlying NAV accounting, which fails share-ledger reconciliation in Phase 4.",
        "",
        f"- Aligned sample: {base_metrics['aligned_sessions']} sessions, {base_metrics['start']} through {base_metrics['end']}.",
        f"- CAGR: {base_metrics['cagr']:.2%} vs SPY {base_metrics['spy_cagr']:.2%}; excess CAGR {base_metrics['excess_cagr_vs_spy']:.2%}.",
        f"- Annualized volatility: {base_metrics['annualized_volatility']:.2%} vs SPY {base_metrics['spy_annualized_volatility']:.2%}.",
        f"- Sharpe: {base_metrics['sharpe']:.3f} vs SPY {base_metrics['spy_sharpe']:.3f}; Sortino {base_metrics['sortino']:.3f} vs SPY {base_metrics['spy_sortino']:.3f}.",
        f"- Maximum drawdown: {base_metrics['maximum_drawdown']:.2%} vs SPY {base_metrics['spy_maximum_drawdown']:.2%}; Calmar {base_metrics['calmar']:.3f}.",
        f"- Beta {base_metrics['beta_vs_spy']:.3f}; arithmetic annualized alpha {base_metrics['annualized_alpha_arithmetic']:.2%}; tracking error {base_metrics['tracking_error']:.2%}; arithmetic information ratio {base_metrics['information_ratio_arithmetic']:.3f}.",
        "",
        "## Static Slippage Scenarios",
        "",
        "| Slippage bps | CAGR | Max drawdown | Total execution cost overlay |",
        "|---:|---:|---:|---:|",
    ]
    for row in sensitivity.itertuples(index=False):
        cagr_text = f"{row.cagr:.2%}" if pd.notna(row.cagr) else "undefined (NAV <= 0)"
        drawdown_text = f"{row.maximum_drawdown:.2%}" if pd.notna(row.maximum_drawdown) else "undefined (NAV <= 0)"
        lines.append(
            f"| {row.cost_scenario_bps_per_open_fill} | {cagr_text} | {drawdown_text} | ${row.incremental_cost_dollars_uncompounded:,.2f} incremental vs 5 bps |"
        )
    lines.extend([
        "",
        "Cost scenarios are static incremental-cost overlays on the original successful fills. They do not recompute quantities, cash constraints, target sizing, or future trades and are not a full backtest rerun. Missing open-price rows receive no fabricated fills. Thus this table is directional cost sensitivity only.",
        "",
        "## Trade metrics caveat",
        "The existing round-trip file reports win rate/profit factor, but these remain unverified due the phase-four sell-quantity and NAV reconciliation failure. Exact realized and unrealized P&L require an engine rerun that records actual quantity changes and lot basis; the original experiment is preserved.",
        "",
        "Artifacts: benchmark-aligned daily/monthly/annual returns, static cost-scenario NAV series, scenario table, and `phase7_robustness_summary.json`.",
    ])
    (OUT / "PERFORMANCE_ROBUSTNESS.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(sensitivity[["cost_scenario_bps_per_open_fill","cagr","maximum_drawdown","incremental_cost_dollars_uncompounded"]].to_string(index=False))


if __name__ == "__main__":
    main()
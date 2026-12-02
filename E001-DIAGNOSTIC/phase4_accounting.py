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
INITIAL_NAV = 10_000.0


def qpath(path: Path) -> str:
    return path.as_posix().replace("'", "''")


def audit_sell_quantities(holdings: pd.DataFrame, fills: pd.DataFrame) -> pd.DataFrame:
    exits = fills.loc[
        (fills.side == "SELL") & (fills.weight_after == 0),
        ["date", "signal_date", "ticker", "order_quantity", "notional"],
    ].copy()
    exits["signal_date"] = pd.to_datetime(exits.signal_date).dt.date
    holdings_copy = holdings.copy()
    holdings_copy["date"] = pd.to_datetime(holdings_copy.date).dt.date
    exits = exits.merge(
        holdings_copy[["date", "ticker", "weight"]].rename(columns={"date": "prior_date", "weight": "prior_weight"}),
        left_on=["signal_date", "ticker"],
        right_on=["prior_date", "ticker"],
        how="left",
        validate="many_to_one",
    )
    equity = pd.read_csv(ORIGINAL / "equity.csv", parse_dates=["date"])
    equity["date"] = equity.date.dt.date
    exits = exits.merge(
        equity[["date", "strategy"]].rename(columns={"date": "prior_date", "strategy": "prior_nav"}),
        on="prior_date",
        how="left",
        validate="many_to_one",
    )
    con = duckdb.connect()
    con.register("exit_keys", exits[["date", "ticker", "signal_date"]].assign(
        signal_date=lambda frame: pd.to_datetime(frame.signal_date)
    ))
    prices = qpath(STAGED / "prices.parquet")
    prices_at_signal = con.execute(f"""
        SELECT e.date::DATE AS execution_date, e.ticker, p.adj_close AS signal_adj_close
        FROM exit_keys e
        LEFT JOIN read_parquet('{prices}') p
          ON p.date::DATE = e.signal_date::DATE AND p.ticker = e.ticker
    """).fetchdf()
    prices_at_signal["execution_date"] = pd.to_datetime(prices_at_signal.execution_date).dt.date
    exits["date"] = pd.to_datetime(exits.date).dt.date
    exits = exits.merge(prices_at_signal, left_on=["date", "ticker"],
                        right_on=["execution_date", "ticker"], how="left", validate="one_to_one")
    exits["estimated_pre_sale_shares"] = exits.prior_weight * exits.prior_nav / exits.signal_adj_close
    exits["logged_sell_shares_abs"] = exits.order_quantity.abs()
    exits["share_quantity_error"] = exits.logged_sell_shares_abs - exits.estimated_pre_sale_shares
    exits["absolute_share_error_pct"] = (
        exits.share_quantity_error.abs() / exits.estimated_pre_sale_shares.abs()
    )
    exits["assessment"] = np.where(
        exits.absolute_share_error_pct > 0.01,
        "logged share delta differs from estimated pre-sale shares by >1%; exact realized P&L unsupported",
        "within holdings-snapshot precision; not an exact lot audit",
    )
    exits.to_csv(OUT / "sell_quantity_audit.csv", index=False)
    return exits


def cash_and_share_reconciliation() -> tuple[pd.DataFrame, dict]:
    con = duckdb.connect()
    prices = qpath(STAGED / "prices.parquet")
    fills = qpath(ORIGINAL / "trade_ledger.csv")
    equity = qpath(ORIGINAL / "equity.csv")
    positions_path = qpath(OUT / "daily_positions_from_holdings.csv")
    query = f"""
        WITH calendar AS (
            SELECT date::DATE AS date FROM read_csv_auto('{equity}', header=true)
        ),
        tickers AS (
            SELECT DISTINCT ticker FROM read_csv_auto('{fills}', header=true)
        ),
        events AS (
            SELECT execution_date::DATE AS date, ticker,
                   sum(order_quantity) AS share_delta,
                   sum(CASE WHEN side='BUY' THEN -notional-commission
                            WHEN side IN ('SELL','DELIST') THEN notional-commission
                            ELSE 0 END) AS cash_delta
            FROM read_csv_auto('{fills}', header=true)
            GROUP BY execution_date::DATE, ticker
        ),
        daily_events AS (
            SELECT date, sum(cash_delta) AS cash_delta FROM events GROUP BY date
        ),
        cash_state AS (
            SELECT c.date,
                   {INITIAL_NAV} + sum(coalesce(d.cash_delta,0)) OVER (ORDER BY c.date
                       ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW) AS ledger_cash
            FROM calendar c LEFT JOIN daily_events d ON d.date=c.date
        ),
        price_grid AS (
            SELECT c.date, t.ticker, p.adj_close
            FROM calendar c CROSS JOIN tickers t
            LEFT JOIN read_parquet('{prices}') p
              ON p.date::DATE=c.date AND p.ticker=t.ticker
        ),
        marked AS (
            SELECT date,ticker,adj_close,
                   last_value(adj_close IGNORE NULLS) OVER (PARTITION BY ticker ORDER BY date
                       ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW) AS carried_mark
            FROM price_grid
        ),
        positions AS (
            SELECT m.date,m.ticker,m.carried_mark,
                   sum(coalesce(e.share_delta,0)) OVER (PARTITION BY m.ticker ORDER BY m.date
                       ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW) AS logged_cumulative_shares
            FROM marked m LEFT JOIN events e ON e.date=m.date AND e.ticker=m.ticker
        ),
        ledger_mark AS (
            SELECT date,
                   sum(logged_cumulative_shares*carried_mark) AS ledger_share_market_value,
                   count(*) FILTER (WHERE abs(logged_cumulative_shares)>1e-8) AS logged_open_tickers
            FROM positions GROUP BY date
        ),
        reported AS (
            SELECT date::DATE AS date,strategy AS reported_nav,cash AS reported_cash
            FROM read_csv_auto('{equity}',header=true)
        ),
        snapshot_weights AS (
            SELECT date::DATE AS date,sum(abs(weight)) AS gross_weight,
                   sum(weight) AS net_weight,count(*) AS snapshot_positions
            FROM read_csv_auto('{positions_path}',header=true) GROUP BY date::DATE
        )
        SELECT r.date,r.reported_nav,r.reported_cash,c.ledger_cash,
               c.ledger_cash-r.reported_cash AS cash_discrepancy,
               l.ledger_share_market_value,
               c.ledger_cash+l.ledger_share_market_value AS ledger_rebuilt_nav,
               c.ledger_cash+l.ledger_share_market_value-r.reported_nav AS ledger_nav_discrepancy,
               l.logged_open_tickers,
               coalesce(w.gross_weight,0) AS rounded_holdings_gross_weight,
               coalesce(w.net_weight,0) AS rounded_holdings_net_weight,
               r.reported_nav-r.reported_cash-coalesce(w.net_weight,0)*r.reported_nav AS rounded_snapshot_nav_residual
        FROM reported r
        JOIN cash_state c ON c.date=r.date
        JOIN ledger_mark l ON l.date=r.date
        LEFT JOIN snapshot_weights w ON w.date=r.date
        ORDER BY r.date
    """
    daily = con.execute(query).fetchdf()
    daily.to_csv(OUT / "daily_nav_reconciliation.csv", index=False)

    cash_diff = daily.cash_discrepancy.abs()
    nav_diff = daily.ledger_nav_discrepancy.abs()
    ratios = nav_diff / daily.reported_nav.abs().clip(lower=1e-12)
    original_returns = pd.read_csv(ORIGINAL / "daily_returns.csv", parse_dates=["date"])
    compound = float(np.prod(1 + original_returns.portfolio_return.to_numpy()) - 1)
    nav_return = float(daily.reported_nav.iloc[-1] / daily.reported_nav.iloc[0] - 1)
    dd = daily.reported_nav / daily.reported_nav.cummax() - 1
    summary = {
        "days": int(len(daily)),
        "cash_ledger_reconstruction": {
            "max_abs_discrepancy": float(cash_diff.max()),
            "mismatched_days_gt_1_cent": int((cash_diff > 0.01).sum()),
            "first_mismatch_date": str(daily.loc[cash_diff > 0.01, "date"].min()) if (cash_diff > 0.01).any() else None,
        },
        "share_inventory_nav_reconstruction": {
            "max_abs_discrepancy": float(nav_diff.max()),
            "max_percentage_discrepancy": float(ratios.max()),
            "mismatched_days_gt_1_cent": int((nav_diff > 0.01).sum()),
            "first_mismatch_date": str(daily.loc[nav_diff > 0.01, "date"].min()) if (nav_diff > 0.01).any() else None,
            "status": "FAIL: signed fill quantities do not reconstruct qbt's dropped position quantities",
        },
        "rounded_snapshot_nav_residual": {
            "max_abs_dollars": float(daily.rounded_snapshot_nav_residual.abs().max()),
            "is_independent": False,
            "limitation": "Rounded weights are sourced from NAV itself; this is a consistency bound, not an independent NAV reconstruction.",
        },
        "return_compounding": {
            "compounded_daily_total_return": compound,
            "reported_nav_total_return": nav_return,
            "difference": compound-nav_return,
        },
        "max_drawdown": {
            "independent_value": float(dd.min()),
            "trough_date": str(daily.loc[dd.idxmin(), "date"]),
        },
        "dividend_accounting": "No separate dividend cash flow is recorded. Total-return effects are carried by adj_close marks; dividend cash must not be added again.",
        "corporate_actions": "Splits/dividends are reflected in the adjusted-price series. The only explicit terminal cash events are qbt DELIST rows and the three pinned exit-gap records.",
    }
    return daily, summary


def main() -> None:
    holdings = pd.read_csv(OUT / "daily_positions_from_holdings.csv", parse_dates=["date"])
    fills = pd.read_csv(ORIGINAL / "trade_ledger.csv", parse_dates=["date", "signal_date", "execution_date"])
    round_trips = pd.read_csv(ORIGINAL / "round_trips.csv", parse_dates=["entry", "exit"])
    sell_audit = audit_sell_quantities(holdings, fills)
    daily, nav_summary = cash_and_share_reconciliation()

    wins = round_trips.loc[round_trips.pnl > 0]
    losses = round_trips.loc[round_trips.pnl < 0]
    gross_profit = float(wins.pnl.sum())
    gross_loss = float(-losses.pnl.sum())
    trade_summary = {
        "fills": int(len(fills)),
        "fill_counts": {str(key): int(value) for key, value in fills.side.value_counts().items()},
        "logged_notional": float(fills.notional.sum()),
        "explicit_commission": float(fills.commission.sum()),
        "modeled_slippage": float(fills.slippage_cost.sum()),
        "reported_round_trips": int(len(round_trips)),
        "reported_closed_pnl": float(round_trips.pnl.sum()),
        "reported_winning_trades": int((round_trips.pnl > 0).sum()),
        "reported_losing_trades": int((round_trips.pnl < 0).sum()),
        "reported_win_rate": float((round_trips.pnl > 0).mean()),
        "reported_average_win": float(wins.pnl.mean()),
        "reported_average_loss": float(losses.pnl.mean()),
        "reported_average_win_return": float(round_trips.loc[round_trips.pnl > 0, "return"].mean()),
        "reported_average_loss_return": float(round_trips.loc[round_trips.pnl < 0, "return"].mean()),
        "reported_profit_factor": gross_profit / gross_loss if gross_loss else None,
        "average_holding_days_reported": float(round_trips.days.mean()),
        "median_holding_days_reported": float(round_trips.days.median()),
        "open_positions_at_end": int(holdings.loc[holdings.date == holdings.date.max(), "ticker"].nunique()),
        "open_position_unrealized_pnl": None,
        "pnl_confidence": "Reported round-trip P&L is not independently validated; exact open-position cost basis and qbt sell share quantities are not available.",
    }

    by_security = round_trips.groupby("ticker", as_index=False).agg(
        closed_round_trips=("pnl", "size"),
        reported_realized_pnl=("pnl", "sum"),
        average_return=("return", "mean"),
        average_holding_days=("days", "mean"),
    ).sort_values("reported_realized_pnl")
    by_security.to_csv(OUT / "reported_pnl_by_security.csv", index=False)
    round_trips["exit_year"] = round_trips.exit.dt.year
    by_year = round_trips.groupby("exit_year", as_index=False).agg(
        closed_round_trips=("pnl", "size"),
        reported_realized_pnl=("pnl", "sum"),
        winning_trades=("pnl", lambda values: int((values > 0).sum())),
        losing_trades=("pnl", lambda values: int((values < 0).sum())),
    )
    by_year.to_csv(OUT / "reported_pnl_by_exit_year.csv", index=False)
    round_trips.sort_values("pnl", ascending=False).head(20).to_csv(OUT / "reported_top20_winners.csv", index=False)
    round_trips.sort_values("pnl", ascending=True).head(20).to_csv(OUT / "reported_top20_losers.csv", index=False)
    final_positions = holdings.loc[holdings.date == holdings.date.max()].copy()
    final_nav = float(pd.read_csv(ORIGINAL / "equity.csv").strategy.iloc[-1])
    final_positions["approx_market_value"] = final_positions.weight * final_nav
    final_positions["unrealized_pnl"] = np.nan
    final_positions["cost_basis_status"] = "unavailable: qbt trade quantities do not reconcile to dropped positions"
    final_positions.to_csv(OUT / "open_positions_at_end.csv", index=False)

    sell_summary = {
        "zero_target_sell_count": int(len(sell_audit)),
        "median_abs_quantity_error_pct": float(sell_audit.absolute_share_error_pct.median()),
        "p95_abs_quantity_error_pct": float(sell_audit.absolute_share_error_pct.quantile(0.95)),
        "fraction_error_over_1pct": float((sell_audit.absolute_share_error_pct > 0.01).mean()),
        "fraction_error_over_5pct": float((sell_audit.absolute_share_error_pct > 0.05).mean()),
        "max_abs_quantity_error_pct": float(sell_audit.absolute_share_error_pct.max()),
    }
    nav_summary["sell_quantity_audit"] = sell_summary

    missing_cash = nav_summary["cash_ledger_reconstruction"]["mismatched_days_gt_1_cent"]
    ending_nav = float(daily.reported_nav.iloc[-1])
    summary_lines = [
        "# Phase 4: Trade P&L and NAV Reconciliation",
        "",
        "## Trade ledger audit",
        f"- Logged fills: {trade_summary['fills']:,}; BUY {trade_summary['fill_counts'].get('BUY',0):,}, SELL {trade_summary['fill_counts'].get('SELL',0):,}, DELIST {trade_summary['fill_counts'].get('DELIST',0):,}.",
        f"- Logged notional: ${trade_summary['logged_notional']:,.2f}; explicit commission: ${trade_summary['explicit_commission']:,.2f}; modeled slippage field: ${trade_summary['modeled_slippage']:,.2f}.",
        f"- qbt-reported round trips: {trade_summary['reported_round_trips']:,}; reported P&L ${trade_summary['reported_closed_pnl']:,.2f}; win rate {trade_summary['reported_win_rate']:.2%}; profit factor {trade_summary['reported_profit_factor']:.3f}.",
        f"- qbt-reported average winner/loser: ${trade_summary['reported_average_win']:.2f}/${trade_summary['reported_average_loss']:.2f}; average return {trade_summary['reported_average_win_return']:.2%}/{trade_summary['reported_average_loss_return']:.2%}.",
        f"- Average/median reported holding duration: {trade_summary['average_holding_days_reported']:.1f}/{trade_summary['median_holding_days_reported']:.1f} days.",
        f"- Positions still open on 2024-12-31: {trade_summary['open_positions_at_end']}; their unrealized P&L is not independently recoverable from the trade ledger because valid lot quantities/cost basis are missing.",
        "- Per-trade dividends and splits are not explicit events: total-return effects are embedded in adj_close. Adding dividend cash separately would double count.",
        "",
        "## NAV reconciliation",
        f"- Original final NAV: ${ending_nav:,.2f}; compounded daily total return {nav_summary['return_compounding']['compounded_daily_total_return']:.10f}; NAV-implied return {nav_summary['return_compounding']['reported_nav_total_return']:.10f}.",
        f"- Daily cash-flow reconstruction mismatches over one cent: {missing_cash} / {nav_summary['days']}; maximum cash discrepancy ${nav_summary['cash_ledger_reconstruction']['max_abs_discrepancy']:.8f}.",
        f"- Share-ledger NAV mismatches over one cent: {nav_summary['share_inventory_nav_reconstruction']['mismatched_days_gt_1_cent']} / {nav_summary['days']}; maximum absolute discrepancy ${nav_summary['share_inventory_nav_reconstruction']['max_abs_discrepancy']:,.2f} ({nav_summary['share_inventory_nav_reconstruction']['max_percentage_discrepancy']:.2%} of NAV). This reconstruction FAILS and is not accepted as portfolio NAV.",
        f"- Independently recomputed maximum drawdown: {nav_summary['max_drawdown']['independent_value']:.4%} at {nav_summary['max_drawdown']['trough_date']}.",
        "- Rounded holdings weights provide only a non-independent consistency check; they cannot certify daily NAV against cash plus exact market value.",
        "",
        "## Root issue found",
        f"- Zero-target sells: {len(sell_audit):,}; median absolute difference between logged sell shares and holdings-implied pre-sale shares: {sell_summary['median_abs_quantity_error_pct']:.2%}; 95th percentile: {sell_summary['p95_abs_quantity_error_pct']:.2%}; more than 1% error: {sell_summary['fraction_error_over_1pct']:.2%}; more than 5% error: {sell_summary['fraction_error_over_5pct']:.2%}.",
        "- In qbt `_execute`, sell shares are calculated as close-marked dollar exposure divided by the adjusted open fill price. When target weight is zero, the position is then removed wholesale even if that computed share delta does not equal the prior share balance. Round-trip pairing consequently cannot be treated as reliable lot-level realized P&L.",
        "- Cash-flow reconciliation can pass while position quantity and NAV reconciliation fail. The final NAV matching the reported NAV is not sufficient evidence of correct daily accounting.",
        "",
        "Machine-readable evidence: `daily_nav_reconciliation.csv`, `sell_quantity_audit.csv`, `reported_pnl_by_security.csv`, `reported_pnl_by_exit_year.csv`, `reported_top20_winners.csv`, `reported_top20_losers.csv`, and `open_positions_at_end.csv`.",
    ]
    (OUT / "TRADE_PNL_ATTRIBUTION.md").write_text("\n".join(summary_lines) + "\n", encoding="utf-8")
    (OUT / "NAV_RECONCILIATION.md").write_text(
        "# Phase 4: Daily NAV Reconciliation\n\n"
        + "The share-ledger reconstruction is deliberately failed closed. qbt removes a zero-target position even when the logged sell share delta does not match the shares held. This prevents a reliable daily `cash + market value` rebuild from the trade ledger. The holdings snapshots contain rounded weights, not exact shares, so they cannot repair that gap.\n\n"
        + f"Cash reconstruction mismatches over one cent: {missing_cash} of {nav_summary['days']}; max cash discrepancy ${nav_summary['cash_ledger_reconstruction']['max_abs_discrepancy']:.8f}.\n\n"
        + f"Share-ledger NAV mismatch days over one cent: {nav_summary['share_inventory_nav_reconstruction']['mismatched_days_gt_1_cent']}; max discrepancy ${nav_summary['share_inventory_nav_reconstruction']['max_abs_discrepancy']:,.2f} ({nav_summary['share_inventory_nav_reconstruction']['max_percentage_discrepancy']:.2%}). Result: FAIL.\n\n"
        + f"Daily-return compounding check: {nav_summary['return_compounding']['compounded_daily_total_return']:.10f} vs NAV total return {nav_summary['return_compounding']['reported_nav_total_return']:.10f}. Independent maximum drawdown: {nav_summary['max_drawdown']['independent_value']:.4%}.\n\n"
        + "Dividends are already included in adjusted-close total returns; no dividend cash flow is added. Exact realized/unrealized P&L, corporate-action cash-flow attribution, and terminal open-lot P&L are unavailable until the engine records actual quantity changes and lot basis.\n",
        encoding="utf-8",
    )
    nav_summary["trade_ledger"] = trade_summary
    (OUT / "phase4_accounting_summary.json").write_text(
        json.dumps(nav_summary, indent=2, sort_keys=True, default=str) + "\n", encoding="utf-8"
    )
    print(json.dumps(nav_summary, indent=2, sort_keys=True, default=str))


if __name__ == "__main__":
    main()
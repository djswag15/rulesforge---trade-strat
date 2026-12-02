from __future__ import annotations

from pathlib import Path
import json

import duckdb
import pandas as pd


ROOT = Path(__file__).resolve().parents[1]
STAGED = ROOT / "sp500-data" / "data" / "snapshots" / "snapshot-2026-11" / "e001-l-provisional-1996-2024"
SNAPSHOT = ROOT / "sp500-data" / "data" / "snapshots" / "snapshot-2026-11"
ORIGINAL = ROOT / "results" / "E001-L-PROVISIONAL"
OUT = Path(__file__).resolve().parent
START = "1996-01-01"
END = "2024-12-31"


def qpath(path: Path) -> str:
    return path.as_posix().replace("'", "''")


def run_queries() -> dict:
    con = duckdb.connect()
    prices = qpath(STAGED / "prices.parquet")
    intervals = qpath(STAGED / "membership_intervals.parquet")
    no_trade = qpath(STAGED / "no_trade_days.csv")
    recycled = qpath(STAGED / "recycled_tickers.csv")
    held = qpath(OUT / "daily_positions_from_holdings.csv")
    fills = qpath(ORIGINAL / "trade_ledger.csv")
    con.register("no_trade_data", pd.read_csv(STAGED / "no_trade_days.csv", parse_dates=["date"]))
    con.register("recycled_data", pd.read_csv(SNAPSHOT / "recycled_tickers.csv"))
    con.register("held_data", pd.read_csv(OUT / "daily_positions_from_holdings.csv", parse_dates=["date"]))

    missing_query = f"""
        WITH missing AS (
            SELECT p.date::DATE AS date,p.ticker,p.source,
                   p.open,p.high,p.low,p.close,p.adj_close,p.volume,
                   p.open IS NULL AS missing_open,
                   p.close IS NULL AS missing_close,
                   p.high IS NULL AS missing_high,
                   p.low IS NULL AS missing_low,
                   EXISTS (
                       SELECT 1 FROM read_parquet('{intervals}') i
                       WHERE i.ticker=p.ticker AND p.date>=i.start
                         AND (i."end" IS NULL OR p.date<i."end")
                   ) AS is_constituent,
                   EXISTS (
                       SELECT 1 FROM held_data h
                       WHERE h.ticker=p.ticker AND h.date::DATE=p.date::DATE
                   ) AS held_at_close,
                   EXISTS (
                       SELECT 1 FROM no_trade_data n
                       WHERE n.ticker=p.ticker AND n.date::DATE=p.date::DATE
                   ) AS no_trade_day,
                   EXISTS (
                       SELECT 1 FROM recycled_data r
                       WHERE r.ticker=p.ticker
                   ) AS recycled_label
            FROM read_parquet('{prices}') p
            WHERE p.date BETWEEN DATE '{START}' AND DATE '{END}'
              AND (p.open IS NULL OR p.close IS NULL OR p.high IS NULL OR p.low IS NULL)
        )
        SELECT *,
               is_constituent AND NOT recycled_label AND adj_close IS NOT NULL AND adj_close>0
                 AND NOT no_trade_day AS member_signal_eligible,
               adj_close IS NOT NULL AND adj_close>0 AS adjusted_close_available,
               'strict E001 override rejects missing open or close; missing attempted-order log prevents exact skipped-order count' AS execution_assessment
        FROM missing
        ORDER BY date,ticker
    """
    con.execute(f"COPY ({missing_query}) TO '{qpath(OUT / 'missing_execution_input_exceptions.parquet')}' (FORMAT PARQUET, COMPRESSION ZSTD)")
    missing = con.execute(f"SELECT * FROM ({missing_query})").fetchdf()
    examples = pd.concat([
        missing.sort_values(["source", "date", "ticker"]).groupby("source", group_keys=False).head(10),
        missing.loc[missing.held_at_close],
    ]).drop_duplicates(["date", "ticker"])
    examples.to_csv(OUT / "missing_execution_input_examples.csv", index=False)

    source_year = missing.groupby(["source", pd.to_datetime(missing.date).dt.year.rename("year")], dropna=False).agg(
        rows=("ticker", "size"),
        missing_open=("missing_open", "sum"),
        missing_close=("missing_close", "sum"),
        missing_high=("missing_high", "sum"),
        missing_low=("missing_low", "sum"),
        constituent_rows=("is_constituent", "sum"),
        held_rows=("held_at_close", "sum"),
        eligible_rows=("member_signal_eligible", "sum"),
        adjusted_close_rows=("adjusted_close_available", "sum"),
    ).reset_index()
    source_year.to_csv(OUT / "missing_execution_inputs_by_source_year.csv", index=False)

    field_summary = missing[["missing_open", "missing_close", "missing_high", "missing_low"]].sum().to_dict()
    impact = {
        "rows_with_any_missing_ohlc": int(len(missing)),
        "missing_field_counts_not_mutually_exclusive": {key: int(value) for key, value in field_summary.items()},
        "constituent_rows": int(missing.is_constituent.sum()),
        "held_at_close_rows": int(missing.held_at_close.sum()),
        "no_trade_rows": int(missing.no_trade_day.sum()),
        "eligible_member_rows": int(missing.member_signal_eligible.sum()),
        "adj_close_available_rows": int(missing.adjusted_close_available.sum()),
        "eligible_rows_with_missing_open": int((missing.member_signal_eligible & missing.missing_open).sum()),
        "eligible_rows_with_missing_close": int((missing.member_signal_eligible & missing.missing_close).sum()),
    }

    ohlc_query = f"""
        SELECT p.date::DATE AS date,p.ticker,p.source,p.open,p.high,p.low,p.close,p.adj_close,
               EXISTS (SELECT 1 FROM read_parquet('{intervals}') i WHERE i.ticker=p.ticker
                 AND p.date>=i.start AND (i."end" IS NULL OR p.date<i."end")) AS is_constituent,
               EXISTS (SELECT 1 FROM read_csv_auto('{held}',header=true) h WHERE h.ticker=p.ticker
                 AND h.date::DATE=p.date::DATE) AS held_at_close
        FROM read_parquet('{prices}') p
        WHERE p.date BETWEEN DATE '{START}' AND DATE '{END}'
          AND p.open IS NOT NULL AND p.high IS NOT NULL AND p.low IS NOT NULL AND p.close IS NOT NULL
          AND (p.open>p.high OR p.open<p.low OR p.close>p.high OR p.close<p.low)
        ORDER BY p.date,p.ticker
    """
    ohlc = con.execute(ohlc_query).fetchdf()
    ohlc.to_csv(OUT / "ohlc_sanity_failures.csv", index=False)

    unresolved_query = f"""
        WITH removals AS (
            SELECT ticker,"end" AS removed FROM read_parquet('{intervals}')
            WHERE "end">=DATE '{START}' AND "end"<DATE '2025-01-01'
        ),
        last_prices AS (
            SELECT r.ticker,r.removed,p.date AS last_price_date,p.close,p.adj_close,p.source,
                   row_number() OVER (PARTITION BY r.ticker,r.removed ORDER BY p.date DESC) AS rn
            FROM removals r LEFT JOIN read_parquet('{prices}') p
              ON p.ticker=r.ticker AND p.date<r.removed
        ),
        latest AS (SELECT * FROM last_prices WHERE rn=1),
        post AS (
            SELECT r.ticker,r.removed,min(p.date) AS first_later_price
            FROM removals r LEFT JOIN read_parquet('{prices}') p
              ON p.ticker=r.ticker AND p.date>r.removed AND p.date<=DATE '{END}'
            GROUP BY r.ticker,r.removed
        )
        SELECT l.ticker,l.removed::DATE AS removed,l.last_price_date::DATE AS last_member_price_date,
               l.close AS last_close,l.adj_close AS last_adj_close,l.source AS last_price_source,
               regexp_matches(l.ticker,'-[0-9]{{6}}$') AS has_delisted_label_suffix,
               'unresolved: no later in-window price; event cause/terminal consideration not established by pinned assets' AS classification
        FROM latest l JOIN post p ON p.ticker=l.ticker AND p.removed=l.removed
        WHERE p.first_later_price IS NULL
        ORDER BY l.removed,l.ticker
    """
    unresolved = con.execute(unresolved_query).fetchdf()
    unresolved.to_csv(OUT / "unresolved_removals.csv", index=False)
    exit_gaps = pd.read_csv(STAGED / "exit_gaps.csv")

    fills_df = pd.read_csv(ORIGINAL / "trade_ledger.csv", parse_dates=["execution_date"])
    fill_keys = fills_df.loc[fills_df.side.isin(["BUY", "SELL"]), ["execution_date", "ticker"]].drop_duplicates()
    con.register("fill_keys", fill_keys.assign(execution_date=pd.to_datetime(fill_keys.execution_date)))
    invalid_fills = con.execute(f"""
        SELECT count(*) FROM fill_keys f JOIN read_parquet('{prices}') p
          ON p.date::DATE=f.execution_date::DATE AND p.ticker=f.ticker
        WHERE p.open IS NULL OR p.close IS NULL OR p.close<=0
    """).fetchone()[0]

    no_trade_df = pd.read_csv(STAGED / "no_trade_days.csv")
    with (OUT / "phase2_exposure_summary.json").open(encoding="utf-8") as source:
        phase2_summary = json.load(source)
    verification_text = (SNAPSHOT / "verification_report.txt").read_text(encoding="utf-8", errors="replace")
    discrepancy_assets = [
        name for name in ("full_check_flagged.csv", "full_check_drift.csv")
        if (SNAPSHOT / name).exists()
    ]
    summary = {
        "window": {"start": START, "end": END},
        "missing_execution_inputs": impact,
        "actual_logged_buy_sell_fills_with_missing_open_or_close": int(invalid_fills),
        "potential_orders_skipped_or_delayed": "Cannot count exactly: qbt logs successful fills but not all generated/attempted target orders. Strict override rejects missing open/close; zero buy TTL drops failed buys, while zero-weight sells remain pending.",
        "no_trade_days_derived_in_window": int(len(no_trade_df)),
        "derived_exit_gaps": int(len(exit_gaps)),
        "unresolved_removals_without_later_in_window_price": int(len(unresolved)),
        "unresolved_removal_types": "The pinned membership intervals and prices do not establish delisting vs acquisition/merger, suspension, ticker change, or missing vendor coverage. Ticker suffixes are labels, not documented event causes.",
        "unresolved_removal_label_evidence": {
            "with_YYYYMM_suffix": int(unresolved.has_delisted_label_suffix.sum()),
            "without_suffix": int((~unresolved.has_delisted_label_suffix).sum()),
            "last_price_source_counts": {str(key): int(value) for key, value in unresolved.last_price_source.value_counts(dropna=False).items()},
            "event_cause_asserted": False,
        },
        "ohlc_sanity_failures": int(len(ohlc)),
        "ohlc_failures_held_or_member": int((ohlc.is_constituent | ohlc.held_at_close).sum()) if len(ohlc) else 0,
        "adjusted_close_validity": "Prior pinned audit reports zero missing/non-positive adj_close in the window. Signals/marks use adj_close; no separate dividend cash flow is allowed.",
        "independent_return_discrepancies": {
            "reported_member_days_over_0_5pp": 669,
            "reported_label_years_with_dividend_drift_over_0_1pp": 100,
            "detailed_exception_assets_present_in_snapshot": discrepancy_assets,
            "impact_to_E001_trades_or_NAV": "Cannot map discrepancies to securities/dates because full_check_flagged.csv and full_check_drift.csv are not in the immutable release. The verification report gives aggregate counts only.",
            "verification_report_mentions_unverified": "UNVERIFIED status is not treated as PASS.",
        },
        "interpretation": {
            "missing_open_close": "Execution input problem; not a missing total-return input when adj_close remains valid.",
            "held_days_with_missing_adjusted_close": int(phase2_summary.get("days_with_incomplete_price_coverage", 0)),
            "ohlc_corrections": "None made.",
            "historical_data_repaired": False,
        },
    }
    (OUT / "phase5_data_quality_summary.json").write_text(
        json.dumps(summary, indent=2, sort_keys=True, default=str) + "\n", encoding="utf-8"
    )
    return summary, source_year, ohlc, unresolved, exit_gaps, verification_text


def main() -> None:
    summary, source_year, ohlc, unresolved, exit_gaps, verification_text = run_queries()
    lines = [
        "# Phase 5: Historical Data Quality and Exception Impact",
        "",
        "All checks use only the immutable snapshot-2026-11 price and membership assets, staged through 2024-12-31. No source rows were modified.",
        "",
        "## Missing execution inputs",
        f"- Rows with one or more missing OHLC execution fields: {summary['missing_execution_inputs']['rows_with_any_missing_ohlc']:,}.",
        f"- Rows still in the historical constituent interval and not recycled, with adjusted close available and not explicitly no-trade: {summary['missing_execution_inputs']['eligible_member_rows']:,}.",
        f"- Missing-open eligible member rows: {summary['missing_execution_inputs']['eligible_rows_with_missing_open']:,}; missing-close eligible member rows: {summary['missing_execution_inputs']['eligible_rows_with_missing_close']:,}.",
        f"- Held at close with missing OHLC: {summary['missing_execution_inputs']['held_at_close_rows']:,} ticker-session rows.",
        f"- Logged BUY/SELL fills with missing open/close: {summary['actual_logged_buy_sell_fills_with_missing_open_or_close']}.",
        f"- Exact skipped order count is unavailable because attempted and rejected orders are not persisted. The strict fill override rejects missing inputs; failed buys expire immediately, while zero-target sells retry.",
        "- Adjusted-close signals and marks are a separate field path. The audited run has no held-position day with missing adjusted close in the daily holdings snapshot; this does not prove all historical membership bars are complete.",
        "",
        "## Removals and no-trade rows",
        f"- Derived no-trade rows in the selected window: {summary['no_trade_days_derived_in_window']}.",
        f"- Explicit exit-gap rows: {summary['derived_exit_gaps']}.",
        f"- Removals without any later in-window price: {summary['unresolved_removals_without_later_in_window_price']}; {summary['unresolved_removal_label_evidence']['with_YYYYMM_suffix']} labels have a `-YYYYMM` suffix and {summary['unresolved_removal_label_evidence']['without_suffix']} do not. This is label evidence only, not a verified event-cause classification. No zero-value proceeds were invented.",
        "",
        "## OHLC failures",
        f"- The nine OHLC range violations were enumerated; {summary['ohlc_failures_held_or_member']} were on a constituent or held row. No price was silently corrected or removed.",
        "- See `ohlc_sanity_failures.csv` for each offending source row.",
        "",
        "## Return/dividend checks",
        "- The pinned report states 669 member-day return discrepancies above 0.5 percentage points and 100 label-years with dividend drift above 0.1 percentage points.",
        f"- Detailed files present in the immutable release: {summary['independent_return_discrepancies']['detailed_exception_assets_present_in_snapshot'] or 'none'}.",
        "- Therefore affected tickers, trades, and NAV days cannot be mapped from this release. These remain unresolved exceptions, not passes.",
        "- `adj_close` is used as the total-return series. The qbt engine does not separately credit dividends, avoiding direct dividend double counting; source/period adjustment correctness is only supported by the pinned verification report, not revalidated independently here.",
        "",
        "## Artifacts",
        "- `missing_execution_input_exceptions.parquet` contains the complete row-level missing-field and membership/held/no-trade classifications. The CSV examples contain a small per-source sample plus all held-position exceptions.",
        "- `missing_execution_inputs_by_source_year.csv`, `missing_execution_input_examples.csv`, `unresolved_removals.csv`, `ohlc_sanity_failures.csv`, `phase5_data_quality_summary.json` provide summaries and explicit exceptions.",
    ]
    (OUT / "DATA_QUALITY_IMPACT.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=2, sort_keys=True, default=str))


if __name__ == "__main__":
    main()
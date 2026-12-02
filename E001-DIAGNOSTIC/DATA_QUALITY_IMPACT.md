# Phase 5: Historical Data Quality and Exception Impact

All checks use only the immutable snapshot-2026-11 price and membership assets, staged through 2024-12-31. No source rows were modified.

## Missing execution inputs
- Rows with one or more missing OHLC execution fields: 786,894.
- Rows still in the historical constituent interval and not recycled, with adjusted close available and not explicitly no-trade: 557,017.
- Missing-open eligible member rows: 557,017; missing-close eligible member rows: 0.
- Held at close with missing OHLC: 14 ticker-session rows.
- Logged BUY/SELL fills with missing open/close: 0.
- Exact skipped order count is unavailable because attempted and rejected orders are not persisted. The strict fill override rejects missing inputs; failed buys expire immediately, while zero-target sells retry.
- Adjusted-close signals and marks are a separate field path. The audited run has no held-position day with missing adjusted close in the daily holdings snapshot; this does not prove all historical membership bars are complete.

## Removals and no-trade rows
- Derived no-trade rows in the selected window: 33.
- Explicit exit-gap rows: 3.
- Removals without any later in-window price: 377; 344 labels have a `-YYYYMM` suffix and 33 do not. This is label evidence only, not a verified event-cause classification. No zero-value proceeds were invented.

## OHLC failures
- The nine OHLC range violations were enumerated; 8 were on a constituent or held row. No price was silently corrected or removed.
- See `ohlc_sanity_failures.csv` for each offending source row.

## Return/dividend checks
- The pinned report states 669 member-day return discrepancies above 0.5 percentage points and 100 label-years with dividend drift above 0.1 percentage points.
- Detailed files present in the immutable release: none.
- Therefore affected tickers, trades, and NAV days cannot be mapped from this release. These remain unresolved exceptions, not passes.
- `adj_close` is used as the total-return series. The qbt engine does not separately credit dividends, avoiding direct dividend double counting; source/period adjustment correctness is only supported by the pinned verification report, not revalidated independently here.

## Artifacts
- `missing_execution_input_exceptions.parquet` contains the complete row-level missing-field and membership/held/no-trade classifications. The CSV examples contain a small per-source sample plus all held-position exceptions.
- `missing_execution_inputs_by_source_year.csv`, `missing_execution_input_examples.csv`, `unresolved_removals.csv`, `ohlc_sanity_failures.csv`, `phase5_data_quality_summary.json` provide summaries and explicit exceptions.

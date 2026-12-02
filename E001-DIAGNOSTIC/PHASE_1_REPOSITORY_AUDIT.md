# Phase 1: Repository and Experiment Audit

## Scope and preservation

- Original experiment: `E001-L-PROVISIONAL`, 1996-01-02 through 2024-12-31.
- Pinned data: `Johnbrick123/sp500-data`, release `snapshot-2026-11`, published 2026-11-03, commit `6738888cc01c5f78aba3a5fe24e85d8446ea0b19`.
- Original outputs under `results/E001-L-PROVISIONAL/` are read-only inputs to this audit. Diagnostic artifacts are kept under this directory.
- The workspace root has no Git repository. The data checkout is a detached, pinned third-party Git repository with untracked data assets, so diagnostic work must not be committed there. This experiment directory is maintained as an isolated Git repository to honor phase-level commits without changing the source checkout.

## Existing implementation and reusable evidence

- Data staging, release checksums, local DuckDB queries, membership reconstruction, and the original run are implemented in `tools/run_e001_l_provisional.py`.
- The pinned qbt data layer reconstructs membership from `[start, end)` intervals, excludes recycled labels, masks `no_trade_days.csv`, and consumes `exit_gaps.csv`.
- Signal calculations are in `sp500-data/qbt/indicators.py`; portfolio selection is in the nested strategy class in the E001 runner; execution, cash, positions, delisting, and equity marks are in `sp500-data/qbt/engine.py`.
- Existing reusable outputs: `equity.csv`, `holdings.csv`, `trades.csv`, `trade_ledger.csv`, `round_trips.csv`, `daily_returns.csv`, `yearly_returns.csv`, `summary.json`, and `provenance.json`.
- Daily holdings snapshots are serialized as ticker/weight strings rounded to four decimals. The trade log records signed share deltas; positions can be reconstructed from signed fills, subject to verifying terminal exits and missing prices.

## Parameters recorded for E001

- 252-session and 126-session momentum inputs; 21-session skip.
- Cross-sectional z-score composite weights 0.60 and 0.40.
- Maximum 20 positive-score names, equal-weight target, 5% nominal per-name cap.
- Daily rebalance, next-session open, 5 bps adverse slippage, zero commission, zero cash rate, SPY benchmark.
- `sell_if_not_eligible=True`; buy order TTL zero; 1995-01-01 signal warm-up.

These are run-recorded values, not an endorsement that the execution engine implements the intended strategy without error.

## Initial forensic findings to test

1. **The executed E001 lookback convention is identified.** The original experiment runner calls the pinned qbt `momentum(lookback, skip)`, which computes `P[t-skip] / P[t-lookback] - 1`; therefore E001 as run used `P[t-21]/P[t-252]` and `P[t-21]/P[t-126]`. The separate `src/alpha_engine/signals.calculate_momentum` helper uses `P[t-21]/P[t-(lookback+21)]`, but was not used by this historical experiment. Phase 6 must assess the executed qbt formula, not substitute the unused helper formula.
2. **Potential next-open sizing look-ahead.** qbt `_execute` calls `Portfolio.mark(i)` before sizing next-open orders. `mark(i)` uses session `i` adjusted close, which is not available at that session's open. The order target is a weight, and its notional is then derived using that same-day close NAV. Quantify this and classify the original return as execution-model affected.
3. **Slippage bookkeeping is separate from qbt cash costs.** The 5 bps adverse move is embedded in the fill price; qbt summary `total_costs` only sums its explicit commission field, which is configured as zero. The diagnostic must compute open-reference slippage independently and not call qbt's zero commission total all-in cost.
4. **Open-price availability.** The source window has 5,627,224 rows; 786,894 have missing open or close inputs, and 9 OHLC range violations were identified. The qbt strategy's strict fill override returns NaN on missing open/close; quantify affected orders and positions before drawing performance conclusions.
5. **Delisting identity limitations.** Trade rows identify the historical ticker label, not a stable issuer/security identifier. The pinned snapshot does not contain independent identity lineage adequate to resolve every ticker reuse.

These are hypotheses grounded in code and stored artifacts. Later diagnostic phases will calculate impact and reconciliation evidence before assigning final causes.

## Immutable lineage

See `experiment_manifest.json` for release asset hashes, the canonical hash of the recorded E001 configuration, original artifact checksums, date bounds, and the diagnostic classification. The configuration hash covers the recorded experiment ID, period, parameters, benchmark, and classification; it is not the hash of a missing historical strategy source file.
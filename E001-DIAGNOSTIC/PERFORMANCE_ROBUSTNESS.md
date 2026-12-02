# Phase 7: Performance Robustness

Metrics below were independently calculated from the original NAV series and SPY on exactly aligned dates. Daily convention is 252 sessions/year; alpha and information ratio use arithmetic daily means. This does not validate the underlying NAV accounting, which fails share-ledger reconciliation in Phase 4.

- Aligned sample: 7300 sessions, 1996-01-02 through 2024-12-31.
- CAGR: 4.59% vs SPY 9.96%; excess CAGR -5.37%.
- Annualized volatility: 24.24% vs SPY 19.29%.
- Sharpe: 0.307 vs SPY 0.590; Sortino 0.403 vs SPY 0.758.
- Maximum drawdown: -71.32% vs SPY -55.20%; Calmar 0.064.
- Beta 0.958; arithmetic annualized alpha -3.45%; tracking error 15.70%; arithmetic information ratio -0.250.

## Static Slippage Scenarios

| Slippage bps | CAGR | Max drawdown | Total execution cost overlay |
|---:|---:|---:|---:|
| 0 | 5.57% | -60.83% | $-11,379.11 incremental vs 5 bps |
| 2 | 5.21% | -64.77% | $-6,827.46 incremental vs 5 bps |
| 5 | 4.59% | -71.32% | $0.00 incremental vs 5 bps |
| 10 | 3.27% | -85.11% | $11,379.11 incremental vs 5 bps |
| 20 | undefined (NAV <= 0) | undefined (NAV <= 0) | $34,137.32 incremental vs 5 bps |
| 40 | undefined (NAV <= 0) | undefined (NAV <= 0) | $79,653.74 incremental vs 5 bps |

Cost scenarios are static incremental-cost overlays on the original successful fills. They do not recompute quantities, cash constraints, target sizing, or future trades and are not a full backtest rerun. Missing open-price rows receive no fabricated fills. Thus this table is directional cost sensitivity only.

## Trade metrics caveat
The existing round-trip file reports win rate/profit factor, but these remain unverified due the phase-four sell-quantity and NAV reconciliation failure. Exact realized and unrealized P&L require an engine rerun that records actual quantity changes and lot basis; the original experiment is preserved.

Artifacts: benchmark-aligned daily/monthly/annual returns, static cost-scenario NAV series, scenario table, and `phase7_robustness_summary.json`.

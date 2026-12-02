# Phase 6: Momentum Signal Predictive Diagnostics

The score is the actual E001 implementation from the pinned qbt runner: 60% z-score of `adj_close[t-21] / adj_close[t-252] - 1` plus 40% z-score of `adj_close[t-21] / adj_close[t-126] - 1`. Rolling price history is calculated first, then rows are filtered to the date-specific membership intervals, recycled-label exclusions, and no-trade dates. Forward endpoints use exact SPY market-session offsets; missing adjusted closes are not filled.

## Cross-sectional rank IC and top-20 forward returns

| Horizon | Signal dates | Mean IC | Median IC | IC std | IC IR | Positive IC | Mean top-20 return | Mean SPY return | Mean excess |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 1 | 7299 | 0.0140 | 0.0215 | 0.2057 | 0.068 | 54.3% | 0.076% | 0.045% | 0.030% |
| 5 | 7295 | 0.0154 | 0.0296 | 0.2124 | 0.072 | 55.5% | 0.350% | 0.221% | 0.129% |
| 10 | 7290 | 0.0123 | 0.0243 | 0.2096 | 0.059 | 54.9% | 0.667% | 0.439% | 0.228% |
| 20 | 7280 | 0.0088 | 0.0246 | 0.2037 | 0.043 | 54.7% | 1.212% | 0.878% | 0.334% |
| 60 | 7240 | 0.0093 | 0.0235 | 0.1893 | 0.049 | 55.3% | 3.358% | 2.584% | 0.774% |

## Interpretation limits
- Forward returns overlap for horizons above one session; daily IC observations are serially dependent. The IC information ratio is descriptive, not a significance test.
- Top-20 returns are equal-weighted by signal date and do not subtract execution costs; they are predictive diagnostics, not portfolio backtest returns.
- SPY returns are aligned to the same signal dates and exact forward-session endpoints.
- Sector and market-regime breakdowns are unavailable from the pinned release without verified point-in-time sector classifications and a predeclared regime definition.
- The IC panel is chronological and uses point-in-time membership at each signal date. Data discrepancies cannot be mapped because detailed verification exception files are absent.

Artifacts: `signal_panel.parquet`, `signal_daily_ic_and_forward_returns.csv`, `signal_ic_summary.csv`, `signal_ic_by_year.csv`, `signal_long_portfolio_forward_returns.csv`, and `phase6_signal_summary.json`.

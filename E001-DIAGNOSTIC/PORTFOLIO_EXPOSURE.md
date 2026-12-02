# Phase 2: Portfolio Exposure Audit

Exposure uses the preserved daily holdings snapshots, with per-name weights rounded to four decimals. Cash and NAV come from the original daily equity file. The original experiment was not changed.

- Average gross exposure: 83.66%; maximum: 100.40%.
- Average net exposure: 83.66%.
- Average holdings: 16.73; maximum: 20.
- Maximum individual position weight: 5.90%.
- Mean cash allocation: 16.39%.
- Days above gross exposure 100%: 13.81%.
- Days with an end-of-day position above the nominal 5% target: 57.64%.
- Days with any held position lacking a same-day adjusted-price row: 0.00% (0 days). The engine carries its prior mark on such dates.
- Turnover from logged notionals: 39.73x NAV/year under the diagnostic one-way convention.
- Slippage/commission diagnostic cost field total: $11,379.11.
- Sector concentration is not estimable: the pinned release has no point-in-time sector-classification asset.
- Quantity-based exposure was rejected: qbt logs sells as close-marked dollar reductions divided by open fill price, then drops a zero-target position. That can leave a logged share delta different from the quantity actually removed.

## Interpretation
The holdings snapshots show whether daily NAV was leveraged and how many names were active. The 5% figure is a target, not a hard post-fill cap; daily drift above 5% is reported rather than corrected. Precision is limited by the four-decimal snapshot strings.

See `daily_exposure.csv` for every date and `daily_positions_from_holdings.csv` for daily ticker weights. `phase2_exposure_summary.json` contains machine-readable aggregates.

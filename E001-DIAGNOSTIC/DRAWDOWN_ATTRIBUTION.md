# Phase 3: Drawdown Forensics

Episodes are contiguous underwater cycles: a peak is the prior NAV high, trough is the minimum NAV before recovery, and recovery is recorded only when NAV returns to that peak. No recovery date is inferred beyond 2024-12-31.
Ticker attribution is an estimate using prior-day holdings weights rounded to four decimals multiplied by adjusted-close returns and prior NAV. It does not repair the qbt share-quantity ledger defect. Sector attribution is unavailable because the pinned release has no point-in-time sector classification file.

## DD01: 2006-05-09 to 2009-03-09
- Peak NAV $24,803.52; trough NAV $7,114.82; drawdown -71.32%.
- Recovery: 2016-12-07; peak-to-recovery duration 2665 trading days.
- SPY over the same peak-to-trough dates: -45.68%.
- Gross/net exposure and holdings at peak: 80.10%/80.10%, 16; at trough: 90.10%/90.10%, 18.
- Security contributors are in `drawdown_security_attribution_estimated.csv`; sector attribution is unavailable.

## DD02: 2000-03-27 to 2002-07-23
- Peak NAV $24,251.79; trough NAV $11,947.71; drawdown -50.73%.
- Recovery: 2006-01-30; peak-to-recovery duration 1468 trading days.
- SPY over the same peak-to-trough dates: -45.93%.
- Gross/net exposure and holdings at peak: 50.10%/50.10%, 10; at trough: 80.00%/80.00%, 16.
- Security contributors are in `drawdown_security_attribution_estimated.csv`; sector attribution is unavailable.

## DD03: 2018-06-20 to 2020-03-23
- Peak NAV $32,140.10; trough NAV $17,314.46; drawdown -46.13%.
- Recovery: 2021-02-05; peak-to-recovery duration 662 trading days.
- SPY over the same peak-to-trough dates: -16.31%.
- Gross/net exposure and holdings at peak: 100.10%/100.10%, 20; at trough: 99.70%/99.70%, 20.
- Security contributors are in `drawdown_security_attribution_estimated.csv`; sector attribution is unavailable.

## DD04: 2021-03-01 to 2022-07-14
- Peak NAV $33,897.83; trough NAV $23,130.37; drawdown -31.76%.
- Recovery: 2024-02-07; peak-to-recovery duration 740 trading days.
- SPY over the same peak-to-trough dates: -0.96%.
- Gross/net exposure and holdings at peak: 100.10%/100.10%, 20; at trough: 100.00%/100.00%, 20.
- Security contributors are in `drawdown_security_attribution_estimated.csv`; sector attribution is unavailable.

## DD05: 2024-06-18 to 2024-08-07
- Peak NAV $38,043.62; trough NAV $30,296.44; drawdown -20.36%.
- Recovery: 2024-11-07; peak-to-recovery duration 99 trading days.
- SPY over the same peak-to-trough dates: -5.13%.
- Gross/net exposure and holdings at peak: 100.00%/100.00%, 20; at trough: 99.90%/99.90%, 20.
- Security contributors are in `drawdown_security_attribution_estimated.csv`; sector attribution is unavailable.

## Method Limits
- The strategy equity curve is reproduced from the original output, not recomputed.
- Ticker contributions are approximate because the holdings weights are rounded and the qbt trade quantities do not reliably reconstruct dropped positions.
- No regime or sector labels are added; unavailable data are not inferred.
- `drawdown_series.csv` and `rolling_metrics` fields retain aligned daily values; companion PNGs visualize all requested curves.

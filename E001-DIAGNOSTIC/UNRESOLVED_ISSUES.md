# Unresolved Issues and Priority Actions

This diagnostic intentionally fails closed where the pinned release or original event ledger lacks enough evidence. No data rows were repaired or dropped.

## Blocking Reliability Issues

1. **Daily NAV does not independently reconcile to positions.** Cash flows reconstruct within $0.01 on all 7,300 days, but signed fill share inventory diverges from original NAV on 7,297 days, with up to $209,066.59 absolute discrepancy. The engine's zero-target sell branch removes a position even when the logged sell quantity does not equal shares held.
2. **Trade P&L is not independently reliable.** 10,773 zero-target sells have median logged-versus-holdings-implied share error of 1.15%; 56.08% exceed 1%. The reported $99,935.78 round-trip P&L, win rate, and profit factor cannot be used as verified realized P&L. Twenty positions remain open with no valid lot cost basis.
3. **Order sizing uses execution-day close NAV for next-open orders.** qbt `_execute` marks the portfolio at day i's adjusted close before computing trade dollars, then prices fills at the adjusted open. The close is future information relative to that open. Re-run after sizing at prior close NAV or otherwise predeclared available capital.
4. **No-trade exit retry policy is not costless.** With `buy_order_ttl=0`, unfilled buys expire, but target-zero sells continue retrying. Attempted/rejected orders are not persisted, so missed or delayed target trades cannot be quantified from the current log.
5. **The reported 5 bps slippage is only a static execution assumption.** It is embedded in prices, with zero explicit commissions. The diagnostic 0/2/5/10/20/40 bps table is a static overlay. It is not a full path-dependent strategy rerun; at 20/40 bps the overlay's NAV goes non-positive and standard metrics are suppressed.

## Material Data Limitations

6. **Terminal values unresolved.** There are 377 removals without a later 1996–2024 price. 344 labels carry a `-YYYYMM` suffix and 33 do not, but label form does not establish whether the event was a delisting, acquisition, merger, ticker change, or missing coverage. Do not book zero proceeds.
7. **Independent-return exceptions are not row-addressable.** The pinned verification report reports 669 member-day return discrepancies above 0.5 percentage points and 100 label-years with dividend drift above 0.1 percentage points. `full_check_flagged.csv` and `full_check_drift.csv` are absent from this release, so we cannot attribute affected trades or NAV days.
8. **OHLC integrity.** Nine raw OHLC range violations were enumerated; eight are on a constituent/held label. No correction was applied. Affected rows require source-level adjudication before any execution inference.
9. **Execution field coverage.** 786,894 rows lack open/high/low; 557,017 are on eligible member labels/dates. There are 14 held position-session rows with missing open. No logged BUY/SELL fill uses a missing open/close, but the engine does not persist all attempted or rejected orders.
10. **Sector and regime attribution unavailable.** No point-in-time sector-classification asset or predeclared market-regime methodology is bundled with the pinned release.
11. **Provider/source heterogeneity.** The pinned Parquet contains CRSP, Yahoo, Tiingo, WIKI, Kaggle, archive and patch sources. The dataset owner documents checks but source-specific reproducibility and license scope were not independently validated by this diagnostic.

## Highest-Priority Corrections Before E001-L-CLEAN

1. Fix order quantity accounting: persist exact beginning shares, requested delta, filled delta, post-fill shares, and explicit full liquidation quantity; reconcile cash + marked positions every day.
2. Remove look-ahead from open sizing: freeze target dollars from information available at signal time / prior NAV; do not use execution-day close to size an opening fill.
3. Persist target/order/rejection/retry events and reasons. Missing opens must reject or defer orders with explicit terminal behavior for buys and sells.
4. Obtain exact terminal/delisting proceeds and stable security identity for the 377 unresolved removals; keep unresolved values blocked rather than zero-filled.
5. Obtain the missing detailed CRSP exception reports and map 669 return discrepancies/100 dividend-drift label-years to actual held positions and signal dates.
6. Adjudicate the nine OHLC violations and produce source- and period-specific OHLC adjustment validation before execution simulation.
7. Re-run the fixed strategy only after changes are frozen, then regenerate all reports and test cost scenarios with actual path-dependent runs and no synthetic fills.

## Disposition

Current E001-L-PROVISIONAL is useful for exploratory signal and portfolio diagnostics, but **not sufficiently reliable for a confirmatory historical performance claim**. The strong cash reconciliation and daily return compounding checks are not enough: exact share/NAV reconciliation fails, trade-level P&L is unverified, and terminal/data exceptions remain unresolved. It is not institutional validation and is not evidence for E001-LS.

# Phase 4: Trade P&L and NAV Reconciliation

## Trade ledger audit
- Logged fills: 80,061; BUY 40,283, SELL 39,762, DELIST 16.
- Logged notional: $22,776,280.00; explicit commission: $0.00; modeled slippage field: $11,379.11.
- qbt-reported round trips: 39,778; reported P&L $99,935.78; win rate 64.42%; profit factor 1.448.
- qbt-reported average winner/loser: $12.61/$-15.77; average return 12.58%/-5.72%.
- Average/median reported holding duration: 1418.6/298.0 days.
- Positions still open on 2024-12-31: 20; their unrealized P&L is not independently recoverable from the trade ledger because valid lot quantities/cost basis are missing.
- Per-trade dividends and splits are not explicit events: total-return effects are embedded in adj_close. Adding dividend cash separately would double count.

## NAV reconciliation
- Original final NAV: $36,767.44; compounded daily total return 2.6767439580; NAV-implied return 2.6767439580.
- Daily cash-flow reconstruction mismatches over one cent: 0 / 7300; maximum cash discrepancy $0.00000000.
- Share-ledger NAV mismatches over one cent: 7297 / 7300; maximum absolute discrepancy $209,066.59 (557.85% of NAV). This reconstruction FAILS and is not accepted as portfolio NAV.
- Independently recomputed maximum drawdown: -71.3153% at 2009-03-09 00:00:00.
- Rounded holdings weights provide only a non-independent consistency check; they cannot certify daily NAV against cash plus exact market value.

## Root issue found
- Zero-target sells: 10,773; median absolute difference between logged sell shares and holdings-implied pre-sale shares: 1.15%; 95th percentile: 4.57%; more than 1% error: 56.08%; more than 5% error: 3.92%.
- In qbt `_execute`, sell shares are calculated as close-marked dollar exposure divided by the adjusted open fill price. When target weight is zero, the position is then removed wholesale even if that computed share delta does not equal the prior share balance. Round-trip pairing consequently cannot be treated as reliable lot-level realized P&L.
- Cash-flow reconciliation can pass while position quantity and NAV reconciliation fail. The final NAV matching the reported NAV is not sufficient evidence of correct daily accounting.

Machine-readable evidence: `daily_nav_reconciliation.csv`, `sell_quantity_audit.csv`, `reported_pnl_by_security.csv`, `reported_pnl_by_exit_year.csv`, `reported_top20_winners.csv`, `reported_top20_losers.csv`, and `open_positions_at_end.csv`.

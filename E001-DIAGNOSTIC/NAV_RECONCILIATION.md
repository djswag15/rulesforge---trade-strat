# Phase 4: Daily NAV Reconciliation

The share-ledger reconstruction is deliberately failed closed. qbt removes a zero-target position even when the logged sell share delta does not match the shares held. This prevents a reliable daily `cash + market value` rebuild from the trade ledger. The holdings snapshots contain rounded weights, not exact shares, so they cannot repair that gap.

Cash reconstruction mismatches over one cent: 0 of 7300; max cash discrepancy $0.00000000.

Share-ledger NAV mismatch days over one cent: 7297; max discrepancy $209,066.59 (557.85%). Result: FAIL.

Daily-return compounding check: 2.6767439580 vs NAV total return 2.6767439580. Independent maximum drawdown: -71.3153%.

Dividends are already included in adjusted-close total returns; no dividend cash flow is added. Exact realized/unrealized P&L, corporate-action cash-flow attribution, and terminal open-lot P&L are unavailable until the engine records actual quantity changes and lot basis.

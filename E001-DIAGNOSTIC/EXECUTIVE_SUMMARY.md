# E001-DIAGNOSTIC — Executive Summary

**Experiment:** E001-L-PROVISIONAL
**Diagnostic status:** Complete, forensic, and unresolved
**Historical window:** 1996-01-02 through 2024-12-31
**Pinned source:** Johnbrick123/sp500-data, snapshot-2026-11
**Classification:** Provisional; not institutional validation and not evidence for E001-LS

## Bottom Line

The reported 4.59% CAGR and -71.32% maximum drawdown are reproducible from the preserved E001 daily NAV series and can be recomputed with no 2025–2026 data. They are **not sufficiently trustworthy as a portfolio or trade-level result**. The main verified implementation/data issue is independent NAV quantity reconciliation failure: cash flows reconcile, but the cumulative logged share ledger does not reconcile to the daily holdings snapshots or reported NAV.

The signal itself shows only weak descriptive predictive rank with mean Spearman IC around 0.009–0.015 across 1/5/10/20/60 sessions. This does not establish statistically robust alpha. The severe drawdown is therefore more likely a combination of a weak edge, an implementation/ledger problem, and adverse historical-market/terminal-value risk than a demonstrated genuine 29-year strategy opportunity.

## Seven Required Answers

### 1. Why did E001 underperform SPY?

The independently aligned result lost 5.37 percentage points of annualized CAGR versus SPY (4.59% vs. 9.96%). The strategy had 24.24% annualized volatility vs. SPY's 19.29%, lower Sharpe (0.307 vs. 0.590), lower Sortino (0.403 vs. 0.758), and weaker tracking behavior.

Contributing verified facts:
- The momentum score is weakly positive in forward rank IC, with only 54.3–55.5% positive IC dates.
- Equal-weight top-20 forward excess versus SPY is positive but small: 0.030% over 1 session and 0.774% over 60 sessions.
- The share-ledger/NAV problem prevents exact trade-lot P&L, so the 4.59% CAGR cannot be accepted as a fully verified net portfolio outcome.
- Static 5 bps adverse slippage is embedded in execution prices and totals $11,379.11. Higher static cost overlays reduce performance further, but 20/40 bps are invalid as full scenarios because the overlay makes NAV non-positive.

### 2. What caused the 71.32% maximum drawdown?

The drawdown is independently reproducible: peak $24,803.52 on 2006-05-09, trough $7,114.82 on 2009-03-09, maximum loss -71.32%, recovery 2016-12-07 after 2,665 trading sessions. SPY returned -45.68% over the identical peak-to-trough dates.

The 2006–2009 episode alone cannot be attributed to specific sectors or exact securities because:
- Sector classifications are absent.
- Security contributions are estimates based on rounded holdings weights and adjusted-close returns.
- Terminal, split, and share-identity issues prevent exact lot attribution.

The evidence supports a real extreme market-loss pattern in the reported equity series, but it does not prove a genuine strategy-specific source or exact instrument concentration.

### 3. Is the accounting correct?

**No, not sufficiently.**

Verified:
- Daily cash-flow reconstruction matched within $0.01 on all 7,300 days.
- Daily portfolio returns compound to the reported total NAV return to floating-point precision.
- Independent maximum drawdown matches -71.32%.
- Dividends are not separately credited; adj_close carries total-return marks and should not be combined with additional dividend cash.

Failed:
- The share-ledger NAV reconstruction mismatched on 7,297 of 7,300 days.
- Maximum absolute share/NAV discrepancy was $209,066.59 (557.85% of NAV).
- The engine removes a position on a zero target but the logged SELL quantity is derived from close-marked dollars divided by open price. It can differ from the actual share quantity held.
- Twenty positions remain open at the end, with no exact lot cost basis or independent unrealized P&L.

This is an implementation-ledger failure, not merely a reporting-rounding issue.

### 4. How much performance is affected by data exceptions?

The exact exception-to-NAV amount cannot be isolated from the pinned release.

Known scope:
- 786,894 rows lack open/high/low; 557,017 are eligible constituent rows. No logged BUY/SELL fill used a missing open/close.
- 377 removals have no later in-window trade. 344 carry a -YYYYMM suffix and 33 do not. Event causes are not verified.
- Nine OHLC range violations remain unresolved; eight are member or held labels.
- The verification report lists 669 member-day return discrepancies above 0.5 percentage points and 100 label-years with dividend drift above 0.1 percentage points. Detailed exception files are absent, so affected trades and NAV days cannot be mapped.
- Three exit-gap records and 33 no-trade rows were derived locally from the pinned assets and are preserved as explicit exceptions.

No data row was corrected, deleted, or overwritten for this diagnostic.

### 5. Does the momentum signal demonstrate predictive power?

It shows **weakly positive descriptive cross-sectional rank**:

| Horizon | Mean IC | Positive IC | Mean top-20 excess vs. SPY |
|---:|---:|---:|---:|
| 1 | 0.0140 | 54.3% | 0.030% |
| 5 | 0.0154 | 55.5% | 0.129% |
| 10 | 0.0123 | 54.9% | 0.228% |
| 20 | 0.0088 | 54.7% | 0.334% |
| 60 | 0.0093 | 55.3% | 0.774% |

IC observations overlap and are serially dependent; IR values are descriptive, not a significance test. Sector and market-regime breakdowns are unavailable. The evidence is weak, and it does not prove an economically robust edge or alpha.

### 6. Is the historical result sufficiently reliable to proceed?

**No.** E001-L-PROVISIONAL is useful for diagnostic implementation and exploratory signal analysis, but it is not sufficiently reliable for a clean historical-performance or confirmatory claim. It is not institutionally validated and is not evidence for E001-LS.

A clean proceed condition requires exact share/cash NAV reconciliation, lot-level realized and unrealized P&L, stable security identity, explicit terminal values, source/sector OHLC adjudication, and a full path-dependent rerun with 0/2/5/10/20/40 bps costs.

### 7. Five highest-priority corrections

1. Reimplement exact share, position, lot, cash, and NAV state; persist every fill quantity and post-fill shares; reconcile NAV every session.
2. Size next-open orders from signal-time/prior-close available NAV, never execution-day close NAV.
3. Persist every target, fill, rejection, retry, expiry, partial-fill, and missing-price reason. Missing opens must not silently become fill assumptions.
4. Resolve terminal identity, proceeds, and event cause for the 377 removals, including those with no later in-window price. Until resolved, fail closed instead of using zero proceeds.
5. Obtain and map the detailed CRSP/delivery exception reports, adjudicate the nine OHLC violations, and rerun only after exact lot/P&L/accounting repairs are frozen.

## Genuine Strategy Behavior vs. Implementation/Data Risk

The present evidence currently supports all three possible explanations:

- **Genuine underperformance signal:** possible, supported by weak 1–60-session IC and the 4.59%/−71.32% result.
- **Implementation error:** demonstrated in qbt zero-target share accounting and NAV reconstruction, plus close-NAV sizing for next-open orders.
- **Historical-data risk:** demonstrated by missing execution fields, unresolved removals, unaddressed adjustment discrepancies, OHLC violations, and provider heterogeneity.

The result cannot be classified as genuine strategy behavior until the accounting and lot ledger are corrected and the unresolved terminal and data exceptions are adjudicated.

## Required Before E001-L-CLEAN

E001-L-CLEAN must use the exact fixed E001 formula and parameters, a corrected full position/lot engine, point-in-time membership, documented terminal proceeds, exact open/close availability cutoffs, and immutable snapshots. It must be rerun in full for all cost sensitivities and independently reconcile NAV, positions, cash, trades, and benchmark returns. Only then should the resulting evidence be considered a candidate clean historical backtest.

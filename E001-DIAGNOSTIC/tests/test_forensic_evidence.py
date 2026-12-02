from __future__ import annotations

import hashlib
import json
from datetime import date, datetime, timezone
from pathlib import Path
import sys
import unittest

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
DIAGNOSTIC = Path(__file__).resolve().parents[1]
ORIGINAL = ROOT / "results" / "E001-L-PROVISIONAL"
STAGED = ROOT / "sp500-data" / "data" / "snapshots" / "snapshot-2026-11" / "e001-l-provisional-1996-2024"
sys.path.insert(0, str(DIAGNOSTIC))


class ForensicEvidenceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.daily = pd.read_csv(ORIGINAL / "daily_returns.csv", parse_dates=["date"])
        cls.exposure = pd.read_csv(DIAGNOSTIC / "daily_exposure.csv", parse_dates=["date"])
        cls.nav_recon = pd.read_csv(DIAGNOSTIC / "daily_nav_reconciliation.csv", parse_dates=["date"])
        cls.sell_audit = pd.read_csv(DIAGNOSTIC / "sell_quantity_audit.csv")
        cls.missing = pd.read_parquet(DIAGNOSTIC / "missing_execution_input_exceptions.parquet")
        cls.ohlc = pd.read_csv(DIAGNOSTIC / "ohlc_sanity_failures.csv")
        cls.removals = pd.read_csv(DIAGNOSTIC / "unresolved_removals.csv")
        cls.signal = pd.read_parquet(DIAGNOSTIC / "signal_panel.parquet")
        cls.signal_daily = pd.read_csv(DIAGNOSTIC / "signal_daily_ic_and_forward_returns.csv")
        cls.costs = pd.read_csv(DIAGNOSTIC / "cost_sensitivity_static_overlay.csv")
        cls.manifest = json.loads((DIAGNOSTIC / "experiment_manifest.json").read_text(encoding="utf-8"))

    def test_pinned_input_hashes_match_manifest(self) -> None:
        assets = self.manifest["original_experiment"]
        for name, expected in self.manifest["pinned_release_assets"].items():
            path = ROOT / "sp500-data" / "data" / "snapshots" / "snapshot-2026-11" / name
            self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(), expected)
        self.assertEqual(assets["source_commit"], "6738888cc01c5f78aba3a5fe24e85d8446ea0b19")

    def test_daily_output_is_only_1996_to_2024(self) -> None:
        self.assertEqual(len(self.daily), 7300)
        self.assertEqual(self.daily.date.min(), pd.Timestamp("1996-01-02"))
        self.assertEqual(self.daily.date.max(), pd.Timestamp("2024-12-31"))
        self.assertFalse((self.daily.date.dt.year >= 2025).any())

    def test_original_daily_returns_compound_to_nav(self) -> None:
        compounded = float(np.prod(1 + self.daily.portfolio_return.to_numpy()) - 1)
        observed = float(self.daily.portfolio_nav.iloc[-1] / self.daily.portfolio_nav.iloc[0] - 1)
        self.assertAlmostEqual(compounded, observed, places=12)

    def test_maximum_drawdown_reconstructs(self) -> None:
        drawdown = self.daily.portfolio_nav / self.daily.portfolio_nav.cummax() - 1
        self.assertAlmostEqual(float(drawdown.min()), -0.7131528188986032, places=10)

    def test_benchmark_dates_are_exactly_aligned(self) -> None:
        self.assertFalse(self.daily.portfolio_nav.isna().any())
        self.assertFalse(self.daily.spy_nav.isna().any())
        self.assertEqual(self.daily.date.tolist(), self.exposure.date.tolist())

    def test_cash_reconciliation_passes_but_share_nav_reconciliation_fails(self) -> None:
        self.assertEqual(int((self.nav_recon.cash_discrepancy.abs() > 0.01).sum()), 0)
        self.assertGreater(int((self.nav_recon.ledger_nav_discrepancy.abs() > 0.01).sum()), 7000)

    def test_sell_quantity_error_is_explicit_and_material(self) -> None:
        self.assertEqual(len(self.sell_audit), 10773)
        self.assertGreater((self.sell_audit.absolute_share_error_pct > 0.01).mean(), 0.5)

    def test_no_logged_open_fill_uses_missing_open_or_close(self) -> None:
        ledger = pd.read_csv(ORIGINAL / "trade_ledger.csv")
        open_fills = ledger.loc[ledger.side.isin(["BUY", "SELL"])]
        self.assertGreater(len(open_fills), 0)
        self.assertTrue(open_fills.adjusted_open_reference.notna().all())

    def test_missing_ohlc_classification_preserves_adjusted_close(self) -> None:
        self.assertEqual(len(self.missing), 786894)
        self.assertEqual(int(self.missing.missing_open.sum()), 786894)
        self.assertEqual(int(self.missing.missing_close.sum()), 0)
        self.assertTrue(self.missing.adjusted_close_available.all())

    def test_all_nine_ohlc_failures_are_retained_without_correction(self) -> None:
        self.assertEqual(len(self.ohlc), 9)
        self.assertTrue((self.ohlc.open > self.ohlc.high).any() or (self.ohlc.open < self.ohlc.low).any()
                        or (self.ohlc.close > self.ohlc.high).any() or (self.ohlc.close < self.ohlc.low).any())

    def test_unresolved_removals_are_not_assigned_zero_terminal_proceeds(self) -> None:
        self.assertEqual(len(self.removals), 377)
        self.assertIn("unresolved", self.removals.classification.iloc[0])
        self.assertNotIn("terminal_proceeds", self.removals.columns)

    def test_dividends_are_not_double_credited(self) -> None:
        ledger = pd.read_csv(ORIGINAL / "trade_ledger.csv")
        self.assertFalse(ledger.side.astype(str).str.upper().eq("DIVIDEND").any())
        accounting = json.loads((DIAGNOSTIC / "phase4_accounting_summary.json").read_text())
        self.assertIn("No separate dividend cash flow", accounting["dividend_accounting"])

    def test_split_share_adjustment_contract(self) -> None:
        sys.path.insert(0, str(ROOT / "src"))
        from alpha_engine.accounting import apply_corporate_action
        from alpha_engine.types import CorporateAction, Position

        action = CorporateAction(
            "split-test", "AAA", date(2024, 1, 2), datetime(2024, 1, 2, tzinfo=timezone.utc),
            "split", factor=2,
        )
        positions, cash = apply_corporate_action(
            {"AAA": Position("AAA", 10, 100)}, 1000, action, 50
        )
        self.assertEqual(positions["AAA"].shares, 20)
        self.assertEqual(cash, 1000)

    def test_exposure_is_from_original_holdings_and_bounded_by_observed_names(self) -> None:
        self.assertAlmostEqual(self.exposure.active_positions.mean(), 16.728493150684933, places=8)
        self.assertEqual(int(self.exposure.active_positions.max()), 20)
        self.assertEqual(float(self.exposure.gross_exposure.max()), 1.0040000000000002)

    def test_forward_signal_horizons_and_spy_are_aligned(self) -> None:
        self.assertEqual(set(self.signal_daily.horizon), {1, 5, 10, 20, 60})
        self.assertFalse(self.signal_daily.spy_forward_return.isna().any())
        self.assertTrue((self.signal.date <= pd.Timestamp("2024-12-31")).all())

    def test_signal_score_matches_recorded_original_formula(self) -> None:
        sample = self.signal.iloc[100]
        expected = 0.6 * sample.z12 + 0.4 * sample.z6
        self.assertAlmostEqual(sample.score, expected, places=12)
        self.assertEqual(self.manifest["phase_6_signal_analysis"]["signal_date_range"]["last"], "2024-12-30")

    def test_cost_scenarios_are_separate_and_invalid_paths_fail_closed(self) -> None:
        self.assertEqual(tuple(self.costs.cost_scenario_bps_per_open_fill), (0, 2, 5, 10, 20, 40))
        invalid = self.costs.loc[self.costs.cagr.isna()]
        self.assertEqual(set(invalid.cost_scenario_bps_per_open_fill), {20, 40})
        self.assertTrue(invalid.path_status.eq("INVALID_STATIC_OVERLAY_NAV_NON_POSITIVE").all())

    def test_no_2025_2026_inputs_were_used(self) -> None:
        self.assertFalse(self.manifest["preservation"]["later_2025_2026_data_used"])
        self.assertIn("not evidence for E001-LS", self.manifest["classification"])


if __name__ == "__main__":
    unittest.main()
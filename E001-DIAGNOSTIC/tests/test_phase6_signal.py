from pathlib import Path
import unittest

import pandas as pd
from scipy.stats import spearmanr


ROOT = Path(__file__).resolve().parents[2]
DIAGNOSTIC = Path(__file__).resolve().parents[1]


class MomentumSignalDiagnosticTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.daily = pd.read_csv(
            DIAGNOSTIC / "signal_daily_ic_and_forward_returns.csv", parse_dates=["date"]
        )
        cls.panel = pd.read_parquet(DIAGNOSTIC / "signal_panel.parquet")
        cls.summary = pd.read_csv(DIAGNOSTIC / "signal_ic_summary.csv")

    def test_only_requested_forward_horizons_are_emitted(self) -> None:
        self.assertEqual(set(self.daily.horizon), {1, 5, 10, 20, 60})

    def test_signal_and_outcome_dates_stay_inside_pinned_window(self) -> None:
        self.assertGreaterEqual(self.daily.date.min(), pd.Timestamp("1996-01-01"))
        self.assertLessEqual(self.daily.date.max(), pd.Timestamp("2024-12-31"))
        self.assertTrue((self.daily.selected_n == 20).all())

    def test_benchmark_is_present_and_aligned_for_every_signal_horizon(self) -> None:
        self.assertFalse(self.daily.spy_forward_return.isna().any())
        self.assertFalse(self.daily.top20_excess_vs_spy.isna().any())
        self.assertTrue(
            ((self.daily.top20_excess_vs_spy -
              (self.daily.top20_forward_return - self.daily.spy_forward_return)).abs() < 1e-12).all()
        )

    def test_rank_ic_matches_independent_same_date_spearman(self) -> None:
        row = self.daily.loc[self.daily.horizon.eq(1)].iloc[1000]
        horizon_col = "forward_1"
        cross_section = self.panel.loc[
            self.panel.date.eq(row.date), ["score", horizon_col]
        ].dropna()
        expected = spearmanr(cross_section.score, cross_section[horizon_col]).statistic
        self.assertAlmostEqual(row.rank_ic, expected, places=10)

    def test_tail_forward_returns_are_missing_not_filled(self) -> None:
        tail_dates = self.panel.loc[self.panel.date >= "2024-12-01"]
        self.assertTrue(tail_dates.forward_60.isna().any())
        self.assertTrue(tail_dates.forward_60.isna().all())

    def test_summary_has_one_row_for_every_horizon(self) -> None:
        self.assertEqual(set(self.summary.horizon), {1, 5, 10, 20, 60})
        self.assertTrue(self.summary.signal_dates.gt(0).all())


if __name__ == "__main__":
    unittest.main()
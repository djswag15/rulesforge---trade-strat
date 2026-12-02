from pathlib import Path
import sys
import unittest

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
DIAGNOSTIC = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(DIAGNOSTIC))
from phase7_robustness import metrics


class PerformanceRobustnessTests(unittest.TestCase):
    def test_exact_benchmark_alignment_and_known_drawdown(self) -> None:
        daily = pd.read_csv(ROOT / "results/E001-L-PROVISIONAL/daily_returns.csv", parse_dates=["date"])
        nav = pd.Series(daily.portfolio_nav.to_numpy(), index=daily.date)
        spy = pd.Series(daily.spy_nav.to_numpy(), index=daily.date)
        result = metrics(nav, spy)
        self.assertEqual(result["aligned_sessions"], 7300)
        self.assertEqual(result["start"], "1996-01-02")
        self.assertEqual(result["end"], "2024-12-31")
        self.assertAlmostEqual(result["maximum_drawdown"], -0.7131528188986032, places=10)

    def test_nonpositive_static_cost_nav_fails_closed(self) -> None:
        dates = pd.date_range("2020-01-01", periods=4, freq="B")
        nav = pd.Series([100.0, 80.0, -2.0, 4.0], index=dates)
        spy = pd.Series([100.0, 101.0, 102.0, 103.0], index=dates)
        result = metrics(nav, spy)
        self.assertEqual(result["path_status"], "INVALID_STATIC_OVERLAY_NAV_NON_POSITIVE")
        self.assertIsNone(result["cagr"])
        self.assertIsNone(result["maximum_drawdown"])

    def test_generated_sensitivity_has_all_scenarios_and_invalid_cases_flagged(self) -> None:
        sensitivity = pd.read_csv(DIAGNOSTIC / "cost_sensitivity_static_overlay.csv")
        self.assertEqual(tuple(sensitivity.cost_scenario_bps_per_open_fill), (0, 2, 5, 10, 20, 40))
        invalid = sensitivity.loc[sensitivity.cagr.isna()]
        self.assertTrue(set(invalid.cost_scenario_bps_per_open_fill).issubset({20, 40}))
        self.assertTrue(invalid.path_status.eq("INVALID_STATIC_OVERLAY_NAV_NON_POSITIVE").all())
        self.assertTrue(sensitivity.static_incremental_cost_overlay.all())


if __name__ == "__main__":
    unittest.main()
from __future__ import annotations

from pathlib import Path
import json

import duckdb
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd


ROOT = Path(__file__).resolve().parents[1]
ORIGINAL = ROOT / "results" / "E001-L-PROVISIONAL"
STAGED = ROOT / "sp500-data" / "data" / "snapshots" / "snapshot-2026-11" / "e001-l-provisional-1996-2024"
OUT = Path(__file__).resolve().parent
TOP_EPISODES = 5


def qpath(path: Path) -> str:
    return path.as_posix().replace("'", "''")


def load_daily() -> pd.DataFrame:
    daily = pd.read_csv(ORIGINAL / "daily_returns.csv", parse_dates=["date"])
    daily = daily.sort_values("date").reset_index(drop=True)
    if daily.date.duplicated().any():
        raise ValueError("original daily return file contains duplicate dates")
    if daily[["portfolio_nav", "spy_nav"]].isna().any().any():
        raise ValueError("daily NAV contains missing values")
    daily["strategy_drawdown"] = daily.portfolio_nav / daily.portfolio_nav.cummax() - 1
    daily["spy_drawdown"] = daily.spy_nav / daily.spy_nav.cummax() - 1
    daily["underwater_equity"] = daily.portfolio_nav / daily.portfolio_nav.cummax()
    daily["spy_underwater_equity"] = daily.spy_nav / daily.spy_nav.cummax()
    daily["strategy_12m_return"] = daily.portfolio_nav / daily.portfolio_nav.shift(252) - 1
    daily["spy_12m_return"] = daily.spy_nav / daily.spy_nav.shift(252) - 1
    daily["strategy_rolling_volatility_252d"] = (
        daily.portfolio_return.rolling(252, min_periods=126).std(ddof=1) * np.sqrt(252)
    )
    daily["spy_rolling_volatility_252d"] = (
        daily.spy_return.rolling(252, min_periods=126).std(ddof=1) * np.sqrt(252)
    )
    rolling_mean = daily.portfolio_return.rolling(252, min_periods=126).mean()
    daily["strategy_rolling_sharpe_252d"] = (
        rolling_mean * 252 / (daily.portfolio_return.rolling(252, min_periods=126).std(ddof=1) * np.sqrt(252))
    )
    rolling_spy_mean = daily.spy_return.rolling(252, min_periods=126).mean()
    daily["spy_rolling_sharpe_252d"] = (
        rolling_spy_mean * 252 / (daily.spy_return.rolling(252, min_periods=126).std(ddof=1) * np.sqrt(252))
    )
    return daily


def drawdown_cycles(nav: pd.Series) -> list[dict]:
    values = nav.to_numpy(dtype=float)
    dates = pd.DatetimeIndex(nav.index)
    if len(values) == 0:
        return []
    episodes: list[dict] = []
    peak_index = 0
    index = 1
    while index < len(values):
        if values[index] >= values[peak_index]:
            peak_index = index
            index += 1
            continue
        peak_value = values[peak_index]
        trough_index = index
        cursor = index + 1
        while cursor < len(values) and values[cursor] < peak_value:
            if values[cursor] < values[trough_index]:
                trough_index = cursor
            cursor += 1
        recovery_index = cursor if cursor < len(values) else None
        episodes.append({
            "peak_index": peak_index,
            "trough_index": trough_index,
            "recovery_index": recovery_index,
            "peak_date": dates[peak_index],
            "trough_date": dates[trough_index],
            "recovery_date": dates[recovery_index] if recovery_index is not None else pd.NaT,
            "peak_nav": float(peak_value),
            "trough_nav": float(values[trough_index]),
            "drawdown": float(values[trough_index] / peak_value - 1),
            "recovery_trading_days": int(recovery_index - peak_index) if recovery_index is not None else None,
            "trough_trading_days": int(trough_index - peak_index),
            "still_underwater_at_end": recovery_index is None,
        })
        if recovery_index is None:
            break
        peak_index = recovery_index
        index = recovery_index + 1
    return episodes


def ticker_contributions(daily: pd.DataFrame) -> pd.DataFrame:
    positions_path = qpath(OUT / "daily_positions_from_holdings.csv")
    prices_path = qpath(STAGED / "prices.parquet")
    equity_path = qpath(ORIGINAL / "equity.csv")
    con = duckdb.connect()
    query = f"""
        WITH active_tickers AS (
            SELECT DISTINCT ticker FROM read_csv_auto('{positions_path}', header=true)
        ),
        calendar AS (
            SELECT date::DATE AS date FROM read_csv_auto('{equity_path}', header=true)
        ),
        price_returns AS (
            SELECT p.ticker, p.date::DATE AS date,
                   p.adj_close / lag(p.adj_close) OVER (PARTITION BY p.ticker ORDER BY p.date) - 1 AS return
            FROM read_parquet('{prices_path}') p
            JOIN active_tickers t ON t.ticker = p.ticker
        ),
        weight_grid AS (
            SELECT c.date, t.ticker, coalesce(h.weight, 0) AS weight
            FROM calendar c CROSS JOIN active_tickers t
            LEFT JOIN read_csv_auto('{positions_path}', header=true) h
              ON h.date::DATE = c.date AND h.ticker = t.ticker
        ),
        weighted AS (
            SELECT date, ticker, weight,
                   lag(weight) OVER (PARTITION BY ticker ORDER BY date) AS previous_weight
            FROM weight_grid
        ),
        navs AS (
            SELECT date::DATE AS date, strategy AS nav,
                   lag(strategy) OVER (ORDER BY date) AS previous_nav
            FROM read_csv_auto('{equity_path}', header=true)
        )
        SELECT w.date, w.ticker, w.previous_weight, r.return AS security_return,
               n.previous_nav,
               w.previous_weight * r.return * n.previous_nav AS estimated_dollar_contribution
        FROM weighted w
        JOIN price_returns r ON r.date = w.date AND r.ticker = w.ticker
        JOIN navs n ON n.date = w.date
        WHERE w.previous_weight IS NOT NULL AND w.previous_weight <> 0
          AND r.return IS NOT NULL AND n.previous_nav IS NOT NULL
        ORDER BY w.date, w.ticker
    """
    result = con.execute(query).fetchdf()
    result["date"] = pd.to_datetime(result.date)
    result.to_csv(OUT / "ticker_daily_contributions_estimated.csv", index=False)
    return result


def analyze_episodes(daily: pd.DataFrame, contributions: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    daily = daily.merge(
        pd.read_csv(OUT / "daily_exposure.csv", parse_dates=["date"]),
        on="date",
        how="left",
        suffixes=("", "_exposure"),
        validate="one_to_one",
    )
    cycles = drawdown_cycles(daily.set_index("date").portfolio_nav)
    cycles = sorted(cycles, key=lambda row: row["drawdown"])[:TOP_EPISODES]
    episode_rows = []
    attribution_rows = []
    for rank, episode in enumerate(cycles, start=1):
        peak_i = episode["peak_index"]
        trough_i = episode["trough_index"]
        peak = daily.iloc[peak_i]
        trough = daily.iloc[trough_i]
        spy_return = float(trough.spy_nav / peak.spy_nav - 1)
        episode_id = f"DD{rank:02d}"
        episode_rows.append({
            "episode_id": episode_id,
            "rank_by_severity": rank,
            "peak_date": episode["peak_date"],
            "trough_date": episode["trough_date"],
            "recovery_date": episode["recovery_date"],
            "peak_nav": episode["peak_nav"],
            "trough_nav": episode["trough_nav"],
            "maximum_loss": episode["drawdown"],
            "recovery_trading_days": episode["recovery_trading_days"],
            "trough_trading_days": episode["trough_trading_days"],
            "still_underwater_at_end": episode["still_underwater_at_end"],
            "spy_peak_to_trough_return": spy_return,
            "gross_exposure_at_peak": float(peak.gross_exposure),
            "net_exposure_at_peak": float(peak.net_exposure),
            "holdings_at_peak": int(peak.active_positions),
            "gross_exposure_at_trough": float(trough.gross_exposure),
            "net_exposure_at_trough": float(trough.net_exposure),
            "holdings_at_trough": int(trough.active_positions),
            "sector_attribution": "unavailable: no point-in-time sector data in the pinned release",
        })
        window = contributions.loc[
            (contributions.date > episode["peak_date"])
            & (contributions.date <= episode["trough_date"])
        ]
        security = window.groupby("ticker", as_index=False).estimated_dollar_contribution.sum()
        security = security.sort_values("estimated_dollar_contribution")
        for side, subset in (
            ("largest_loss", security.head(10)),
            ("largest_gain", security.tail(10).sort_values("estimated_dollar_contribution", ascending=False)),
        ):
            for position, row in enumerate(subset.itertuples(index=False), start=1):
                attribution_rows.append({
                    "episode_id": episode_id,
                    "peak_date": episode["peak_date"],
                    "trough_date": episode["trough_date"],
                    "side": side,
                    "rank": position,
                    "ticker": row.ticker,
                    "estimated_dollar_contribution": float(row.estimated_dollar_contribution),
                    "attribution_method": "approximate lagged rounded holdings weight x adjusted-close return x prior NAV",
                })
    return pd.DataFrame(episode_rows), pd.DataFrame(attribution_rows)


def make_plots(daily: pd.DataFrame) -> None:
    plt.style.use("seaborn-v0_8-whitegrid")
    fig, axis = plt.subplots(figsize=(12, 6))
    axis.plot(daily.date, daily.portfolio_nav / daily.portfolio_nav.iloc[0], label="E001-L-PROVISIONAL")
    axis.plot(daily.date, daily.spy_nav / daily.spy_nav.iloc[0], label="SPY")
    axis.set_yscale("log")
    axis.set_title("Equity Curves: Strategy vs SPY")
    axis.set_ylabel("Growth of $1 (log scale)")
    axis.legend()
    fig.tight_layout()
    fig.savefig(OUT / "strategy_vs_spy_equity.png", dpi=140)
    plt.close(fig)

    fig, axis = plt.subplots(figsize=(12, 4))
    axis.plot(daily.date, daily.strategy_drawdown, label="Strategy")
    axis.plot(daily.date, daily.spy_drawdown, label="SPY", alpha=0.8)
    axis.set_title("Drawdown Series")
    axis.set_ylabel("Drawdown")
    axis.legend()
    fig.tight_layout()
    fig.savefig(OUT / "drawdown_series.png", dpi=140)
    plt.close(fig)

    fig, axis = plt.subplots(figsize=(12, 4))
    axis.plot(daily.date, daily.underwater_equity, label="Strategy")
    axis.plot(daily.date, daily.spy_underwater_equity, label="SPY", alpha=0.8)
    axis.set_title("Underwater Equity Curve")
    axis.set_ylabel("Fraction of prior peak NAV")
    axis.legend()
    fig.tight_layout()
    fig.savefig(OUT / "underwater_equity.png", dpi=140)
    plt.close(fig)

    fig, axis = plt.subplots(figsize=(12, 4))
    axis.plot(daily.date, daily.strategy_12m_return, label="Strategy")
    axis.plot(daily.date, daily.spy_12m_return, label="SPY", alpha=0.8)
    axis.axhline(0, color="black", linewidth=0.8)
    axis.set_title("Rolling 12-Month Returns")
    axis.legend()
    fig.tight_layout()
    fig.savefig(OUT / "rolling_12m_returns.png", dpi=140)
    plt.close(fig)

    fig, axes = plt.subplots(2, 1, figsize=(12, 7), sharex=True)
    axes[0].plot(daily.date, daily.strategy_rolling_volatility_252d, label="Strategy")
    axes[0].plot(daily.date, daily.spy_rolling_volatility_252d, label="SPY", alpha=0.8)
    axes[0].set_title("Rolling 252-Session Annualized Volatility")
    axes[0].legend()
    axes[1].plot(daily.date, daily.strategy_rolling_sharpe_252d, label="Strategy")
    axes[1].plot(daily.date, daily.spy_rolling_sharpe_252d, label="SPY", alpha=0.8)
    axes[1].set_title("Rolling 252-Session Sharpe")
    axes[1].legend()
    fig.tight_layout()
    fig.savefig(OUT / "rolling_volatility_sharpe.png", dpi=140)
    plt.close(fig)


def main() -> None:
    daily = load_daily()
    daily.to_csv(OUT / "drawdown_series.csv", index=False)
    contributions = ticker_contributions(daily)
    episodes, attribution = analyze_episodes(daily, contributions)
    episodes.to_csv(OUT / "drawdown_episodes.csv", index=False)
    attribution.to_csv(OUT / "drawdown_security_attribution_estimated.csv", index=False)
    make_plots(daily)

    lines = [
        "# Phase 3: Drawdown Forensics",
        "",
        "Episodes are contiguous underwater cycles: a peak is the prior NAV high, trough is the minimum NAV before recovery, and recovery is recorded only when NAV returns to that peak. No recovery date is inferred beyond 2024-12-31.",
        "Ticker attribution is an estimate using prior-day holdings weights rounded to four decimals multiplied by adjusted-close returns and prior NAV. It does not repair the qbt share-quantity ledger defect. Sector attribution is unavailable because the pinned release has no point-in-time sector classification file.",
        "",
    ]
    for row in episodes.itertuples(index=False):
        recovery = "not recovered by sample end" if pd.isna(row.recovery_date) else str(pd.Timestamp(row.recovery_date).date())
        lines.extend([
            f"## {row.episode_id}: {pd.Timestamp(row.peak_date).date()} to {pd.Timestamp(row.trough_date).date()}",
            f"- Peak NAV ${row.peak_nav:,.2f}; trough NAV ${row.trough_nav:,.2f}; drawdown {row.maximum_loss:.2%}.",
            f"- Recovery: {recovery}; peak-to-recovery duration {row.recovery_trading_days if row.recovery_trading_days is not None else 'not observed'} trading days.",
            f"- SPY over the same peak-to-trough dates: {row.spy_peak_to_trough_return:.2%}.",
            f"- Gross/net exposure and holdings at peak: {row.gross_exposure_at_peak:.2%}/{row.net_exposure_at_peak:.2%}, {row.holdings_at_peak}; at trough: {row.gross_exposure_at_trough:.2%}/{row.net_exposure_at_trough:.2%}, {row.holdings_at_trough}.",
            "- Security contributors are in `drawdown_security_attribution_estimated.csv`; sector attribution is unavailable.",
            "",
        ])
    lines.extend([
        "## Method Limits",
        "- The strategy equity curve is reproduced from the original output, not recomputed.",
        "- Ticker contributions are approximate because the holdings weights are rounded and the qbt trade quantities do not reliably reconstruct dropped positions.",
        "- No regime or sector labels are added; unavailable data are not inferred.",
        "- `drawdown_series.csv` and `rolling_metrics` fields retain aligned daily values; companion PNGs visualize all requested curves.",
    ])
    (OUT / "DRAWDOWN_ATTRIBUTION.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(episodes.to_string(index=False))


if __name__ == "__main__":
    main()
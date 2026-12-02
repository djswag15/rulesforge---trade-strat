from __future__ import annotations

from pathlib import Path
import json

import duckdb
import pandas as pd


ROOT = Path(__file__).resolve().parents[1]
STAGED = ROOT / "sp500-data" / "data" / "snapshots" / "snapshot-2026-11" / "e001-l-provisional-1996-2024"
SNAPSHOT = ROOT / "sp500-data" / "data" / "snapshots" / "snapshot-2026-11"
OUT = Path(__file__).resolve().parent
START = "1996-01-01"
END = "2024-12-31"
WARMUP = "1995-01-01"
HORIZONS = (1, 5, 10, 20, 60)


def qpath(path: Path) -> str:
    return path.as_posix().replace("'", "''")


def run_analysis() -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, dict]:
    con = duckdb.connect()
    con.execute("SET memory_limit='6GB'")
    prices = qpath(SNAPSHOT / "prices.parquet")
    intervals = qpath(STAGED / "membership_intervals.parquet")
    recycled = qpath(STAGED / "recycled_tickers.csv")
    no_trade = pd.read_csv(STAGED / "no_trade_days.csv", parse_dates=["date"])
    con.register("no_trade_data", no_trade)
    tickers = con.execute(f"""
        SELECT DISTINCT ticker FROM read_parquet('{intervals}')
        WHERE start < DATE '{END}' AND ("end" IS NULL OR "end">DATE '{WARMUP}')
    """).fetchdf()
    con.register("universe_tickers", tickers)
    calendar = con.execute(f"""
        SELECT DISTINCT date::DATE AS date
        FROM read_parquet('{prices}')
        WHERE ticker='SPY' AND date BETWEEN DATE '{WARMUP}' AND DATE '{END}'
        ORDER BY date
    """).fetchdf()
    con.register("market_calendar", calendar)
    con.execute(f"CREATE TEMP TABLE recycled AS SELECT ticker FROM read_csv_auto('{recycled}',header=true)")

    con.execute(f"""
        CREATE TEMP TABLE signal_panel AS
        WITH dense_panel AS (
            SELECT c.date,t.ticker,p.adj_close,
                   lag(p.adj_close,21) OVER w AS price_t_minus_21,
                   lag(p.adj_close,252) OVER w AS price_t_minus_252,
                   lag(p.adj_close,126) OVER w AS price_t_minus_126,
                   lead(p.adj_close,1) OVER w AS price_t_plus_1,
                   lead(p.adj_close,5) OVER w AS price_t_plus_5,
                   lead(p.adj_close,10) OVER w AS price_t_plus_10,
                   lead(p.adj_close,20) OVER w AS price_t_plus_20,
                   lead(p.adj_close,60) OVER w AS price_t_plus_60
            FROM market_calendar c CROSS JOIN universe_tickers t
            LEFT JOIN read_parquet('{prices}') p
              ON p.date::DATE=c.date AND p.ticker=t.ticker
            WINDOW w AS (PARTITION BY t.ticker ORDER BY c.date)
        ),
        point_in_time AS (
            SELECT d.*
            FROM dense_panel d
            JOIN read_parquet('{intervals}') i
              ON i.ticker=d.ticker AND d.date>=i.start
             AND (i."end" IS NULL OR d.date<i."end")
            WHERE d.date BETWEEN DATE '{START}' AND DATE '{END}'
              AND d.adj_close>0
              AND NOT EXISTS (SELECT 1 FROM recycled r WHERE r.ticker=d.ticker)
              AND NOT EXISTS (
                  SELECT 1 FROM no_trade_data n
                  WHERE n.ticker=d.ticker AND n.date::DATE=d.date
              )
        ),
        raw_signals AS (
            SELECT date,ticker,adj_close,
                   price_t_minus_21/price_t_minus_252-1 AS raw_12_1,
                   price_t_minus_21/price_t_minus_126-1 AS raw_6_1,
                   price_t_plus_1/adj_close-1 AS forward_1,
                   price_t_plus_5/adj_close-1 AS forward_5,
                   price_t_plus_10/adj_close-1 AS forward_10,
                   price_t_plus_20/adj_close-1 AS forward_20,
                   price_t_plus_60/adj_close-1 AS forward_60
            FROM point_in_time
        ),
        zscores AS (
            SELECT *,
                   (raw_12_1-avg(raw_12_1) OVER(PARTITION BY date)) /
                     nullif(stddev_pop(raw_12_1) OVER(PARTITION BY date),0) AS z12,
                   (raw_6_1-avg(raw_6_1) OVER(PARTITION BY date)) /
                     nullif(stddev_pop(raw_6_1) OVER(PARTITION BY date),0) AS z6
            FROM raw_signals
        )
        SELECT date,ticker,raw_12_1,raw_6_1,coalesce(z12,0) AS z12,coalesce(z6,0) AS z6,
               0.6*coalesce(z12,0)+0.4*coalesce(z6,0) AS score,
               forward_1,forward_5,forward_10,forward_20,forward_60
        FROM zscores
        WHERE raw_12_1 IS NOT NULL AND raw_6_1 IS NOT NULL
    """)

    horizon_union = " UNION ALL ".join(
        f"SELECT date,ticker,score,{h} AS horizon,forward_{h} AS forward_return FROM signal_panel"
        for h in HORIZONS
    )
    benchmark_union = " UNION ALL ".join(
        f"SELECT date,{h} AS horizon,lead(adj_close,{h}) OVER(ORDER BY date)/adj_close-1 AS spy_return "
        f"FROM read_parquet('{prices}') WHERE ticker='SPY' AND date BETWEEN DATE '{START}' AND DATE '{END}'"
        for h in HORIZONS
    )
    con.execute(f"CREATE TEMP TABLE horizon_rows AS {horizon_union}")
    con.execute(f"CREATE TEMP TABLE benchmark_forward AS {benchmark_union}")
    con.execute("""
        CREATE TEMP TABLE ranked_rows AS
        WITH eligible AS (
            SELECT * FROM horizon_rows
            WHERE score IS NOT NULL AND forward_return IS NOT NULL
        ),
        ranks AS (
            SELECT *,
                   rank() OVER(PARTITION BY date,horizon ORDER BY score) +
                     (count(*) OVER(PARTITION BY date,horizon,score)-1)/2.0 AS score_average_rank,
                   rank() OVER(PARTITION BY date,horizon ORDER BY forward_return) +
                     (count(*) OVER(PARTITION BY date,horizon,forward_return)-1)/2.0 AS return_average_rank,
                   row_number() OVER(PARTITION BY date,horizon ORDER BY score DESC,ticker ASC) AS score_order
            FROM eligible
        )
        SELECT * FROM ranks
    """)
    daily = con.execute("""
        SELECT r.date,r.horizon,count(*) AS cross_section_n,
               corr(r.score_average_rank,r.return_average_rank) AS rank_ic,
               avg(CASE WHEN r.score_order<=20 AND r.score>0 THEN r.forward_return END) AS top20_forward_return,
               count(*) FILTER(WHERE r.score_order<=20 AND r.score>0) AS selected_n,
               avg(r.forward_return) AS cross_section_forward_return,
               max(b.spy_return) AS spy_forward_return,
               avg(CASE WHEN r.score_order<=20 AND r.score>0 THEN r.forward_return END)-max(b.spy_return) AS top20_excess_vs_spy
        FROM ranked_rows r
        LEFT JOIN benchmark_forward b ON b.date=r.date AND b.horizon=r.horizon
        GROUP BY r.date,r.horizon
        ORDER BY r.date,r.horizon
    """).fetchdf()
    daily["date"] = pd.to_datetime(daily.date)
    daily["year"] = daily.date.dt.year
    daily["positive_rank_ic"] = daily.rank_ic > 0
    daily.to_csv(OUT / "signal_daily_ic_and_forward_returns.csv", index=False)

    summary = daily.groupby("horizon", as_index=False).agg(
        signal_dates=("date","size"),
        mean_ic=("rank_ic","mean"),
        median_ic=("rank_ic","median"),
        ic_std=("rank_ic","std"),
        positive_ic_frequency=("positive_rank_ic","mean"),
        mean_top20_forward_return=("top20_forward_return","mean"),
        median_top20_forward_return=("top20_forward_return","median"),
        mean_cross_section_forward_return=("cross_section_forward_return","mean"),
        mean_spy_forward_return=("spy_forward_return","mean"),
        mean_top20_excess_vs_spy=("top20_excess_vs_spy","mean"),
    )
    summary["ic_information_ratio"] = summary.mean_ic / summary.ic_std
    summary.to_csv(OUT / "signal_ic_summary.csv", index=False)
    yearly = daily.groupby(["year","horizon"],as_index=False).agg(
        signal_dates=("date","size"),mean_ic=("rank_ic","mean"),
        positive_ic_frequency=("positive_rank_ic","mean"),
        mean_top20_forward_return=("top20_forward_return","mean"),
        mean_spy_forward_return=("spy_forward_return","mean"),
        mean_top20_excess_vs_spy=("top20_excess_vs_spy","mean"),
    )
    yearly.to_csv(OUT / "signal_ic_by_year.csv", index=False)
    con.execute(f"COPY (SELECT * FROM signal_panel ORDER BY date,ticker) TO '{qpath(OUT / 'signal_panel.parquet')}' (FORMAT PARQUET,COMPRESSION ZSTD)")
    long_forward = con.execute("""
        SELECT date AS signal_date,ticker AS symbol,score,
               forward_1,forward_5,forward_10,forward_20,forward_60
        FROM (
            SELECT *,row_number() OVER(PARTITION BY date ORDER BY score DESC,ticker ASC) AS n
            FROM signal_panel WHERE score>0
        ) WHERE n<=20 ORDER BY date,symbol
    """).fetchdf()
    long_forward.to_csv(OUT / "signal_long_portfolio_forward_returns.csv",index=False)
    facts = {
        "signal_formula": "score=0.6*z(P[t-21]/P[t-252]-1)+0.4*z(P[t-21]/P[t-126]-1)",
        "universe": "membership_intervals [start,end), recycled labels removed, no-trade signal date excluded",
        "horizons_sessions": list(HORIZONS),
        "signal_rows": int(con.execute("SELECT count(*) FROM signal_panel").fetchone()[0]),
        "daily_date_horizon_rows": int(len(daily)),
        "horizon_policy": "Forward horizon counts SPY market sessions; missing endpoint adjusted closes are excluded, never forward-filled.",
        "spy_aligned": True,
        "point_in_time_signal": True,
        "sector_or_regime_breakdown": "Unavailable; no verified PIT sector dataset or predeclared regime definition in pinned snapshot.",
    }
    return daily, summary, yearly, facts


def main() -> None:
    daily, summary, yearly, facts = run_analysis()
    (OUT / "phase6_signal_summary.json").write_text(
        json.dumps(facts,indent=2,sort_keys=True)+"\n",encoding="utf-8"
    )
    lines = [
        "# Phase 6: Momentum Signal Predictive Diagnostics",
        "",
        "The score is the actual E001 implementation from the pinned qbt runner: 60% z-score of `adj_close[t-21] / adj_close[t-252] - 1` plus 40% z-score of `adj_close[t-21] / adj_close[t-126] - 1`. Rolling price history is calculated first, then rows are filtered to the date-specific membership intervals, recycled-label exclusions, and no-trade dates. Forward endpoints use exact SPY market-session offsets; missing adjusted closes are not filled.",
        "",
        "## Cross-sectional rank IC and top-20 forward returns",
        "",
        "| Horizon | Signal dates | Mean IC | Median IC | IC std | IC IR | Positive IC | Mean top-20 return | Mean SPY return | Mean excess |",
        "|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for row in summary.itertuples(index=False):
        lines.append(
            f"| {row.horizon} | {row.signal_dates} | {row.mean_ic:.4f} | {row.median_ic:.4f} | {row.ic_std:.4f} | "
            f"{row.ic_information_ratio:.3f} | {row.positive_ic_frequency:.1%} | {row.mean_top20_forward_return:.3%} | "
            f"{row.mean_spy_forward_return:.3%} | {row.mean_top20_excess_vs_spy:.3%} |"
        )
    lines.extend([
        "",
        "## Interpretation limits",
        "- Forward returns overlap for horizons above one session; daily IC observations are serially dependent. The IC information ratio is descriptive, not a significance test.",
        "- Top-20 returns are equal-weighted by signal date and do not subtract execution costs; they are predictive diagnostics, not portfolio backtest returns.",
        "- SPY returns are aligned to the same signal dates and exact forward-session endpoints.",
        "- Sector and market-regime breakdowns are unavailable from the pinned release without verified point-in-time sector classifications and a predeclared regime definition.",
        "- The IC panel is chronological and uses point-in-time membership at each signal date. Data discrepancies cannot be mapped because detailed verification exception files are absent.",
        "",
        "Artifacts: `signal_panel.parquet`, `signal_daily_ic_and_forward_returns.csv`, `signal_ic_summary.csv`, `signal_ic_by_year.csv`, `signal_long_portfolio_forward_returns.csv`, and `phase6_signal_summary.json`.",
    ])
    (OUT / "MOMENTUM_SIGNAL_ANALYSIS.md").write_text("\n".join(lines)+"\n",encoding="utf-8")
    print(summary.to_string(index=False))


if __name__ == "__main__":
    main()
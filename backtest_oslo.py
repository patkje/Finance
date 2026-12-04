"""Oslo Børs backtest of the oversold scanner's triggers, run by .github/workflows/backtest_oslo.yml.

Question: when one of the scanner's triggers fired on an OBX stock (tickers/oslo.csv), was the
stock up 31 calendar days later (the personal-dealing lock), in raw NOK terms and versus OSEBX?

Uses the same trigger logic as backtest.py (find_events), with OSEBX as every stock's benchmark
and the 20-day traded-value filter in NOK m (Rules!B26). Adds:
  - r31 / x31: raw and OSEBX-excess return from the trigger-day close to the first close on or
    after trigger date + 31 calendar days,
  - a baseline: the same 31-day return measured from every stock-day, so the signal can be
    compared with simply holding a random OBX stock for 31 days.

Writes data/backtest/oslo_summary.md and data/backtest/oslo_events.csv.
Does not touch backtest.py, its outputs, or the daily job.

Usage:  python backtest_oslo.py [--years 10] [--earnings-budget 300] [--min-tv-nok-m 20]
"""

import argparse
import datetime as dt
import math
import os

import numpy as np
import pandas as pd

ap = argparse.ArgumentParser()
ap.add_argument("--years", type=int, default=10)
ap.add_argument("--earnings-budget", type=float, default=300)
ap.add_argument("--min-tv-nok-m", type=float, default=20.0)
ARGS, _ = ap.parse_known_args()
os.environ["PRICE_PERIOD"] = f"{ARGS.years}y"
os.environ.setdefault("PRICE_DEADLINE_SEC", "900")

import backtest as bt  # noqa: E402  (sets up fetch with the period above)
import fetch           # noqa: E402

OUT = fetch.DATA / "backtest"
HOLD_DAYS = 31


def add_31d(ev: pd.DataFrame, close: pd.DataFrame, bench: str) -> pd.DataFrame:
    idx = close.index
    r31, x31, exit_dates = [], [], []
    for rec in ev.itertuples():
        d = pd.Timestamp(rec.date)
        i = idx.get_loc(d)
        j = idx.searchsorted(d + pd.Timedelta(days=HOLD_DAYS))
        if j >= len(idx):
            r31.append(np.nan); x31.append(np.nan); exit_dates.append("")
            continue
        s, b = close[rec.ticker], close[bench]
        raw = s.iloc[j] / s.iloc[i] - 1
        braw = b.iloc[j] / b.iloc[i] - 1
        beta = 1.0 if pd.isna(rec.beta) else rec.beta
        r31.append(raw); x31.append(raw - beta * braw); exit_dates.append(idx[j].date().isoformat())
    ev = ev.copy()
    ev["exit_31d"], ev["r31"], ev["x31"] = exit_dates, r31, x31
    return ev


def baseline_31d(close: pd.DataFrame, stocks, bench: str) -> tuple[pd.Series, pd.Series]:
    """31-calendar-day raw and simple excess (beta 1) return from every stock-day after the first year."""
    idx = close.index
    j = idx.searchsorted(idx + pd.Timedelta(days=HOLD_DAYS))
    ok = j < len(idx)
    raw_all, ex_all = [], []
    b = close[bench].to_numpy()
    bret = np.full(len(idx), np.nan)
    bret[ok] = b[j[ok]] / b[ok] - 1
    for t in stocks:
        s = close[t].to_numpy()
        r = np.full(len(idx), np.nan)
        r[ok] = s[j[ok]] / s[ok] - 1
        r[:252] = np.nan
        raw_all.append(r); ex_all.append(r - bret)
    return pd.Series(np.concatenate(raw_all)).dropna(), pd.Series(np.concatenate(ex_all)).dropna()


def pct(x):
    return "" if pd.isna(x) else f"{x:+.1%}"


def summarise(ev, base_raw, base_ex, meta) -> str:
    st, tb = bt.stats, bt.table
    out = [f"# Oslo Børs oversold-trigger backtest ({dt.date.today().isoformat()})", "",
           f"Universe: {meta['n_stocks']} current OBX members (tickers/oslo.csv), prices {meta['start']} to "
           f"{meta['end']} in NOK, benchmark {meta['bench']}. Earnings dates for {meta['n_earn']} stocks. "
           f"Events: one per stock per trigger per {bt.COOLDOWN} sessions, 20-day traded value >= "
           f"NOK {meta['min_tv']:.0f}m, first year of each stock skipped (signals need history).", "",
           "Cells: mean / median / share positive / t-stat / n.", "",
           "- **r31** = raw NOK return from the trigger-day close to the first close 31+ calendar days later "
           "(the earliest a profit sale is allowed).",
           "- **x31** = r31 minus beta x OSEBX over the same window. x21/x63 = same, 21/63 sessions.", "",
           "**Caveats:** today's members only (survivorship bias flatters rebounds); small sample, so treat "
           "t-stats loosely (events on the same day are correlated); many names track oil, freight, "
           "salmon or aluminium; closes only, no costs or dividends beyond Yahoo's adjustment.", "",
           "## 0. Baseline: any OBX stock on any day, held 31 days",
           "| | r31 | 31d excess vs OSEBX (beta 1) |", "|---|---|---|",
           f"| all stock-days | {st(base_raw)} | {st(base_ex)} |", "",
           "## 1. By trigger (entry at trigger-day close)",
           tb(ev, ["trigger"], ["r31", "x31", "x21", "x63"]), "",
           "## 2. By trigger and earnings (earnings in the 5 sessions up to the trigger)",
           tb(ev[ev.earnings != "unknown"], ["trigger", "earnings"], ["r31", "x31"]), "",
           "## 3. By sector", tb(ev, ["sector"], ["r31", "x31"]), "",
           "## 4. By ticker (all triggers pooled; a fall can fire several triggers)",
           tb(ev.drop_duplicates(["ticker", "date"]), ["ticker"], ["r31", "x31"]), "",
           "## 5. By year (all triggers, one row per stock-date)",
           tb(ev.drop_duplicates(["ticker", "date"]), ["year"], ["r31", "x31"]), "",
           *bt.filter_sections(ev, ["r31", "x31", "x63"], start=6),
           "## 10. Every event (newest first)",
           "| date | ticker | trigger | 1d | 5d | resid z5d | from 200d | earnings | exit | r31 | x31 |",
           "|---|---|---|---|---|---|---|---|---|---|---|"]
    for r in ev.sort_values(["date", "ticker"], ascending=[False, True]).itertuples():
        out.append(f"| {r.date} | {r.ticker} | {r.trigger} | {pct(r.chg_1d)} | {pct(r.chg_5d)} | "
                   f"{'' if pd.isna(r.resid_z_5d) else f'{r.resid_z_5d:.1f}'} | {pct(r.d200)} | {r.earnings} | "
                   f"{r.exit_31d} | {pct(r.r31)} | {pct(r.x31)} |")
    return "\n".join(out) + "\n"


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    bt.MIN_TV_M = ARGS.min_tv_nok_m
    uni = pd.read_csv(fetch.ROOT / "tickers" / "oslo.csv")
    tickers = uni["ticker"].tolist()
    close, vol, high, low = fetch.download_prices(tickers + fetch.OSLO_BENCH_CANDIDATES)
    bench = next((b for b in fetch.OSLO_BENCH_CANDIDATES
                  if b in close.columns and close[b].notna().sum() > 500), None)
    if bench is None:
        raise SystemExit("no OSEBX/OBX benchmark history from Yahoo")
    stocks = [t for t in tickers if t in close.columns]
    keep = stocks + [bench]
    # Oslo calendar only: drop rows where the benchmark has no close
    rows = close[bench].notna()
    close, vol, high, low = (x.loc[rows, keep] for x in (close, vol, high, low))
    sector_of = {t: bench for t in stocks}
    earn = bt.earnings_dates(stocks, ARGS.earnings_budget) if ARGS.earnings_budget > 0 else {}
    ev = bt.find_events(close, vol, high, low, sector_of, earn)
    if ev.empty:
        raise SystemExit("no events")
    ev = add_31d(ev, close, bench)
    ev["sector"] = ev["ticker"].map(dict(zip(uni.ticker, uni.sector)))
    base_raw, base_ex = baseline_31d(close, stocks, bench)
    ev.to_csv(OUT / "oslo_events.csv", index=False, float_format="%.5g")
    meta = {"n_stocks": len(stocks), "n_earn": len(earn), "bench": bench, "min_tv": ARGS.min_tv_nok_m,
            "start": close.index.min().date().isoformat(), "end": close.index.max().date().isoformat()}
    (OUT / "oslo_summary.md").write_text(summarise(ev, base_raw, base_ex, meta))
    fetch.log(f"oslo backtest: {len(ev)} events, {len(stocks)} stocks, bench {bench}")


if __name__ == "__main__":
    main()

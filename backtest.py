"""Backtest of the oversold scanner's price triggers, run by .github/workflows/backtest.yml.

Question: after a sharp fall, what happens over the next 1-3 months (the holding period the
31-day personal-dealing lock forces), and does it depend on
  - which trigger fired (old fixed % triggers vs volatility-scaled residual triggers),
  - whether the fall came with an earnings report (information) or not,
  - how extreme the fall was in sigma terms,
  - entering at the close of the trigger day vs 3 sessions later,
  - a fixed -12% stop vs a volatility-scaled stop?

Writes data/backtest/summary.md and data/backtest/events.csv.gz.

Caveats (also printed in the summary):
  - Survivorship bias: the universe is today's index members, so stocks that fell and were
    later removed are missing. This flatters every rebound number; compare groups, not levels.
  - Earnings dates come from Yahoo and are patchy before ~2018; "unknown" is reported separately.
  - Closes only, no costs. Overlapping events across stocks on the same day are correlated,
    so t-stats are optimistic.

Usage:  python backtest.py [--years 10] [--limit N] [--earnings-budget 1500]
"""

import argparse
import datetime as dt
import math
import os
import time
from pathlib import Path

os.environ.setdefault("PRICE_PERIOD", "10y")
os.environ.setdefault("PRICE_DEADLINE_SEC", "2400")

import numpy as np   # noqa: E402
import pandas as pd  # noqa: E402

import fetch         # noqa: E402
import signals       # noqa: E402

OUT = fetch.DATA / "backtest"
HORIZONS = (5, 21, 42, 63)
COOLDOWN = 63
MIN_TV_M = 20.0
FIXED_STOP = -0.12
# entry timing and exits (section 13): wait up to ENTRY_WAIT sessions for a bullish signal; the
# 31-day profit-sale lock is LOCK sessions; trend exits look from the lock to MAX_SHORT / MAX_LONG
TIMING_TRIGGERS = ("new_resid_z", "new_dd200_nospike")
ENTRY_WAIT = 10
LOCK = 21
MAX_SHORT = 63
MAX_LONG = 252
ENTRIES = ("now", "macd", "sma20")
EXITS = ("h21", "h63", "sma20x", "sma50x", "trend200")
DELAY = 3


# ---------- rolling signals (vectorised versions of signals.py) ----------

def rolling_robust_vol(r: pd.DataFrame, window=60) -> pd.DataFrame:
    """Rolling std after clipping each day to median +/- 5 robust sigmas; lagged one day."""
    med = r.rolling(window, min_periods=40).median()
    mad = (r - med).abs().rolling(window, min_periods=40).median() * 1.4826
    clipped = r.clip(lower=med - 5 * mad, upper=med + 5 * mad, axis=None)
    return clipped.rolling(window, min_periods=40).std().shift(1)


def rolling_beta(rs: pd.DataFrame, rb: pd.DataFrame, window=120, gap=5):
    cov = rs.rolling(window, min_periods=60).cov(rb)
    var = rb.rolling(window, min_periods=60).var()
    beta = (cov / var).clip(0, 3).shift(gap)
    resid = rs - beta * rb
    idio = resid.rolling(window, min_periods=60).std().shift(gap)
    return beta, idio


def atr(close, high, low, n=14):
    prev = close.shift(1)
    tr = np.maximum(high - low, np.maximum((high - prev).abs(), (low - prev).abs()))
    return (tr.rolling(n).mean() / close)


# ---------- earnings dates ----------

def earnings_dates(tickers, budget_sec, log=fetch.log) -> dict:
    import yfinance as yf
    out, start = {}, time.time()
    for i, t in enumerate(tickers):
        if time.time() - start > budget_sec:
            log(f"earnings: budget reached after {i} tickers")
            break
        try:
            df = yf.Ticker(t).get_earnings_dates(limit=60)
            if df is not None and len(df):
                out[t] = pd.DatetimeIndex(pd.to_datetime(df.index).tz_localize(None).normalize()).unique()
        except Exception:  # noqa: BLE001
            pass
        time.sleep(0.3)
    log(f"earnings: dates for {len(out)}/{len(tickers)} tickers")
    return out


# ---------- events ----------

def find_events(close, vol, high, low, sector_of, earn) -> pd.DataFrame:
    rets = close.pct_change(fill_method=None)
    stocks = [t for t in close.columns if t in sector_of]
    bench = {t: sector_of[t] for t in stocks if sector_of[t] in close.columns}
    stocks = list(bench)
    rb = pd.DataFrame({t: rets[bench[t]] for t in stocks})
    cb = pd.DataFrame({t: close[bench[t]] for t in stocks})
    rs, cs = rets[stocks], close[stocks]

    v60 = rolling_robust_vol(rs)
    beta, idio = rolling_beta(rs, rb)
    chg1, chg5 = cs.pct_change(1, fill_method=None), cs.pct_change(5, fill_method=None)
    b1, b5 = cb.pct_change(1, fill_method=None), cb.pct_change(5, fill_method=None)
    resid5 = chg5 - beta * b5
    rz5 = resid5 / (idio * math.sqrt(5))
    z5 = chg5 / (v60 * math.sqrt(5))
    hi52 = cs.rolling(252, min_periods=200).max()
    dd52 = cs / hi52 - 1
    ma200 = cs.rolling(200, min_periods=150).mean()
    d200 = cs / ma200 - 1
    tv = (cs * vol[stocks]).rolling(20).mean() / 1e6
    a14 = atr(cs, high[stocks], low[stocks])
    # spike high: largest 10-session run-up in the 20 sessions before the running 52w high
    run10 = cs.pct_change(10, fill_method=None)
    at_high = cs >= hi52
    spike_at_high = (run10.rolling(21, min_periods=1).max() >= 0.40) & at_high
    last_spike = spike_at_high.astype(float).where(at_high).ffill().fillna(0).astype(bool)

    # filters (all known at the trigger-day close)
    vs = vol[stocks].astype(float).where(lambda x: x > 0)
    vbase = vs.shift(5).rolling(60, min_periods=40).mean()      # normal volume before the fall
    vr5 = vs.rolling(5, min_periods=4).mean() / vbase            # volume during the 5-day fall
    vr1 = vs / vbase                                             # trigger-day volume
    mom = cs.shift(21) / cs.shift(252) - 1                       # 12-1 month momentum

    liquid = tv >= MIN_TV_M
    triggers = {
        "old_fixed": (chg1 <= -0.10) | (chg5 <= -0.15),
        "new_resid_z": (rz5 <= -2.5) & (resid5 <= -0.08),
        "old_dd52": dd52 <= -0.35,
        "new_dd200_nospike": (d200 <= -0.25) & ~last_spike,
    }
    sma20, sma50 = cs.rolling(20).mean(), cs.rolling(50).mean()
    sma200 = cs.rolling(200, min_periods=150).mean()
    _, _, mhist = signals.macd_frame(cs)
    fwd = {h: cs.shift(-h) / cs - 1 for h in HORIZONS}
    fwdb = {h: cb.shift(-h) / cb - 1 for h in HORIZONS}
    idx = cs.index
    rows = []
    for trig, mask in triggers.items():
        mask = mask & liquid
        for t in stocks:
            m = mask[t].to_numpy()
            if not m.any():
                continue
            last = -10 ** 9
            for i in np.flatnonzero(m):
                if i - last < COOLDOWN or i < 252 or i + DELAY >= len(idx):
                    continue
                last = i
                d = idx[i]
                ed = earn.get(t)
                bt = beta.at[d, t]
                earn_react = np.nan
                if ed is None:
                    elabel = "unknown"
                else:
                    lo = idx[max(0, i - 5)]
                    inwin = ed[(ed >= lo) & (ed <= d)]
                    elabel = "earnings" if len(inwin) else "no_earnings"
                    if len(inwin):
                        # beta-adjusted reaction: close before the report to the close after it
                        # (reports can come before the open or after the close), capped at the trigger day
                        k = idx.searchsorted(inwin.max())
                        k0, k1 = max(0, k - 1), min(i, k + 1)
                        bb = 1.0 if pd.isna(bt) else bt
                        earn_react = ((cs[t].iloc[k1] / cs[t].iloc[k0] - 1)
                                      - bb * (cb[t].iloc[k1] / cb[t].iloc[k0] - 1))
                rec = {"trigger": trig, "ticker": t, "date": d.date().isoformat(), "year": d.year,
                       "chg_1d": chg1.at[d, t], "chg_5d": chg5.at[d, t], "z_5d_60": z5.at[d, t],
                       "resid_z_5d": rz5.at[d, t], "resid_5d": resid5.at[d, t], "dd52": dd52.at[d, t],
                       "d200": d200.at[d, t], "beta": bt, "atr": a14.at[d, t], "earnings": elabel,
                       "vol_ratio5": vr5.at[d, t], "vol_ratio1": vr1.at[d, t], "mom_12_1": mom.at[d, t],
                       "earn_react": earn_react}
                b = 1.0 if pd.isna(bt) else bt
                for h in HORIZONS:
                    rec[f"x{h}"] = fwd[h].at[d, t] - b * fwdb[h].at[d, t]
                    # delayed entry: buy DELAY sessions later, hold h sessions from then
                    j = i + DELAY
                    if j + h < len(idx):
                        p0, p1 = cs[t].iloc[j], cs[t].iloc[j + h]
                        q0, q1 = cb[t].iloc[j], cb[t].iloc[j + h]
                        rec[f"xd{h}"] = (p1 / p0 - 1) - b * (q1 / q0 - 1)
                # stops over 63 sessions, close-based, raw (not excess) return
                path = cs[t].iloc[i:i + 64] / cs[t].iloc[i] - 1
                if len(path) == 64:
                    for name, lvl in (("fixed", FIXED_STOP),
                                      ("atr", -min(0.5, 1.0 * (rec["atr"] or np.nan) * math.sqrt(21)))):
                        if pd.isna(lvl):
                            continue
                        hit = path[path <= lvl]
                        rec[f"stop_{name}_hit"] = bool(len(hit))
                        rec[f"stop_{name}_ret"] = float(hit.iloc[0]) if len(hit) else float(path.iloc[-1])
                    rec["raw63"] = float(path.iloc[-1])
                if trig in TIMING_TRIGGERS:
                    rec.update(entry_exit(i, cs[t].to_numpy(), cb[t].to_numpy(), b,
                                          {"macd": mhist[t].to_numpy(), "sma20": sma20[t].to_numpy(),
                                           "sma50": sma50[t].to_numpy(), "sma200": sma200[t].to_numpy()}))
                rows.append(rec)
    return pd.DataFrame(rows)


def entry_exit(i: int, c: np.ndarray, cb: np.ndarray, beta: float, ind: dict) -> dict:
    """Entry-timing and exit variants for one event at session i (closes, no costs).

    Entries: now = the trigger close; macd = the first close within ENTRY_WAIT sessions with the MACD
    histogram above zero; sma20 = the first close within ENTRY_WAIT sessions above the 20-day average.
    No signal in the window = no trade (wait_<entry> NaN). Exits, counted from the entry:
    h21 / h63 = fixed 21 / 63 sessions (21 ~ the 31-day lock); sma20x / sma50x = the first close below
    the 20 / 50-day average from session 21 on, else session 63 (profit-taking between 31 and ~90 days);
    trend200 = the first close below the 200-day average from session 21 on, else session 252 (long hold).
    Writes r_<entry>_<exit> (raw), x_<entry>_<exit> (minus beta x sector ETF), d_<entry>_<exit> (sessions).
    """
    n, out = len(c), {}
    for en in ENTRIES:
        e = None
        if en == "now":
            e = i
        else:
            for j in range(i, min(i + ENTRY_WAIT + 1, n)):
                ok = ind["macd"][j] > 0 if en == "macd" else c[j] > ind["sma20"][j]
                if ok:
                    e = j
                    break
        if e is None:
            out[f"wait_{en}"] = np.nan
            continue
        out[f"wait_{en}"] = e - i
        for ex in EXITS:
            k = None
            if ex in ("h21", "h63"):
                k = e + (LOCK if ex == "h21" else MAX_SHORT)
            else:
                line = {"sma20x": "sma20", "sma50x": "sma50", "trend200": "sma200"}[ex]
                last = e + (MAX_LONG if ex == "trend200" else MAX_SHORT)
                if last >= n:
                    continue
                k = last
                for j in range(e + LOCK, last + 1):
                    if c[j] < ind[line][j]:
                        k = j
                        break
            if k is None or k >= n:
                continue
            r = c[k] / c[e] - 1
            out[f"r_{en}_{ex}"] = r
            out[f"x_{en}_{ex}"] = r - beta * (cb[k] / cb[e] - 1)
            out[f"d_{en}_{ex}"] = k - e
    return out


# ---------- summary ----------

def stats(x: pd.Series) -> str:
    x = pd.to_numeric(x, errors="coerce").dropna()
    if len(x) < 5:
        return f"n={len(x)}"
    t = x.mean() / (x.std() / math.sqrt(len(x))) if x.std() > 0 else np.nan
    return f"{x.mean():+.1%} / {x.median():+.1%} / {(x > 0).mean():.0%} / t={t:.1f} / n={len(x)}"


def table(ev, by, cols):
    lines = ["| " + " | ".join(by) + " | " + " | ".join(cols) + " |",
             "|" + "---|" * (len(by) + len(cols))]
    for key, g in ev.groupby(by):
        key = key if isinstance(key, tuple) else (key,)
        lines.append("| " + " | ".join(map(str, key)) + " | " + " | ".join(stats(g[c]) for c in cols) + " |")
    return "\n".join(lines)


VOL_BINS = ([-np.inf, 1.25, 2.0, np.inf], ["1 normal (<1.25x)", "2 high (1.25-2x)", "3 very high (>=2x)"])
MOM_BINS = ([-np.inf, -0.2, 0.0, 0.2, np.inf], ["1 < -20%", "2 -20% to 0", "3 0 to +20%", "4 > +20%"])


def add_buckets(ev: pd.DataFrame) -> pd.DataFrame:
    """Filter buckets: volume during the 5-day fall vs the prior 60 sessions, 12-1 momentum,
    and the size of the earnings reaction (beta-adjusted, close before to close after the report)."""
    ev = ev.copy()
    ev["vol_bucket"] = pd.cut(ev["vol_ratio5"], VOL_BINS[0], labels=VOL_BINS[1])
    ev["mom_bucket"] = pd.cut(ev["mom_12_1"], MOM_BINS[0], labels=MOM_BINS[1])
    react = pd.to_numeric(ev["earn_react"], errors="coerce")
    ev["earn_bucket"] = np.select(
        [ev["earnings"] == "unknown", ev["earnings"] == "no_earnings", react <= -0.05, react.notna()],
        ["unknown", "1 no earnings in window", "3 earnings, reaction <= -5%", "2 earnings, reaction > -5%"],
        default="unknown")
    ev["mom_sign"] = np.where(ev["mom_12_1"] > 0, "12m winner", np.where(ev["mom_12_1"] <= 0, "12m loser", "n/a"))
    ev["vol_hi"] = np.where(ev["vol_ratio5"] >= 1.25, "high volume", np.where(ev["vol_ratio5"] < 1.25, "normal volume", "n/a"))
    return ev


def filter_sections(ev: pd.DataFrame, cols, start=7) -> list:
    ev = add_buckets(ev)
    n = start
    return [
        f"## {n}. Filter: volume during the 5-day fall vs normal (prior 60 sessions)",
        "Research: falls on heavy volume tend to continue, falls on normal volume tend to reverse.",
        table(ev, ["trigger", "vol_bucket"], cols), "",
        f"## {n + 1}. Filter: 12-1 month momentum before the fall",
        "Research: dips in long-term winners recover better than dips in long-term losers.",
        table(ev, ["trigger", "mom_bucket"], cols), "",
        f"## {n + 2}. Filter: earnings reaction (post-earnings drift)",
        "Research: big negative earnings reactions tend to keep drifting down. Historical estimate "
        "revisions are not available, so the beta-adjusted price reaction to the report is the proxy.",
        table(ev[ev.earn_bucket != "unknown"], ["trigger", "earn_bucket"], cols), "",
        f"## {n + 3}. Volume x momentum combined (main trigger and deep drawdown)",
        table(ev[ev.trigger.isin(["new_resid_z", "new_dd200_nospike"]) & (ev.mom_sign != "n/a")
                 & (ev.vol_hi != "n/a")], ["trigger", "mom_sign", "vol_hi"], cols), "",
    ]


def summarise(ev: pd.DataFrame, meta: dict) -> str:
    xc = [f"x{h}" for h in HORIZONS]
    ev = ev.copy()
    ev["z_bucket"] = pd.cut(ev["resid_z_5d"], [-np.inf, -5, -3.5, -2.5, np.inf],
                            labels=["< -5", "-5 to -3.5", "-3.5 to -2.5", "> -2.5"])
    out = [f"# Oversold trigger backtest ({dt.date.today().isoformat()})", "",
           f"Universe: {meta['n_stocks']} current members, prices {meta['start']} to {meta['end']}. "
           f"Earnings dates for {meta['n_earn']} stocks. Events: one per stock per trigger per {COOLDOWN} sessions, "
           f"20-day traded value >= ${MIN_TV_M:.0f}m.", "",
           "Cells: mean / median / share positive / t-stat / n of the forward return in excess of "
           "beta x sector ETF, entering at the trigger-day close.", "",
           "**Caveats:** survivorship bias (today's members only) flatters every rebound, so compare rows, "
           "not levels. Same-day events are correlated, so t-stats are optimistic. No costs.", "",
           "## 1. By trigger", table(ev, ["trigger"], xc), "",
           "## 2. By trigger and earnings (information vs no information)",
           table(ev[ev.earnings != "unknown"], ["trigger", "earnings"], xc), "",
           "## 3. Residual-z trigger by severity", table(ev[ev.trigger == "new_resid_z"], ["z_bucket"], xc), "",
           "## 4. Entry now vs 3 sessions later (21 and 63 sessions)",
           table(ev, ["trigger", "earnings"], ["x21", "xd21", "x63", "xd63"]), "",
           "## 5. Stops over 63 sessions (raw return, close-based)",
           "| trigger | no stop | fixed -12% | hit rate | 1x ATR x sqrt(21) | hit rate |", "|---|---|---|---|---|---|"]
    for trig, g in ev.groupby("trigger"):
        out.append(f"| {trig} | {stats(g.get('raw63'))} | {stats(g.get('stop_fixed_ret'))} | "
                   f"{pd.to_numeric(g.get('stop_fixed_hit'), errors='coerce').mean():.0%} | "
                   f"{stats(g.get('stop_atr_ret'))} | {pd.to_numeric(g.get('stop_atr_hit'), errors='coerce').mean():.0%} |")
    out += ["", "## 6. Stability by year (new residual-z trigger, 63 sessions)",
            table(ev[ev.trigger == "new_resid_z"], ["year"], ["x63"]), ""]
    out += filter_sections(ev, ["x21", "x63"], start=7)
    out += winner_dip_sections(ev, start=11)
    out += timing_section(ev, start=13)
    return "\n".join(out)


def timing_section(ev: pd.DataFrame, start=13) -> list:
    """Entry timing (now / MACD turn / close above the 20-day) x exit rule, for the two main triggers."""
    cols = [c for c in ev.columns if c.startswith("r_")]
    if not cols:
        return []
    lines = [f"## {start}. Entry timing and exits (31-day lock, profit-taking to ~90 days, long hold)",
             "Entries: now = trigger close; macd = first close within 10 sessions with the MACD histogram > 0; "
             "sma20 = first close within 10 sessions above the 20-day average (no signal = no trade). "
             "Exits from entry: h21/h63 fixed; sma20x/sma50x = first close below that average from session 21, "
             "else session 63; trend200 = first close below the 200-day from session 21, else session 252. "
             "Cells: raw return mean / median / share positive / n, then excess vs beta x sector ETF mean / median, "
             "then average sessions held. Closes, no costs, no stop.", ""]
    for label, sub in (("All years", ev), ("Without 2020", ev[ev["year"] != 2020])):
        lines += [f"**{label}**", "| trigger | entry | traded | exit | raw | excess | sessions |",
                  "|---|---|---|---|---|---|---|"]
        for trig in TIMING_TRIGGERS:
            g = sub[sub["trigger"] == trig]
            for en in ENTRIES:
                w = g.get(f"wait_{en}")
                traded = f"{w.notna().mean():.0%}, wait {w.mean():.1f}" if w is not None and len(g) else "n/a"
                for ex in EXITS:
                    r = pd.to_numeric(g.get(f"r_{en}_{ex}"), errors="coerce").dropna()
                    x = pd.to_numeric(g.get(f"x_{en}_{ex}"), errors="coerce").dropna()
                    dd = pd.to_numeric(g.get(f"d_{en}_{ex}"), errors="coerce").dropna()
                    if len(r) < 5:
                        continue
                    lines.append(f"| {trig} | {en} | {traded} | {ex} | {r.mean():+.1%} / {r.median():+.1%} / "
                                 f"{(r > 0).mean():.0%} / n={len(r)} | {x.mean():+.1%} / {x.median():+.1%} | "
                                 f"{dd.mean():.0f} |")
        lines.append("")
    return lines


def winner_dip_sections(ev: pd.DataFrame, start=11) -> list:
    """Deep drawdown in a 12-month winner, checked by year and without 2020, and the daily cap."""
    dd = ev[(ev.trigger == "new_dd200_nospike") & ev["mom_12_1"].notna()].copy()
    dd["winner"] = np.where(dd["mom_12_1"] > 0.2, "A winner (12-1 > +20%)", "B other")
    ex = dd[dd["year"] != 2020]
    dd["day_rank"] = dd.groupby("date")["d200"].rank(method="first")
    dd["rank_bucket"] = pd.cut(dd["day_rank"], [0, 2, 4, np.inf], labels=["1-2", "3-4", "5+"])
    n = start
    return [
        f"## {n}. Winner dip: deep drawdown in a 12-month winner",
        "All years, then without 2020 (the COVID crash supplies most winner-dip events).",
        table(dd, ["winner"], ["x21", "x42", "x63"]), "",
        table(ex, ["winner"], ["x21", "x42", "x63"]), "",
        table(ex[ex.earnings != "unknown"], ["winner", "earnings"], ["x21", "x63"]), "",
        table(dd, ["winner", "year"], ["x21", "x63"]), "",
        f"## {n + 1}. Deep drawdown: rank within the day (largest drawdown first)",
        "Tests the daily cap on new deep-drawdown names. All years, then without 2020.",
        table(dd, ["rank_bucket"], ["x21", "x63"]), "",
        table(dd[dd["year"] != 2020], ["rank_bucket"], ["x21", "x63"]), "",
    ]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--earnings-budget", type=float, default=1500)
    args = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    uni, _ = fetch.build_universe()
    stocks = uni[(uni["type"] == "Stock") & ~uni["ticker"].map(fetch.is_oslo)]  # US only for now
    if args.limit:
        stocks = stocks.head(args.limit)
    sector_of = {r.ticker: fetch.GICS_ETF.get(r.sector, "SPY") for r in stocks.itertuples()}
    tickers = list(sector_of) + sorted(set(fetch.GICS_ETF.values()) | {"SPY"})
    close, vol, high, low = fetch.download_prices(tickers)
    earn = earnings_dates(list(sector_of), args.earnings_budget) if args.earnings_budget > 0 else {}
    ev = find_events(close, vol, high, low, sector_of, earn)
    ev.to_csv(OUT / "events.csv.gz", index=False, float_format="%.5g")
    meta = {"n_stocks": len(sector_of), "n_earn": len(earn),
            "start": close.index.min().date().isoformat(), "end": close.index.max().date().isoformat()}
    (OUT / "summary.md").write_text(summarise(ev, meta) + "\n")
    fetch.log(f"backtest: {len(ev)} events written to {OUT}")


if __name__ == "__main__":
    main()

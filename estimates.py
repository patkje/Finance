"""Analyst estimates, valuation and insider buying from Yahoo, for the oversold scanner.

One Yahoo snapshot carries its own revision history: `eps_trend` holds the consensus EPS now and
7, 30, 60 and 90 days ago. So a single fetch on the day a stock falls is enough to compare the
price fall with the estimate change over the same window.

Each run fetches:
  1. every stock that tripped a loose trigger today (always), then
  2. the rest of the stock universe, oldest snapshot first, until ESTIMATES_BUDGET_SEC runs out.
Results go to data/estimates.csv (latest snapshot per ticker) and data/estimates_history.csv
(one dated row per fetch, so a stock's own forward P/E history builds up over time).
"""

import datetime as dt
import math
import os
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import numpy as np
import pandas as pd
import yfinance as yf

BUDGET_SEC = float(os.environ.get("ESTIMATES_BUDGET_SEC", 300))
WORKERS = 3                       # more parallel Yahoo calls trigger "Invalid Crumb" errors
INSIDER_DAYS = 30

COLS = ["ticker", "est_date", "eps_fy0", "eps_fy1", "eps_rev_7d_fy0", "eps_rev_30d_fy0",
        "eps_rev_7d_fy1", "eps_rev_30d_fy1", "eps_rev_90d_fy1", "rev_fy1", "rev_growth_fy1",
        "n_analysts", "forward_pe", "trailing_pe", "ev_ebitda", "ev_sales", "net_debt_ebitda",
        "earnings_date", "insider_buys_30d", "insider_buy_value_30d_m"]
HIST_COLS = ["date", "ticker", "eps_fy0", "eps_fy1", "forward_pe", "ev_ebitda", "ev_sales"]


def _num(x):
    try:
        x = float(x)
        return x if math.isfinite(x) else np.nan
    except (TypeError, ValueError):
        return np.nan


def _rev(cur, old):
    """Relative change in an estimate; uses |old| so a move from -1 to -0.5 counts as +50%."""
    cur, old = _num(cur), _num(old)
    if math.isnan(cur) or math.isnan(old) or old == 0:
        return np.nan
    return (cur - old) / abs(old)


def _cell(df, row, col):
    try:
        return df.loc[row, col]
    except (KeyError, AttributeError, TypeError):
        return np.nan


def fetch_one(t: str, today: dt.date) -> dict | None:
    tk = yf.Ticker(t)
    rec, got = {"ticker": t, "est_date": today.isoformat()}, False
    try:
        et = tk.get_eps_trend()
        if et is not None and len(et):
            got = True
            rec["eps_fy0"] = _num(_cell(et, "0y", "current"))
            rec["eps_fy1"] = _num(_cell(et, "+1y", "current"))
            for per, tag in (("0y", "fy0"), ("+1y", "fy1")):
                for col, days in (("7daysAgo", 7), ("30daysAgo", 30), ("90daysAgo", 90)):
                    key = f"eps_rev_{days}d_{tag}"
                    if key in COLS:
                        rec[key] = _rev(_cell(et, per, "current"), _cell(et, per, col))
    except Exception:  # noqa: BLE001
        pass
    try:
        re_ = tk.revenue_estimate
        if re_ is not None and len(re_):
            got = True
            rec["rev_fy1"] = _num(_cell(re_, "+1y", "avg"))
            rec["rev_growth_fy1"] = _num(_cell(re_, "+1y", "growth"))
            rec["n_analysts"] = _num(_cell(re_, "+1y", "numberOfAnalysts"))
    except Exception:  # noqa: BLE001
        pass
    try:
        info = tk.get_info() or {}
        if info:
            got = True
            rec["forward_pe"] = _num(info.get("forwardPE"))
            rec["trailing_pe"] = _num(info.get("trailingPE"))
            rec["ev_ebitda"] = _num(info.get("enterpriseToEbitda"))
            rec["ev_sales"] = _num(info.get("enterpriseToRevenue"))
            debt, cash, ebitda = (_num(info.get(k)) for k in ("totalDebt", "totalCash", "ebitda"))
            if not math.isnan(ebitda) and ebitda > 0:
                rec["net_debt_ebitda"] = (np.nan_to_num(debt) - np.nan_to_num(cash)) / ebitda
            ts = info.get("earningsTimestamp") or info.get("earningsTimestampStart")
            if ts:
                rec["earnings_date"] = dt.datetime.fromtimestamp(int(ts), dt.timezone.utc).date().isoformat()
    except Exception:  # noqa: BLE001
        pass
    try:
        ins = tk.insider_transactions
        if ins is not None and len(ins) and "Start Date" in ins:
            cutoff = pd.Timestamp(today - dt.timedelta(days=INSIDER_DAYS))
            recent = ins[pd.to_datetime(ins["Start Date"], errors="coerce") >= cutoff]
            text = recent.get("Text", pd.Series("", index=recent.index)).astype(str).str.lower()
            buys = recent[text.str.contains("purchase") | text.str.contains("buy")]
            rec["insider_buys_30d"] = int(len(buys))
            rec["insider_buy_value_30d_m"] = float(pd.to_numeric(buys.get("Value"), errors="coerce").sum()) / 1e6 \
                if len(buys) else 0.0
    except Exception:  # noqa: BLE001
        pass
    return rec if got else None


def refresh(priority: list[str], others: list[str], path: Path, hist_path: Path | None,
            log=print) -> tuple[pd.DataFrame, dict]:
    """Fetch priority tickers first, then others oldest-first, within BUDGET_SEC."""
    today = dt.date.today()
    old = pd.read_csv(path, dtype={"ticker": str}) if path.exists() else pd.DataFrame(columns=COLS)
    for c in COLS:
        if c not in old:
            old[c] = np.nan
    seen = old.set_index("ticker")["est_date"].to_dict()
    pset = list(dict.fromkeys(priority))
    rest = sorted((t for t in others if t not in set(pset)), key=lambda t: str(seen.get(t) or ""))
    queue = iter(pset + rest)
    start, rows, failed, n_prio_ok = time.time(), [], 0, 0
    with ThreadPoolExecutor(max_workers=WORKERS) as pool:
        pending = {}
        while True:
            # priority names are always submitted; the rest only while budget remains
            while len(pending) < WORKERS:
                t = next(queue, None)
                if t is None or (t not in pset and time.time() - start > BUDGET_SEC):
                    break
                pending[pool.submit(fetch_one, t, today)] = t
            if not pending:
                break
            fut = next(as_completed(pending))
            t = pending.pop(fut)
            try:
                r = fut.result()
            except Exception:  # noqa: BLE001
                r = None
            if r:
                rows.append(r)
                n_prio_ok += t in pset
            else:
                failed += 1
    new = pd.DataFrame(rows, columns=COLS) if rows else pd.DataFrame(columns=COLS)
    merged = pd.concat([old[~old["ticker"].isin(new["ticker"])][COLS], new[COLS]], ignore_index=True)
    merged = merged.sort_values("ticker")
    merged.to_csv(path, index=False, float_format="%.6g")
    if hist_path is not None and len(new):
        h = new.assign(date=today.isoformat())[HIST_COLS]
        h.to_csv(hist_path, mode="a", header=not hist_path.exists(), index=False, float_format="%.6g")
    stats = {"priority": len(pset), "priority_ok": n_prio_ok, "fetched": len(rows), "failed": failed,
             "seconds": round(time.time() - start)}
    log(f"estimates: {stats}")
    return merged, stats

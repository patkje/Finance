"""Compact input for the morning oversold scan.

The scan used to load data/latest.csv, screen it and work out Watchlist updates itself, printing
tables along the way. This script does that arithmetic and prints one compact JSON document, so the
scan reads a few hundred lines instead of thousands. It changes nothing: no files are written.

Usage (from the repo root):
    python scan_prep.py --rules "lock=31 cap=2 tv=20 d1=-0.10 d5=-0.15 dd52=-0.35 stop=-0.12 maxsize=0.05
                         days=60 rz=-2.5 rf=-0.08 d200=-0.25 risk=0.005 atrm=1 ddcap=3" \
                        --watchlist watchlist.csv [--added-today 0] [--market US|OSL]

--rules: the tracker's Rules values as key=value pairs (fractions, not percentages):
    cap   B4 minimum market cap ($bn)          tv    B5 minimum 20-day traded value ($m)
    d1    B6 1-day fall trigger                d5    B7 5-day fall trigger
    dd52  B8 52-week-high trigger              stop  B10 fallback stop
    maxsize B11 maximum position size          days  B12 days on list before Dropped
    rz    B13 residual-z trigger               rf    B14 residual-fall trigger
    d200  B15 below-200-day trigger            risk  B16 risk per trade
    atrm  B17 stop width in months of movement ddcap deep-drawdown names per session

--watchlist: CSV with a header and one line per Watchlist row:
    row,date,ticker,price,fall,status,etf,etf_price,x21,x42,x63
  copied from the sheet as shown (e.g. "$46.50", "-18.8%", a date or a sheet serial number; blanks
  allowed). Rows whose status is Recovered, Dropped or Broken and whose three outcomes are filled can
  be left out: they need no update.

Output sections: meta, market, review (new trigger names), retriggered (listed names that triggered
again), deep (deep-drawdown picks), watchlist (price updates, suggested status changes, outcomes due),
sector_candidates (Candidate count per sector).
"""
from __future__ import annotations

import argparse
import datetime as dt
import io
import json
import math
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
HIST = DATA / "history"
OPEN = {"Candidate", "Watching"}
CLOSED = {"Recovered", "Dropped", "Broken"}
HORIZONS = (21, 42, 63)
SHEET_EPOCH = dt.date(1899, 12, 30)

DEFAULT_RULES = {"cap": 2, "tv": 20, "d1": -0.10, "d5": -0.15, "dd52": -0.35, "stop": -0.12,
                 "maxsize": 0.05, "days": 60, "rz": -2.5, "rf": -0.08, "d200": -0.25,
                 "risk": 0.005, "atrm": 1.0, "ddcap": 3}

# fields printed for each new name; anything missing from latest.csv is skipped
NAME_FIELDS = ["ticker", "name", "type", "sector", "close", "chg_1d", "chg_5d", "chg_20d",
               "resid_1d", "resid_5d", "resid_z_5d", "rel_5d_vs_sector_etf", "beta_sector",
               "from_200d_ma", "from_52w_high", "mkt_cap_bn", "avg_traded_value_20d_m",
               "sector_etf", "atr_14_pct", "mom_12_1", "vol_ratio5", "spike_high",
               "from_sma20", "from_sma50", "sma50_vs_200", "macd_hist_pct", "macd_below_zero", "macd_up_days",
               "est_date", "eps_rev_7d_fy1", "eps_rev_30d_fy1", "eps_rev_90d_fy1", "est_gap_5d",
               "n_analysts", "forward_pe", "ev_ebitda", "net_debt_ebitda", "earnings_date",
               "insider_buys_30d", "insider_buy_value_30d_m"]


# ---------- parsing ----------

def parse_rules(text: str) -> dict:
    rules = dict(DEFAULT_RULES)
    for part in (text or "").replace(",", " ").split():
        if "=" not in part:
            continue
        k, v = part.split("=", 1)
        rules[k.strip()] = num(v)
    return rules


def num(v):
    """'$46.50' -> 46.5, '-18.8%' -> -0.188, '' -> nan."""
    if v is None:
        return np.nan
    if isinstance(v, (int, float)):
        return float(v)
    s = str(v).strip().replace("$", "").replace(",", "").replace("C", "")
    if not s:
        return np.nan
    pct = s.endswith("%")
    try:
        x = float(s.rstrip("%"))
    except ValueError:
        return np.nan
    return x / 100 if pct else x


def as_date(v):
    """A sheet date: '2026-12-01', or a serial number such as 46354."""
    if v is None or (isinstance(v, float) and math.isnan(v)):
        return None
    s = str(v).strip()
    if not s:
        return None
    try:
        return dt.date.fromisoformat(s[:10])
    except ValueError:
        pass
    try:
        return SHEET_EPOCH + dt.timedelta(days=int(float(s)))
    except ValueError:
        return None


def rnd(x, n=4):
    if x is None:
        return None
    if isinstance(x, (bool, np.bool_)):
        return bool(x)
    if isinstance(x, (int, np.integer)):
        return int(x)
    if isinstance(x, (float, np.floating)):
        if math.isnan(x) or math.isinf(x):
            return None
        return float(f"{x:.{n}g}")
    if isinstance(x, str) and x.upper() in ("TRUE", "FALSE"):
        return x.upper() == "TRUE"
    return x


# ---------- data ----------

def is_osl_row(d: pd.DataFrame) -> pd.Series:
    osl = d["ticker"].astype(str).str.endswith(".OL")
    if "exchange" in d.columns:
        osl |= d["exchange"].fillna("US") == "OSL"
    return osl


def load_latest(market: str) -> pd.DataFrame:
    """Rows for one market: US (default) or OSL (Oslo stocks and the OSEBX benchmark row)."""
    d = pd.read_csv(DATA / "latest.csv", dtype={"data_ok": str, "spike_high": str})
    d = d[d["data_ok"].astype(str).str.upper() == "TRUE"]
    osl = is_osl_row(d)
    d = d[osl] if market == "OSL" else d[~osl]
    return d.reset_index(drop=True)


def history_files() -> list[tuple[dt.date, Path]]:
    out = []
    for f in sorted(HIST.glob("*.csv")):
        try:
            out.append((dt.date.fromisoformat(f.stem), f))
        except ValueError:
            pass
    return out


_hist_cache: dict = {}


def hist_close(path: Path, ticker: str):
    if path not in _hist_cache:
        h = pd.read_csv(path, usecols=lambda c: c in ("ticker", "close", "resid_1d"))
        _hist_cache[path] = h.set_index("ticker")
    h = _hist_cache[path]
    return float(h.at[ticker, "close"]) if ticker in h.index and pd.notna(h.at[ticker, "close"]) else None


def hist_value(path: Path, ticker: str, col: str):
    hist_close(path, ticker)
    h = _hist_cache[path]
    return float(h.at[ticker, col]) if col in h.columns and ticker in h.index and pd.notna(h.at[ticker, col]) else None


def stop_size(close, atr, rules):
    if atr is not None and not (isinstance(atr, float) and math.isnan(atr)) and atr > 0:
        dist = max(-(rules["atrm"] * atr * math.sqrt(21)), -0.5)
    else:
        dist = rules["stop"]
    size = min(rules["maxsize"], rules["risk"] / abs(dist)) if dist else rules["maxsize"]
    return dist, close * (1 + dist), size


def earnings_reaction(ticker: str, earnings_date, hist: list, as_of: dt.date):
    """Beta-adjusted reaction: resid_1d of the report session plus the session after it.

    The report counts when earnings_date falls within the last 5 sessions (inclusive of the as-of
    session). Returns (in_window, reaction or None)."""
    ed = as_date(earnings_date)
    sessions = [d for d, _ in hist if d <= as_of][-5:]
    if ed is None or not sessions or not (sessions[0] <= ed <= as_of):
        return False, None
    after = [p for d, p in hist if d >= ed][:2]
    vals = [hist_value(p, ticker, "resid_1d") for p in after]
    vals = [v for v in vals if v is not None]
    return True, (sum(vals) if vals else None)


# ---------- main ----------

def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--rules", default="")
    ap.add_argument("--watchlist", default="", help="CSV file, or - for stdin")
    ap.add_argument("--added-today", type=int, default=0,
                    help="deep-drawdown names already added for this as-of session (repeat runs)")
    ap.add_argument("--market", choices=["US", "OSL"], default="US",
                    help="US (default) or OSL: Oslo stocks vs OSEBX, values in NOK; pass the Oslo "
                         "cap / tv / ddcap rules and the Oslo Watchlist rows")
    ap.add_argument("--max-review", type=int, default=12)
    args = ap.parse_args(argv)
    rules = parse_rules(args.rules)

    status = json.loads((DATA / "status.json").read_text())
    d = load_latest(args.market)
    by = d.set_index("ticker")
    as_of = dt.date.fromisoformat(status["as_of_date"])
    hist = history_files()

    wl = pd.DataFrame(columns=["row", "date", "ticker", "price", "fall", "status", "etf",
                               "etf_price", "x21", "x42", "x63"])
    if args.watchlist:
        raw = sys.stdin.read() if args.watchlist == "-" else Path(args.watchlist).read_text()
        wl = pd.read_csv(io.StringIO(raw), dtype=str).fillna("")
    listed = set(wl["ticker"].str.strip()) if len(wl) else set()

    def pick(t, extra=None):
        r = by.loc[t]
        out = {k: rnd(r[k]) for k in NAME_FIELDS if k in by.columns and k != "ticker" and pd.notna(r.get(k))}
        out["ticker"] = t
        etf = r.get("sector_etf")
        if isinstance(etf, str) and etf in by.index:
            out["sector_etf_close"] = rnd(by.at[etf, "close"])
            out["sector_etf_chg_5d"] = rnd(by.at[etf, "chg_5d"])
        dist, px, size = stop_size(float(r["close"]), r.get("atr_14_pct"), rules)
        out["stop_dist"], out["stop_price"], out["size"] = rnd(dist), rnd(px), rnd(size)
        sec = r.get("sector")
        if r.get("type") == "Stock" and isinstance(sec, str) and "forward_pe" in by.columns:
            peers = d[(d["sector"] == sec) & (d["forward_pe"] > 0)]["forward_pe"]
            out["sector_median_fpe"] = rnd(peers.median()) if len(peers) else None
        in_win, react = earnings_reaction(t, r.get("earnings_date"), hist, as_of)
        out["earnings_in_window"] = in_win
        if in_win:
            out["earnings_reaction"] = rnd(react)
        if extra:
            out.update(extra)
        return {k: v for k, v in out.items() if v is not None}

    # size filter
    stock = d["type"] == "Stock"
    size_ok = (d["avg_traded_value_20d_m"] >= rules["tv"]) & (~stock | (d["mkt_cap_bn"] >= rules["cap"]))
    u = d[size_ok & (d["type"] != "Index")]
    v2 = "resid_z_5d" in d.columns

    # review triggers
    trig = {}
    for _, r in u.iterrows():
        t, texts = r["ticker"], []
        if v2 and pd.notna(r.get("resid_z_5d")):
            main_hit = r["resid_z_5d"] <= rules["rz"] and r["resid_5d"] <= rules["rf"]
            z, f = r["resid_z_5d"], r["resid_5d"]
        else:
            zcol = "z_5d_60" if r["type"] == "ETF" and pd.notna(r.get("z_5d_60")) else "z_5d"
            z, f = r.get(zcol), r.get("rel_5d_vs_sector_etf", r.get("chg_5d"))
            f = r.get("chg_5d") if pd.isna(f) else f
            main_hit = pd.notna(z) and z <= rules["rz"] and pd.notna(f) and f <= rules["rf"]
        if main_hit:
            texts.append(f"resid z5d {z:.2f} / {f:.1%}")
        if r["chg_1d"] <= rules["d1"]:
            texts.append(f"fall 1d {r['chg_1d']:.1%}")
        if r["chg_5d"] <= rules["d5"]:
            texts.append(f"fall 5d {r['chg_5d']:.1%}")
        if texts:
            key = r["resid_z_5d"] if v2 and pd.notna(r.get("resid_z_5d")) else r.get("z_5d", 0)
            trig[t] = (key, texts, main_hit,
                       f if main_hit else (r["chg_1d"] if r["chg_1d"] <= rules["d1"] else r["chg_5d"]))
    order = sorted(trig, key=lambda t: trig[t][0])
    review = [pick(t, {"triggers": trig[t][1], "main_trigger": trig[t][2], "fall_at_flag": rnd(trig[t][3])})
              for t in order if t not in listed][:args.max_review]
    retriggered = [t for t in order if t in listed]

    # deep drawdown
    if v2 and "from_200d_ma" in d.columns:
        spike = u["spike_high"].astype(str).str.upper() == "TRUE"
        dd = u[(u["type"] == "Stock") & (u["from_200d_ma"] <= rules["d200"]) & ~spike
               & (u["chg_5d"] > rules["d5"]) & ~u["ticker"].isin(listed)].sort_values("from_200d_ma")
        ddcol, ddname = "from_200d_ma", "200d"
    else:
        dd = u[(u["type"] == "Stock") & (u["from_52w_high"] <= rules["dd52"]) & (u["chg_5d"] > rules["d5"])
               & ~u["ticker"].isin(listed)].sort_values("from_52w_high")
        ddcol, ddname = "from_52w_high", "52w high"
    slots = max(0, int(rules["ddcap"]) - args.added_today)
    deep = []
    for t, val in zip(dd["ticker"], dd[ddcol]):
        if len(deep) >= slots:
            break
        if t in trig:   # already in review
            continue
        extra = {"triggers": [f"{ddname} {val:.1%}"], "fall_at_flag": rnd(val)}
        m = by.at[t, "mom_12_1"] if "mom_12_1" in by.columns else np.nan
        rec = pick(t, extra)
        rec["winner_dip"] = bool(pd.notna(m) and m > 0.20 and not rec.get("earnings_in_window"))
        deep.append(rec)

    # watchlist updates
    updates, sector_cands = [], {}
    for _, w in wl.iterrows():
        t = str(w["ticker"]).strip()
        if not t or t.endswith(".OL") != (args.market == "OSL"):
            continue
        st = str(w.get("status", "")).strip()
        g, fall = num(w.get("price")), num(w.get("fall"))
        flag = as_date(w.get("date"))
        rec = {"row": int(num(w["row"])) if pd.notna(num(w.get("row"))) else None, "ticker": t, "status": st}
        if t not in by.index:
            rec["note"] = "not in latest.csv"
            updates.append(rec)
            continue
        px = float(by.at[t, "close"])
        rec["last"] = rnd(px)
        if st == "Candidate":
            sec = by.at[t, "sector"]
            sector_cands[sec] = sector_cands.get(sec, 0) + 1
        if pd.notna(g) and g > 0:
            ch = px / g - 1
            rec["chg_since_flag"] = rnd(ch, 3)
            if st in OPEN:
                if pd.notna(fall) and ch >= abs(fall) / 2:
                    rec["suggest"] = "Recovered"
                elif ch <= -0.15:
                    rec["suggest"] = "Broken"
                elif flag and (as_of - flag).days > rules["days"]:
                    rec["suggest"] = "Dropped"
        # sessions since flag: history files dated after the flag's as-of session (last before A)
        if flag:
            after = [(day, p) for day, p in hist if day >= flag]
            rec["sessions"] = len(after)
            etf, s0 = str(w.get("etf", "")).strip(), num(w.get("etf_price"))
            if etf and pd.isna(s0):
                before = [p for day, p in hist if day < flag]
                if before:
                    v = hist_close(before[-1], etf)
                    if v:
                        rec["fill_etf_price"] = rnd(v)
                        s0 = v
            due = {}
            for h, col in zip(HORIZONS, ("x21", "x42", "x63")):
                if len(after) >= h and pd.isna(num(w.get(col))) and pd.notna(g) and etf and pd.notna(s0):
                    p = after[h - 1][1]
                    c1, e1 = hist_close(p, t), hist_close(p, etf)
                    if c1 is None or e1 is None:
                        c1 = px
                        e1 = float(by.at[etf, "close"]) if etf in by.index else None
                    if e1 is not None:
                        due[col] = rnd((c1 / g - 1) - (e1 / s0 - 1), 3)
            if due:
                rec["outcomes_due"] = due
        updates.append(rec)

    def chg(t, col="chg_1d"):
        return rnd(by.at[t, col], 3) if t in by.index else None

    out = {
        "meta": {"as_of_date": status.get("as_of_date"), "tickers_ok": status.get("tickers_ok"),
                 "tickers_attempted": status.get("tickers_attempted"), "degraded": status.get("degraded"),
                 "failure_reason": status.get("failure_reason"),
                 "estimates": {k: status.get("estimates", {}).get(k) for k in ("priority_ok", "priority")},
                 "oslo_as_of": (status.get("oslo") or {}).get("as_of_date"),
                 "v2": v2, "mom": "mom_12_1" in d.columns, "history_sessions": len(hist),
                 "rules": rules},
        "market": ({"OSEBX_1d": chg("OSEBX.OL"), "OSEBX_5d": chg("OSEBX.OL", "chg_5d")}
                   if args.market == "OSL" else {"SPY_1d": chg("SPY"), "QQQ_1d": chg("QQQ")}),
        "market_scope": args.market,
        "review": review,
        "retriggered": retriggered,
        "deep": deep,
        "deep_slots": slots,
        "watchlist": updates,
        "sector_candidates": sector_cands,
    }
    json.dump(out, sys.stdout, separators=(",", ":"), default=str)
    sys.stdout.write("\n")


if __name__ == "__main__":
    main()

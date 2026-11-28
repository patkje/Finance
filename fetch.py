"""Daily price screen for the oversold scanner.

Downloads one year of daily prices with yfinance for the S&P 500, S&P MidCap 400,
Nasdaq 100 and a fixed ETF list, then writes data/latest.csv, a dated copy in
data/history/ and data/status.json. Run by .github/workflows/daily.yml.

Usage:
    python fetch.py              # normal run
    python fetch.py --limit 50   # quick test on the first 50 tickers
"""

import argparse
import datetime as dt
import io
import json
import math
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd
import requests
import yfinance as yf

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
HIST = DATA / "history"
TICK = ROOT / "tickers"
HEADERS = {"User-Agent": "Mozilla/5.0 (oversold-data; personal research)"}

ETFS = (
    "SPY QQQ DIA IWM XLB XLC XLE XLF XLI XLK XLP XLRE XLU XLV XLY SMH SOXX XBI IBB "
    "KWEB ARKK EEM EWJ EWZ FXI INDA GDX XOP KRE ITB XRT JETS TAN ICLN URA IYR TLT"
).split()

SECTOR_ETF = {
    "Information Technology": "XLK", "Health Care": "XLV", "Financials": "XLF",
    "Consumer Discretionary": "XLY", "Communication Services": "XLC",
    "Industrials": "XLI", "Consumer Staples": "XLP", "Energy": "XLE",
    "Utilities": "XLU", "Real Estate": "XLRE", "Materials": "XLB",
}

BATCH = 100
HISTORY_DAYS = 90
META_MAX_AGE_DAYS = 7
META_PER_RUN = 400
FAIL_THRESHOLD = 0.10


def yahoo_symbol(t: str) -> str:
    return t.strip().upper().replace(".", "-")


# ---------- universe ----------

def _flat(c):
    return " ".join(str(x) for x in c) if isinstance(c, tuple) else str(c)


def _wiki_table(url: str, *_ignored):
    """Find the constituents table: a column containing 'ticker' or 'symbol' and 90+ rows."""
    html = requests.get(url, headers=HEADERS, timeout=30).text
    seen = []
    for tbl in pd.read_html(io.StringIO(html)):
        names = {_flat(c).strip().lower(): c for c in tbl.columns}
        seen.append(list(names)[:6])
        sym = next((c for n, c in names.items() if "ticker" in n or n.startswith("symbol")), None)
        if sym is None or len(tbl) < 90:
            continue
        sec = next((c for n, c in names.items() if "sector" in n or "industry" in n), None)
        com = next((c for n, c in names.items() if n in ("security", "company", "company name")), None)
        out = pd.DataFrame({"ticker": tbl[sym].astype(str).str.strip()})
        out["sector"] = tbl[sec].astype(str) if sec is not None else ""
        out["name"] = tbl[com].astype(str) if com is not None else ""
        return out
    raise ValueError(f"no constituent table found at {url}; table headers seen: {seen[:8]}")


def load_list(name: str, fetcher) -> pd.DataFrame:
    """Fetch a constituent list; on failure fall back to the cached copy."""
    cache = TICK / f"{name}_cached.csv"
    try:
        df = fetcher()
        if len(df) < 50:
            raise ValueError("too few rows")
        df.to_csv(cache, index=False)
        return df
    except Exception as e:  # noqa: BLE001
        print(f"[warn] {name}: live fetch failed ({e}); using cache", file=sys.stderr)
        if not cache.exists():
            print(f"[warn] {name}: no cache yet; skipping this list", file=sys.stderr)
            return pd.DataFrame(columns=["ticker", "sector", "name"])
        df = pd.read_csv(cache)
        if "Symbol" in df.columns:  # seed file format
            df = df.rename(columns={"Symbol": "ticker", "GICS Sector": "sector", "Security": "name"})
        if "name" not in df.columns:
            df["name"] = ""
        return df[["ticker", "sector", "name"]]


def build_universe() -> pd.DataFrame:
    sp500 = load_list("sp500", lambda: pd.read_csv(
        "https://raw.githubusercontent.com/datasets/s-and-p-500-companies/main/data/constituents.csv"
    ).rename(columns={"Symbol": "ticker", "GICS Sector": "sector", "Security": "name"})[["ticker", "sector", "name"]])
    sp400 = load_list("sp400", lambda: _wiki_table(
        "https://en.wikipedia.org/wiki/List_of_S%26P_400_companies"))
    # Wikipedia no longer lists Nasdaq-100 members in a table. Most are already in the
    # S&P 500/400; tickers/extra.csv holds large Nasdaq/US-listed names outside them.
    extra = pd.read_csv(TICK / "extra.csv")[["ticker", "sector", "name"]]

    parts = []
    for df, idx in ((sp500, "SP500"), (sp400, "SP400"), (extra, "EXTRA")):
        d = df.copy()
        d["index"] = idx
        parts.append(d)
    stocks = pd.concat(parts, ignore_index=True)
    stocks["ticker"] = stocks["ticker"].map(yahoo_symbol)
    # keep the first (S&P) sector label when a ticker is in several lists
    stocks = stocks.groupby("ticker", as_index=False).agg(
        sector=("sector", "first"), name=("name", "first"),
        index=("index", lambda s: "+".join(sorted(set(s)))))
    stocks["type"] = "Stock"
    etfs = pd.DataFrame({"ticker": ETFS, "sector": "ETF", "name": "", "index": "ETF", "type": "ETF"})
    return pd.concat([stocks, etfs], ignore_index=True)


# ---------- metadata (name, market cap), refreshed weekly ----------

def load_meta(tickers) -> pd.DataFrame:
    """Shares outstanding per stock (for market cap). Refreshed weekly, filled gradually.

    Yahoo rate-limits per-ticker lookups, so each run does at most META_PER_RUN,
    oldest first, and stops at the first rate-limit error. Failed lookups are not
    stored, so they are retried on the next run.
    """
    path = TICK / "meta.csv"
    meta = pd.read_csv(path) if path.exists() else pd.DataFrame(columns=["ticker", "shares", "updated"])
    meta = meta.dropna(subset=["shares"])
    meta = meta[[c for c in ("ticker", "shares", "updated") if c in meta.columns]]
    today = dt.date.today()
    last = dict(zip(meta["ticker"], pd.to_datetime(meta["updated"]).dt.date))
    due = [t for t in tickers if t not in last or (today - last[t]).days > META_MAX_AGE_DAYS]
    due.sort(key=lambda t: last.get(t, dt.date.min))  # missing first, then oldest
    rows, limited = [], False
    for t in due[:META_PER_RUN]:
        try:
            shares = yf.Ticker(t).fast_info.shares
            if shares:
                rows.append({"ticker": t, "shares": float(shares), "updated": today.isoformat()})
        except Exception as e:  # noqa: BLE001
            msg = str(e)
            print(f"[warn] meta {t}: {msg[:80]}", file=sys.stderr)
            if "Too Many Requests" in msg or "Rate limit" in msg:
                limited = True
                break
        time.sleep(0.3)
    if rows:
        new = pd.DataFrame(rows)
        meta = pd.concat([meta[~meta["ticker"].isin(new["ticker"])], new], ignore_index=True)
        meta.to_csv(path, index=False)
    print(f"meta: {len(rows)} refreshed, {len(due) - len(rows)} still due, rate_limited={limited}")
    return meta


# ---------- prices ----------

def download_prices(tickers) -> pd.DataFrame:
    """Return a wide DataFrame of adjusted closes (dates x tickers) plus volumes."""
    closes, vols = [], []
    for start in range(0, len(tickers), BATCH):
        batch = tickers[start:start + BATCH]
        for attempt in range(4):
            try:
                df = yf.download(batch, period="1y", interval="1d", auto_adjust=True,
                                 group_by="column", threads=True, progress=False)
                if df.empty:
                    raise ValueError("empty response")
                c, v = df["Close"], df["Volume"]
                if isinstance(c, pd.Series):  # single ticker
                    c, v = c.to_frame(batch[0]), v.to_frame(batch[0])
                closes.append(c)
                vols.append(v)
                break
            except Exception as e:  # noqa: BLE001
                wait = 5 * 2 ** attempt
                print(f"[warn] batch {start}: {e}; retry in {wait}s", file=sys.stderr)
                time.sleep(wait)
        time.sleep(1)
    if not closes:
        return pd.DataFrame(), pd.DataFrame()
    return pd.concat(closes, axis=1), pd.concat(vols, axis=1)


def compute(universe, meta, close, vol) -> pd.DataFrame:
    rets = close.pct_change()
    last_date = close.index.max()
    rows = []
    for _, u in universe.iterrows():
        t = u["ticker"]
        rec = {"ticker": t, "name": u.get("name", ""), "type": u["type"],
               "sector": u["sector"], "index": u["index"]}
        s = close[t].dropna() if t in close.columns else pd.Series(dtype=float)
        ok = len(s) >= 25 and s.index.max() == last_date
        rec["data_ok"] = bool(ok)
        if len(s) >= 2:
            px = s.iloc[-1]
            r = rets[t].dropna()
            v20 = r.iloc[-21:-1].std() if len(r) > 21 else np.nan  # vol before today
            def chg(n):
                return px / s.iloc[-1 - n] - 1 if len(s) > n else np.nan
            rec.update({
                "as_of_date": s.index.max().date().isoformat(),
                "close": px,
                "chg_1d": chg(1), "chg_5d": chg(5), "chg_20d": chg(20),
                "high_52w": s.max(), "low_52w": s.min(),
                "from_52w_high": px / s.max() - 1,
                "vol_20d": v20,
            })
            rec["z_1d"] = rec["chg_1d"] / v20 if v20 and v20 > 0 else np.nan
            rec["z_5d"] = rec["chg_5d"] / (v20 * math.sqrt(5)) if v20 and v20 > 0 else np.nan
            vv = vol[t].dropna() if t in vol.columns else pd.Series(dtype=float)
            if len(vv) >= 5:
                tv = (s.reindex(vv.index) * vv).iloc[-20:].mean() / 1e6
                rec["avg_traded_value_20d_m"] = tv
        rows.append(rec)
    out = pd.DataFrame(rows)

    m = meta.set_index("ticker")
    shares = out["ticker"].map(m["shares"]) if "shares" in m else np.nan
    out["mkt_cap_bn"] = np.where(out["type"] == "Stock", out["close"] * shares / 1e9, np.nan)

    etf = out.set_index("ticker")
    for n in ("1d", "5d"):
        bench = out["sector"].map(SECTOR_ETF).map(etf[f"chg_{n}"])
        out[f"rel_{n}_vs_sector_etf"] = out[f"chg_{n}"] - bench

    cols = ["ticker", "name", "type", "sector", "index", "as_of_date", "close",
            "chg_1d", "chg_5d", "chg_20d", "high_52w", "from_52w_high", "low_52w",
            "mkt_cap_bn", "avg_traded_value_20d_m", "vol_20d", "z_1d", "z_5d",
            "rel_1d_vs_sector_etf", "rel_5d_vs_sector_etf", "data_ok"]
    for c in cols:
        if c not in out:
            out[c] = np.nan
    return out[cols]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=0, help="only the first N tickers (testing)")
    args = ap.parse_args()

    started = dt.datetime.now(dt.timezone.utc)
    DATA.mkdir(exist_ok=True)
    HIST.mkdir(exist_ok=True)

    universe = build_universe()
    if args.limit:
        universe = pd.concat([universe[universe["type"] == "Stock"].head(args.limit),
                              universe[universe["type"] == "ETF"]], ignore_index=True)
    tickers = universe["ticker"].tolist()
    print(f"universe: {len(tickers)} tickers")

    close, vol = download_prices(tickers)
    meta = load_meta([t for t, ty in zip(universe["ticker"], universe["type"]) if ty == "Stock"])
    out = compute(universe, meta, close, vol) if not close.empty else universe.assign(data_ok=False)

    n_ok = int(out["data_ok"].sum())
    fail_rate = 1 - n_ok / len(out)
    as_of = out["as_of_date"].dropna().max() if "as_of_date" in out else None

    out.to_csv(DATA / "latest.csv", index=False, float_format="%.6g")
    if as_of:
        out.to_csv(HIST / f"{as_of}.csv", index=False, float_format="%.6g")
    cutoff = dt.date.today() - dt.timedelta(days=HISTORY_DAYS)
    for f in HIST.glob("*.csv"):
        try:
            if dt.date.fromisoformat(f.stem) < cutoff:
                f.unlink()
        except ValueError:
            pass

    status = {
        "run_started_utc": started.isoformat(timespec="seconds"),
        "run_finished_utc": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "as_of_date": as_of,
        "tickers_attempted": len(out),
        "tickers_ok": n_ok,
        "fail_rate": round(fail_rate, 4),
        "failed": out.loc[~out["data_ok"].astype(bool), "ticker"].tolist()[:200],
        "degraded": fail_rate > FAIL_THRESHOLD,
        "yfinance_version": yf.__version__,
    }
    (DATA / "status.json").write_text(json.dumps(status, indent=2))
    print(json.dumps({k: v for k, v in status.items() if k != "failed"}, indent=2))
    if status["degraded"]:
        sys.exit(1)  # data is still written and committed; non-zero exit triggers GitHub's failure email


if __name__ == "__main__":
    main()

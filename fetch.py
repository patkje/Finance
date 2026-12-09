"""Daily price screen for the oversold scanner.

Downloads one year of daily prices with yfinance for the S&P 500, S&P MidCap 400,
Nasdaq 100, a fixed ETF list and any extras in tickers/extra.csv, then writes
data/latest.csv, a dated copy in data/history/ and data/status.json. It also refreshes
analyst estimates, valuation and insider buying (estimates.py) for stocks that tripped a
loose trigger today plus a rotating slice of the rest, and merges them into latest.csv.
Run by .github/workflows/daily.yml.

Usage:
    python fetch.py              # normal run
    python fetch.py --limit 50   # quick test on the first 50 stocks (+ all ETFs)

Exit code 1 (data that arrived is still written) when:
  - more than 10% of tickers have data_ok = FALSE, or
  - a constituent list could not be loaded from any source (live or cache), or
  - the script crashed.
"""

import argparse
import datetime as dt
import io
import json
import math
import os
import sys
import time
import traceback
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd
import requests
import yfinance as yf

import estimates
import signals

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
HIST = DATA / "history"
TICK = ROOT / "tickers"
HEADERS = {"User-Agent": "Mozilla/5.0 (oversold-data; personal research)"}

ETFS = (
    "SPY QQQ DIA IWM XLB XLC XLE XLF XLI XLK XLP XLRE XLU XLV XLY SMH SOXX XBI IBB "
    "KWEB ARKK EEM EWJ EWZ FXI INDA GDX XOP KRE ITB XRT JETS TAN ICLN URA IYR TLT"
).split()

GICS_ETF = {
    "Information Technology": "XLK", "Health Care": "XLV", "Financials": "XLF",
    "Consumer Discretionary": "XLY", "Communication Services": "XLC",
    "Industrials": "XLI", "Consumer Staples": "XLP", "Energy": "XLE",
    "Utilities": "XLU", "Real Estate": "XLRE", "Materials": "XLB",
}
# Yahoo / ICB sector names -> GICS sector names
SECTOR_ALIASES = {
    "technology": "Information Technology", "information technology": "Information Technology",
    "healthcare": "Health Care", "health care": "Health Care",
    "financial services": "Financials", "financials": "Financials", "financial": "Financials",
    "consumer cyclical": "Consumer Discretionary", "consumer discretionary": "Consumer Discretionary",
    "consumer defensive": "Consumer Staples", "consumer staples": "Consumer Staples",
    "communication services": "Communication Services", "telecommunications": "Communication Services",
    "industrials": "Industrials", "energy": "Energy", "utilities": "Utilities",
    "real estate": "Real Estate", "basic materials": "Materials", "materials": "Materials",
}
# Benchmark for each ETF's relative columns. ETFs not listed use SPY; "" = none.
ETF_BENCHMARK = {
    "SPY": "", "TLT": "",
    "SMH": "XLK", "SOXX": "XLK", "ARKK": "QQQ",
    "XBI": "XLV", "IBB": "XLV",
    "KRE": "XLF", "XOP": "XLE", "GDX": "XLB",
    "ITB": "XLY", "XRT": "XLY", "JETS": "XLI", "IYR": "XLRE",
    "KWEB": "EEM", "EWZ": "EEM", "FXI": "EEM", "INDA": "EEM",
}

BATCH = 100
HISTORY_DAYS = 120               # covers the 63-session outcome window
META_MAX_AGE_DAYS = 7
FAIL_THRESHOLD = 0.10
MIN_OK_TO_PUBLISH = 0.50          # below this, keep yesterday's latest.csv
MIN_BARS = 25
PRICE_DEADLINE_SEC = float(os.environ.get("PRICE_DEADLINE_SEC", 480))
META_BUDGET_SEC = float(os.environ.get("META_BUDGET_SEC", 180))
PRICE_PERIOD = os.environ.get("PRICE_PERIOD", "2y")   # backtest.py sets "10y"; 2y so 12-1 momentum has 253 bars
WINDOW_52W = 252    # 52-week metrics use the last 252 sessions of the 2-year download
META_WORKERS = 3  # more parallel Ticker.info calls trigger "Invalid Crumb" 401s

# Loose pre-screen for the estimates fetch (the scanner applies the real triggers from the sheet)
PRE_SCREEN = {"chg_1d": -0.07, "chg_5d": -0.10, "resid_z_5d": -2.0, "resid_5d": -0.07,
              "from_52w_high": -0.35, "from_200d_ma": -0.20}
PRIORITY_MAX = 150

# Oslo Børs (added Dec 2026): stocks from tickers/oslo.csv (OBX members, kept by hand; the
# index rebalances in June and December). Prices, market cap and traded value are in NOK.
# Every Oslo stock is benchmarked against the first OSEBX symbol below that Yahoo returns.
OSLO_SUFFIX = ".OL"
OSLO_BENCH_CANDIDATES = ["OSEBX.OL", "^OSEBX", "OBX.OL", "^OBX"]
OSLO_BENCH_USED = ""   # set by compute()
OSLO_AS_OF = None      # set by compute()
OSLO_TZ = "Europe/Oslo"

# A daily bar dated today only counts once the session is over (local exchange time, with a margin
# for Yahoo to settle the close). Before that, Yahoo's bar is intraday and is dropped.
SESSION_DONE = {"US": ("America/New_York", dt.time(16, 30)),   # close 16:00 ET
                "OSL": ("Europe/Oslo", dt.time(17, 0))}        # close 16:20 CET/CEST

LISTS = {
    # name: (min rows, max rows)
    "sp500": (480, 520),
    "sp400": (380, 420),
    "nasdaq100": (95, 110),
}


def log(msg: str) -> None:
    print(f"[{dt.datetime.now(dt.timezone.utc):%H:%M:%S}] {msg}", flush=True)


def yahoo_symbol(t: str) -> str:
    t = str(t).strip().upper()
    if t.endswith(OSLO_SUFFIX):  # Yahoo exchange suffix, keep the dot
        return t
    return t.replace(".", "-").replace("/", "-")


def is_oslo(t) -> bool:
    return str(t).upper().endswith(OSLO_SUFFIX)


def gics(sector) -> str:
    if sector is None or (isinstance(sector, float) and math.isnan(sector)):
        return ""
    return SECTOR_ALIASES.get(str(sector).strip().lower(), str(sector).strip())


# ---------- universe ----------

NAME_COLS = ["Security", "Company", "Company name", "Name"]


def _wiki_table(url: str, symbol_cols, sector_cols):
    r = requests.get(url, headers=HEADERS, timeout=30)
    r.raise_for_status()
    for tbl in pd.read_html(io.StringIO(r.text)):
        cols = {str(c).strip(): c for c in tbl.columns}
        sym = next((cols[c] for c in symbol_cols if c in cols), None)
        sec = next((cols[c] for c in sector_cols if c in cols), None)
        nam = next((cols[c] for c in NAME_COLS if c in cols), None)
        if sym is not None and len(tbl) > 50:
            # Wikipedia footnote markers such as "TXCP[35]" are not part of the ticker
            out = pd.DataFrame({"ticker": tbl[sym].astype(str).str.replace(r"\[\w+\]", "", regex=True).str.strip()})
            out["sector"] = tbl[sec].astype(str) if sec is not None else ""
            out["name"] = tbl[nam].astype(str) if nam is not None else ""
            return out
    raise ValueError(f"no constituent table found at {url}")


def _github_csv(url: str, symbol_col: str, sector_col: str | None):
    df = pd.read_csv(io.StringIO(requests.get(url, headers=HEADERS, timeout=30).text))
    out = pd.DataFrame({"ticker": df[symbol_col].astype(str)})
    out["sector"] = df[sector_col].astype(str) if sector_col and sector_col in df else ""
    nam = next((c for c in NAME_COLS if c in df), None)
    out["name"] = df[nam].astype(str) if nam else ""
    return out


SOURCES = {
    "sp500": [
        ("wikipedia", lambda: _wiki_table(
            "https://en.wikipedia.org/wiki/List_of_S%26P_500_companies",
            ["Symbol"], ["GICS Sector"])),
        ("github", lambda: _github_csv(
            "https://raw.githubusercontent.com/datasets/s-and-p-500-companies/main/data/constituents.csv",
            "Symbol", "GICS Sector")),
    ],
    "sp400": [
        ("wikipedia", lambda: _wiki_table(
            "https://en.wikipedia.org/wiki/List_of_S%26P_400_companies",
            ["Symbol", "Ticker symbol", "Ticker"], ["GICS Sector", "GICS sector"])),
    ],
    "nasdaq100": [
        ("wikipedia", lambda: _wiki_table(
            "https://en.wikipedia.org/wiki/Nasdaq-100",
            ["Ticker", "Symbol"], ["GICS Sector", "GICS sector", "ICB Industry[14]", "ICB Industry"])),
        ("github", lambda: _github_csv(
            "https://raw.githubusercontent.com/yfiua/index-constituents/main/docs/constituents-nasdaq100.csv",
            "Symbol", None)),
    ],
}


LIST_COLS = ["ticker", "sector", "name"]


def load_list(name: str) -> tuple[pd.DataFrame, str]:
    """Fetch a constituent list (live sources in order), falling back to the cached copy."""
    lo, hi = LISTS[name]
    cache = TICK / f"{name}_cached.csv"
    for source, fetch in SOURCES[name]:
        try:
            df = fetch()
            df["ticker"] = df["ticker"].map(yahoo_symbol)
            df = df.drop_duplicates("ticker")
            if not lo <= len(df) <= hi:
                raise ValueError(f"{len(df)} rows, expected {lo}-{hi}")
            df = df[LIST_COLS]
            df.to_csv(cache, index=False)
            log(f"{name}: {len(df)} tickers from {source}")
            return df, source
        except Exception as e:  # noqa: BLE001
            log(f"[warn] {name}: {source} failed ({e})")
    if cache.exists():
        df = pd.read_csv(cache, dtype=str).fillna("")
        for c in LIST_COLS:
            if c not in df:
                df[c] = ""
        log(f"{name}: using cached list ({len(df)} tickers)")
        return df[LIST_COLS], "cache"
    log(f"[error] {name}: no live source and no cache; list skipped")
    return pd.DataFrame(columns=LIST_COLS), "none"


def build_universe() -> tuple[pd.DataFrame, dict]:
    parts, sources = [], {}
    for name, idx in (("sp500", "SP500"), ("sp400", "SP400"), ("nasdaq100", "NDX100")):
        df, src = load_list(name)
        sources[name] = {"source": src, "count": int(len(df))}
        parts.append(df.assign(index=idx))
    stocks = pd.concat(parts, ignore_index=True)
    stocks["ticker"] = stocks["ticker"].map(yahoo_symbol)
    stocks["sector"] = stocks["sector"].map(gics)
    # first non-blank sector, S&P lists first; record every index membership
    stocks = stocks.groupby("ticker", as_index=False, sort=False).agg(
        sector=("sector", lambda s: next((x for x in s if x), "")),
        name=("name", lambda s: next((x for x in s if isinstance(x, str) and x), "")),
        index=("index", lambda s: "+".join(sorted(set(s)))))
    stocks = stocks[~stocks["ticker"].isin(ETFS)]
    stocks["type"] = "Stock"
    etfs = pd.DataFrame({"ticker": ETFS, "sector": "ETF", "name": "", "index": "ETF", "type": "ETF"})
    frames = [stocks, etfs]

    extra = TICK / "extra.csv"
    if extra.exists():
        ex = pd.read_csv(extra, dtype=str, comment="#").fillna("")
        if len(ex):
            ex["ticker"] = ex["ticker"].map(yahoo_symbol)
            if "type" not in ex:
                ex["type"] = "Stock"
            ex.loc[~ex["type"].isin(["Stock", "ETF"]), "type"] = "Stock"
            for c in ("sector", "name"):
                if c not in ex:
                    ex[c] = ""
            ex["sector"] = np.where(ex["type"] == "ETF", "ETF", ex["sector"].map(gics))
            ex["index"] = "EXTRA"
            ex = ex[~ex["ticker"].isin(set(stocks["ticker"]) | set(ETFS))]
            frames.append(ex[["ticker", "sector", "name", "index", "type"]])
            sources["extra"] = {"source": "tickers/extra.csv", "count": int(len(ex))}
    oslo = TICK / "oslo.csv"
    if oslo.exists():
        os_ = pd.read_csv(oslo, dtype=str, comment="#").fillna("")
        os_["ticker"] = os_["ticker"].map(yahoo_symbol)
        os_ = os_[os_["ticker"].map(is_oslo)]
        os_["sector"] = os_["sector"].map(gics)
        os_["index"] = "OBX"
        os_["type"] = "Stock"
        frames.append(os_[["ticker", "sector", "name", "index", "type"]])
        bench = pd.DataFrame({"ticker": OSLO_BENCH_CANDIDATES, "sector": "Index", "name": "",
                              "index": "OSL_BENCH", "type": "Index"})
        frames.append(bench)
        sources["oslo"] = {"source": "tickers/oslo.csv", "count": int(len(os_))}
    uni = pd.concat(frames, ignore_index=True).drop_duplicates("ticker")
    log(f"universe: {len(uni)} tickers ({(uni['type'] == 'Stock').sum()} stocks, "
        f"{(uni['type'] == 'ETF').sum()} ETFs, {uni['ticker'].map(is_oslo).sum()} Oslo)")
    return uni.reset_index(drop=True), sources


# ---------- metadata (name, shares, sector), refreshed weekly ----------

META_COLS = ["ticker", "name", "shares", "sector", "updated"]


def _fetch_meta(t: str, is_etf: bool):
    """Name/sector from Ticker.info, company-level share count from fast_info.

    A partial result (e.g. info rate-limited but shares found) is saved with an
    'updated' date that makes it due again tomorrow. Nothing at all -> None.
    """
    today = dt.date.today()
    info, shares = {}, np.nan
    for attempt in range(3):
        tk = yf.Ticker(t)
        if not info:
            try:
                info = tk.get_info() or {}
            except Exception:  # noqa: BLE001
                info = {}
        if not is_etf and math.isnan(shares):
            try:
                shares = float(getattr(tk.fast_info, "shares", np.nan) or np.nan)
            except Exception:  # noqa: BLE001
                pass
        name = info.get("shortName") or info.get("longName") or ""
        if name and (is_etf or not math.isnan(shares)):
            break
        time.sleep(5 * (attempt + 1))
    if not name and math.isnan(shares):
        return None
    complete = bool(name) and (is_etf or not math.isnan(shares))
    updated = today if complete else today - dt.timedelta(days=META_MAX_AGE_DAYS)
    return {"ticker": t, "name": name, "shares": shares,
            "sector": info.get("sector") or "", "updated": updated.isoformat()}


def load_meta(universe: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    """Refresh entries older than 7 days (oldest first) within META_BUDGET_SEC.

    Failed lookups are not cached, so they are retried next run.
    """
    path = TICK / "meta.csv"
    meta = pd.read_csv(path, dtype={"ticker": str}) if path.exists() else pd.DataFrame(columns=META_COLS)
    for c in META_COLS:
        if c not in meta:
            meta[c] = np.nan
    meta = meta[META_COLS].drop_duplicates("ticker", keep="last")
    updated = meta.set_index("ticker")["updated"]
    cutoff = (dt.date.today() - dt.timedelta(days=META_MAX_AGE_DAYS)).isoformat()
    tickers = universe["ticker"].tolist()
    etfs = set(universe.loc[universe["type"] != "Stock", "ticker"])  # ETFs and indices: no share count
    due = [t for t in tickers if pd.isna(updated.get(t)) or str(updated.get(t)) <= cutoff]
    due.sort(key=lambda t: str(updated.get(t)) if pd.notna(updated.get(t)) else "")
    log(f"meta: {len(due)} of {len(tickers)} due (budget {META_BUDGET_SEC:.0f}s)")

    start, rows, failed = time.time(), [], 0
    with ThreadPoolExecutor(max_workers=META_WORKERS) as pool:
        pending = {}
        queue = iter(due)
        while True:
            while len(pending) < META_WORKERS and time.time() - start < META_BUDGET_SEC:
                t = next(queue, None)
                if t is None:
                    break
                pending[pool.submit(_fetch_meta, t, t in etfs)] = t
            if not pending:
                break
            fut = next(as_completed(pending))
            pending.pop(fut)
            r = fut.result()
            if r:
                rows.append(r)
            else:
                failed += 1
    if rows:
        new = pd.DataFrame(rows)
        meta = pd.concat([meta[~meta["ticker"].isin(new["ticker"])], new], ignore_index=True)
        meta.sort_values("ticker").to_csv(path, index=False)
    stats = {"due": len(due), "refreshed": len(rows), "failed": failed,
             "still_due": len(due) - len(rows) - failed, "seconds": round(time.time() - start)}
    log(f"meta: {stats}")
    return meta, stats


# ---------- prices ----------

def _download(batch):
    df = yf.download(batch, period=PRICE_PERIOD, interval="1d", auto_adjust=True,
                     group_by="column", threads=True, progress=False, timeout=30)
    if df is None or df.empty:
        return pd.DataFrame(), pd.DataFrame(), pd.DataFrame(), pd.DataFrame()
    c, v, h, lo = df["Close"], df["Volume"], df["High"], df["Low"]
    if isinstance(c, pd.Series):  # single ticker
        c, v, h, lo = (x.to_frame(batch[0]) for x in (c, v, h, lo))
    c = c.dropna(axis=1, how="all")  # tickers that failed come back as all-NaN columns
    return c, v[c.columns], h[c.columns], lo[c.columns]


def download_prices(tickers):
    """Return wide DataFrames of adjusted closes, volumes, highs and lows (dates x tickers).

    Missing tickers in each batch are retried with backoff, then once more in small
    batches; everything stops at PRICE_DEADLINE_SEC so a throttled run still finishes.
    """
    start = time.time()
    closes, vols, highs, lows, got = [], [], [], [], set()

    def remaining():
        return PRICE_DEADLINE_SEC - (time.time() - start)

    def fetch(batch, label):
        try:
            c, v, h, lo = _download(batch)
        except Exception as e:  # noqa: BLE001
            log(f"[warn] {label}: {e}")
            return 0
        new = [t for t in c.columns if t not in got]
        if new:
            closes.append(c[new])
            vols.append(v[new])
            highs.append(h[new])
            lows.append(lo[new])
            got.update(new)
        return len(new)

    batches = [tickers[i:i + BATCH] for i in range(0, len(tickers), BATCH)]
    for n, batch in enumerate(batches, 1):
        for attempt in range(4):
            if remaining() <= 0:
                break
            todo = [t for t in batch if t not in got]
            fetch(todo, f"batch {n}")
            missing = [t for t in batch if t not in got]
            if len(missing) <= max(2, 0.05 * len(batch)) or attempt == 3:
                break
            wait = min(10 * 2 ** attempt, max(0, remaining()))
            log(f"batch {n}/{len(batches)}: {len(missing)} missing, retry in {wait:.0f}s")
            time.sleep(wait)
        log(f"batch {n}/{len(batches)}: {len(got)} ok so far")
        if remaining() <= 0:
            log("[warn] price deadline reached; skipping remaining batches")
            break

    rest = [t for t in tickers if t not in got]
    if rest and remaining() > 0:
        log(f"retrying {len(rest)} missing tickers in small batches")
        for i in range(0, len(rest), 10):
            if remaining() <= 0:
                break
            fetch(rest[i:i + 10], "small batch")
    log(f"prices: {len(got)}/{len(tickers)} in {time.time() - start:.0f}s")
    if not closes:
        return pd.DataFrame(), pd.DataFrame(), pd.DataFrame(), pd.DataFrame()
    return (pd.concat(closes, axis=1), pd.concat(vols, axis=1),
            pd.concat(highs, axis=1), pd.concat(lows, axis=1))


def drop_unfinished_bars(close, vol, high, low, now=None):
    """Remove today's bar for each exchange whose session has not finished yet.

    GitHub sometimes starts the scheduled run hours late, and the extra Oslo run is in the US
    session. Without this, an intraday bar would be stored as that day's close.
    Returns the four frames and {exchange: dropped date} for status.json.
    """
    if close.empty:
        return close, vol, high, low, {}
    now = now or dt.datetime.now(dt.timezone.utc)
    idx = pd.DatetimeIndex(close.index)
    bar_dates = np.array([ts.date() for ts in idx])
    osl_cols = [c for c in close.columns if is_oslo(c)]
    groups = {"OSL": osl_cols, "US": [c for c in close.columns if not is_oslo(c)]}
    dropped = {}
    frames = [close.copy(), vol.copy(), high.copy(), low.copy()]
    for exch, cols in groups.items():
        tz, done = SESSION_DONE[exch]
        local = now.astimezone(ZoneInfo(tz))
        if not cols or local.time() >= done:
            continue
        rows = bar_dates == local.date()
        if not rows.any():
            continue
        for f in frames:
            fc = [c for c in cols if c in f.columns]
            f.loc[rows, fc] = np.nan
        dropped[exch] = local.date().isoformat()
    keep = frames[0].notna().any(axis=1).to_numpy()
    frames = [f.loc[keep] for f in frames]
    for exch, day in dropped.items():
        log(f"{exch}: session not finished, dropped intraday bar for {day}")
    return (*frames, dropped)


def _oslo_quote(t: str):
    """Last finished session from Yahoo's quote data for one Oslo symbol.

    Returns (date, close, high, low, volume) or None. The quote lives in the chart response's
    meta block (yfinance: Ticker.history_metadata), which carries the latest close even when the
    daily price history has not caught up yet.
    """
    tk = yf.Ticker(t)
    tk.history(period="5d", interval="1d", auto_adjust=True)
    md = tk.history_metadata or {}
    px, ts = md.get("regularMarketPrice"), md.get("regularMarketTime")
    if px is None or ts is None:
        return None
    if isinstance(ts, (int, float)):
        when = dt.datetime.fromtimestamp(ts, dt.timezone.utc)
    else:
        when = pd.Timestamp(ts).to_pydatetime()
        if when.tzinfo is None:
            when = when.replace(tzinfo=dt.timezone.utc)
    return (when.astimezone(ZoneInfo(OSLO_TZ)).date(), float(px),
            md.get("regularMarketDayHigh"), md.get("regularMarketDayLow"), md.get("regularMarketVolume"))


def patch_oslo_from_quotes(close, vol, high, low, now=None, quote_fn=None):
    """Add the latest finished Oslo session from the quote when the daily history lags.

    Yahoo's daily history for Oslo symbols is often one session behind between about midnight and
    late morning Oslo time, while the quote still shows the last close. For each Oslo column whose
    last bar is older than its quote, the quote's close/high/low/volume are added as that day's bar.
    A quote dated today only counts once the Oslo session is over (SESSION_DONE), so intraday prices
    are never stored as a close. The patched close is not dividend-adjusted; the next run's history
    replaces it. Returns the four frames and a dict for status.json.
    """
    cols = [c for c in close.columns if is_oslo(c) or c in OSLO_BENCH_CANDIDATES]
    info = {"patched": [], "failed": [], "history_as_of_date": None}
    if not cols or close.empty:
        return close, vol, high, low, info
    quote_fn = quote_fn or _oslo_quote
    now = now or dt.datetime.now(dt.timezone.utc)
    tz, done = SESSION_DONE["OSL"]
    local = now.astimezone(ZoneInfo(tz))
    idx = pd.DatetimeIndex(close.index)
    last = {c: close[c].last_valid_index() for c in cols}
    hist = pd.Series([v for v in last.values() if v is not None])
    if len(hist):
        info["history_as_of_date"] = pd.Timestamp(hist.mode().max()).date().isoformat()

    def stamp(day):
        ts = pd.Timestamp(day)
        return ts.tz_localize(idx.tz) if idx.tz is not None else ts

    frames = {"close": close, "vol": vol, "high": high, "low": low}
    with ThreadPoolExecutor(max_workers=4) as pool:
        futs = {pool.submit(quote_fn, c): c for c in cols}
        quotes = {}
        for f in as_completed(futs):
            c = futs[f]
            try:
                quotes[c] = f.result()
            except Exception as e:  # noqa: BLE001
                log(f"[warn] Oslo quote {c}: {e}")
                quotes[c] = None
    for c in cols:
        q = quotes.get(c)
        if q is None:
            info["failed"].append(c)
            continue
        day, px, hi, lo, vo = q
        if day > local.date() or (day == local.date() and local.time() < done):
            continue  # intraday (or clock skew): not a finished session
        lv = last[c]
        if lv is not None and pd.Timestamp(lv).date() >= day:
            continue  # history already has this session
        ts = stamp(day)
        for name, f in frames.items():
            if ts not in f.index:
                f.loc[ts] = np.nan
        frames["close"].loc[ts, c] = px
        if c in frames["high"].columns:
            frames["high"].loc[ts, c] = hi if hi is not None else px
        if c in frames["low"].columns:
            frames["low"].loc[ts, c] = lo if lo is not None else px
        if c in frames["vol"].columns:
            frames["vol"].loc[ts, c] = vo if vo is not None else np.nan
        info["patched"].append(c)
    if info["patched"]:
        for name in frames:
            frames[name] = frames[name].sort_index()
        log(f"Oslo: added the latest session from the quote for {len(info['patched'])} symbols "
            f"(history was at {info['history_as_of_date']})")
    if info["failed"]:
        log(f"[warn] Oslo: no quote for {', '.join(sorted(info['failed']))}")
    info["patched"].sort(); info["failed"].sort()
    return frames["close"], frames["vol"], frames["high"], frames["low"], info


def momentum_volume(s_full: pd.Series, vv: pd.Series) -> dict:
    """12-1 month momentum and the volume ratio of the last 5 sessions, as in backtest.py.

    mom_12_1: close 21 sessions ago / close 252 sessions ago - 1 (the year before the fall, skipping
    the latest month). vol_ratio5: average volume of the last 5 sessions / average volume of the
    60 sessions before them. NaN when the history is too short.
    """
    out = {"mom_12_1": np.nan, "vol_ratio5": np.nan}
    if len(s_full) > 252:
        out["mom_12_1"] = float(s_full.iloc[-22] / s_full.iloc[-253] - 1)
    v = vv.astype(float).where(lambda x: x > 0).dropna()
    if len(v) >= 45:
        base = v.iloc[-65:-5]
        if len(base) >= 40 and base.mean() > 0:
            out["vol_ratio5"] = float(v.iloc[-5:].mean() / base.mean())
    return out


# ---------- metrics ----------

def compute(universe, meta, close, vol, high=None, low=None) -> pd.DataFrame:
    rets = close.pct_change(fill_method=None)
    last_dates = close.apply(lambda s: s.last_valid_index())
    # reference session = most common last bar across tickers (robust to one odd bar),
    # worked out separately for each exchange because their holidays differ
    osl_mask = last_dates.index.map(is_oslo)
    us_dates, osl_dates = last_dates[~osl_mask].dropna(), last_dates[osl_mask].dropna()
    market_date = us_dates.mode().max() if len(us_dates) else None
    oslo_date = osl_dates.mode().max() if len(osl_dates) else None
    # Oslo benchmark: first candidate symbol that actually returned prices
    oslo_bench = next((b for b in OSLO_BENCH_CANDIDATES
                       if b in close.columns and close[b].dropna().size >= MIN_BARS), "")
    global OSLO_BENCH_USED
    OSLO_BENCH_USED = oslo_bench
    m = meta.set_index("ticker")
    rows = []
    for _, u in universe.iterrows():
        t = u["ticker"]
        if u["type"] == "Index" and t != oslo_bench:
            continue  # unused benchmark candidates are not reported
        osl = is_oslo(t) or (u["type"] == "Index")
        ref_date = oslo_date if osl else market_date
        rec = {"ticker": t, "type": u["type"], "sector": u["sector"], "index": u["index"],
               "exchange": "OSL" if osl else "US", "currency": "NOK" if osl else "USD"}
        s_full = close[t].dropna() if t in close.columns else pd.Series(dtype=float)
        s = s_full.iloc[-WINDOW_52W:]   # 52-week window for every price metric except momentum
        issues = []
        if len(s) < 2:
            issues.append("no_prices")
        else:
            px = s.iloc[-1]
            r = rets[t].dropna()
            v20 = r.iloc[-21:-1].std() if len(r) > 21 else np.nan  # 20 sessions before today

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
            # robust 60-session vol (jump days such as earnings gaps removed)
            v60 = signals.vol_before(r)
            rec["vol_60d"] = v60
            rec["z_1d_60"] = rec["chg_1d"] / v60 if v60 and v60 > 0 else np.nan
            rec["z_5d_60"] = rec["chg_5d"] / (v60 * math.sqrt(5)) if v60 and v60 > 0 else np.nan
            rec["from_200d_ma"] = signals.from_ma(s)
            rec.update(signals.high_profile(s))
            if high is not None and t in high.columns and low is not None and t in low.columns:
                rec["atr_14_pct"] = signals.atr_pct(s, high[t], low[t])
            vv = vol[t].dropna() if t in vol.columns else pd.Series(dtype=float)
            if len(vv) >= 5:
                rec["avg_traded_value_20d_m"] = (s.reindex(vv.index) * vv).iloc[-20:].mean() / 1e6
            rec.update(momentum_volume(s_full, vv))
            rec.update(signals.trend_profile(s_full))
            if s.index.max() != ref_date:
                issues.append(f"stale:{rec['as_of_date']}")
            if len(s) < MIN_BARS:
                issues.append("short_history")
            if not (v20 and v20 > 0):
                issues.append("no_vol")
        rec["data_ok"] = not issues
        rec["data_issue"] = ";".join(issues)

        mt = m.loc[t] if t in m.index else pd.Series(dtype=object)
        # name from the index list / extra.csv, else Yahoo
        rec["name"] = u["name"] if isinstance(u.get("name"), str) and u["name"] else (
            mt.get("name") if isinstance(mt.get("name"), str) else "")
        if rec["type"] == "Stock":
            if not rec["sector"]:
                rec["sector"] = gics(mt.get("sector"))
            sh = mt.get("shares")
            rec["mkt_cap_bn"] = rec.get("close", np.nan) * sh / 1e9 if pd.notna(sh) else np.nan
            rec["sector_etf"] = oslo_bench if osl else GICS_ETF.get(rec["sector"], "")
        elif rec["type"] == "Index":
            rec["mkt_cap_bn"] = np.nan
            rec["sector_etf"] = ""
        else:
            rec["mkt_cap_bn"] = np.nan
            rec["sector_etf"] = ETF_BENCHMARK.get(t, "SPY")
        rows.append(rec)
    out = pd.DataFrame(rows)

    by = out.set_index("ticker")
    for n in ("1d", "5d"):
        bench = out["sector_etf"].map(by[f"chg_{n}"]) if f"chg_{n}" in by else np.nan
        out[f"rel_{n}_vs_sector_etf"] = out.get(f"chg_{n}", np.nan) - bench

    # beta-adjusted residual vs the sector ETF (beta from 120 sessions ending 5 before the latest)
    extra = []
    for _, row in out.iterrows():
        t, b = row["ticker"], row.get("sector_etf")
        rec = {"beta_sector": np.nan, "idio_vol": np.nan}
        if (isinstance(b, str) and b and b in by.index and t in rets.columns and b in rets.columns
                and pd.notna(row.get("chg_1d"))):
            beta, idio = signals.beta_idio(rets[t], rets[b])
            rec.update({"beta_sector": beta, "idio_vol": idio})
            rec.update(signals.residual_moves(row["chg_1d"], row["chg_5d"], by.at[b, "chg_1d"],
                                              by.at[b, "chg_5d"], beta, idio))
        extra.append(rec)
    out = pd.concat([out.reset_index(drop=True), pd.DataFrame(extra)], axis=1)

    cols = ["ticker", "name", "type", "sector", "index", "as_of_date", "close",
            "chg_1d", "chg_5d", "chg_20d", "high_52w", "from_52w_high", "low_52w",
            "mkt_cap_bn", "avg_traded_value_20d_m", "vol_20d", "z_1d", "z_5d",
            "rel_1d_vs_sector_etf", "rel_5d_vs_sector_etf", "data_ok",
            "sector_etf", "data_issue",
            # added Nov 2026; existing columns above keep their meaning and order
            "vol_60d", "z_1d_60", "z_5d_60", "beta_sector", "idio_vol", "resid_1d", "resid_5d",
            "resid_z_1d", "resid_z_5d", "atr_14_pct", "from_200d_ma", "high_52w_date",
            "runup_into_high", "spike_high",
            # added Dec 2026 for Oslo Børs (US rows: exchange US, currency USD)
            "exchange", "currency",
            # added Dec 2026: filters from the backtest (sections 7-12 of data/backtest/summary.md)
            "mom_12_1", "vol_ratio5",
            # added Dec 2026: moving averages and MACD, for entry timing (backtest section 13)
            "from_sma20", "from_sma50", "sma50_vs_200", "macd_hist_pct", "macd_below_zero", "macd_up_days"]
    for c in cols:
        if c not in out:
            out[c] = np.nan
    out = out[cols]
    out["data_ok"] = out["data_ok"].map({True: "TRUE", False: "FALSE"})
    out["spike_high"] = out["spike_high"].map({True: "TRUE", False: "FALSE"}).fillna("FALSE")
    global OSLO_AS_OF
    OSLO_AS_OF = oslo_date.date().isoformat() if oslo_date is not None else None
    return out, (market_date.date().isoformat() if market_date is not None else None)


# ---------- estimates ----------

EST_MERGE = [c for c in estimates.COLS if c != "ticker"] + ["est_gap_5d"]


def pre_screen(out: pd.DataFrame) -> list[str]:
    """Stocks that tripped any loose trigger today, most severe residual z first."""
    ok = out[(out["type"] == "Stock") & (out["data_ok"].astype(str).str.upper() == "TRUE")]
    hit = np.zeros(len(ok), dtype=bool)
    for col, lim in PRE_SCREEN.items():
        hit |= (pd.to_numeric(ok[col], errors="coerce") <= lim).fillna(False).to_numpy()
    sel = ok[hit].copy()
    sel["_k"] = pd.to_numeric(sel["resid_z_5d"], errors="coerce").fillna(0)
    return sel.sort_values("_k")["ticker"].head(PRIORITY_MAX).tolist()


def add_estimates(out: pd.DataFrame, args, status: dict) -> pd.DataFrame:
    """Refresh estimates and merge them into the daily file. Never fails the run."""
    try:
        prio = pre_screen(out)
        others = out.loc[out["type"] == "Stock", "ticker"].tolist()
        path = DATA / ("test_estimates.csv" if args.limit else "estimates.csv")
        hist = None if args.limit else DATA / "estimates_history.csv"
        est, status["estimates"] = estimates.refresh(prio, others, path, hist, log=log)
        out = out.merge(est, on="ticker", how="left")
        # price change minus the change in next-year consensus EPS over the same week.
        # Only when the snapshot is from today, so the 7-day window lines up with chg_5d.
        fresh = out["est_date"] == dt.date.today().isoformat()
        out["est_gap_5d"] = np.where(fresh, out["chg_5d"] - out["eps_rev_7d_fy1"], np.nan)
    except Exception as e:  # noqa: BLE001
        traceback.print_exc()
        status["estimates"] = {"error": f"{type(e).__name__}: {e}"}
        for c in EST_MERGE:
            if c not in out:
                out[c] = np.nan
    return out


# ---------- main ----------

def run(args, status):
    universe, sources = build_universe()
    status["universe_sources"] = sources
    if args.limit:  # the limit applies to US stocks; Oslo (small) is always included in full
        us_stocks = universe[(universe["type"] == "Stock") & ~universe["ticker"].map(is_oslo)]
        universe = pd.concat([us_stocks.head(args.limit),
                              universe[(universe["type"] != "Stock") | universe["ticker"].map(is_oslo)]],
                             ignore_index=True)
    tickers = universe["ticker"].tolist()

    close, vol, high, low = download_prices(tickers)
    close, vol, high, low, status["unfinished_bars_dropped"] = drop_unfinished_bars(close, vol, high, low)
    close, vol, high, low, oslo_patch = patch_oslo_from_quotes(close, vol, high, low)
    meta, status["meta_refresh"] = load_meta(universe)
    if close.empty:
        raise RuntimeError("no prices downloaded for any ticker")
    out, as_of = compute(universe, meta, close, vol, high, low)
    out = add_estimates(out, args, status)

    osl = out[out["exchange"] == "OSL"]
    status["oslo"] = {"as_of_date": OSLO_AS_OF, "benchmark": OSLO_BENCH_USED or None,
                      "tickers_attempted": int((osl["type"] == "Stock").sum()),
                      "tickers_ok": int(((osl["type"] == "Stock") & (osl["data_ok"] == "TRUE")).sum()),
                      "history_as_of_date": oslo_patch.get("history_as_of_date"),
                      "patched_from_quote": oslo_patch.get("patched", []),
                      "quote_failed": oslo_patch.get("failed", [])}
    if len(osl) and not OSLO_BENCH_USED:
        log("[warn] no Oslo benchmark returned prices; Oslo rel_/resid_ columns are blank")

    n_ok = int((out["data_ok"] == "TRUE").sum())
    fail_rate = 1 - n_ok / len(out)
    missing_lists = [k for k, v in sources.items() if v["source"] == "none"]
    status.update({
        "as_of_date": as_of,
        "tickers_attempted": len(out),
        "tickers_ok": n_ok,
        "fail_rate": round(fail_rate, 4),
        "failed": out.loc[out["data_ok"] == "FALSE", "ticker"].tolist(),
        "failures": out.loc[out["data_ok"] == "FALSE", ["ticker", "data_issue"]]
                       .rename(columns={"data_issue": "issue"}).to_dict("records"),
    })
    reasons = []
    if fail_rate > FAIL_THRESHOLD:
        reasons.append(f"{fail_rate:.1%} of tickers failed (threshold {FAIL_THRESHOLD:.0%})")
    if missing_lists:
        reasons.append(f"constituent list unavailable: {', '.join(missing_lists)}")

    if n_ok / len(out) < MIN_OK_TO_PUBLISH:
        reasons.append(f"only {n_ok}/{len(out)} ok; latest.csv not overwritten")
        status["latest_written"] = False
    else:
        out.to_csv(DATA / ("test_latest.csv" if args.limit else "latest.csv"),
                   index=False, float_format="%.6g")
        if as_of and not args.limit:
            out.to_csv(HIST / f"{as_of}.csv", index=False, float_format="%.6g")
        status["latest_written"] = True
    cutoff = dt.date.today() - dt.timedelta(days=HISTORY_DAYS)
    for f in HIST.glob("*.csv"):
        try:
            if dt.date.fromisoformat(f.stem) < cutoff:
                f.unlink()
        except ValueError:
            pass
    return reasons


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=0, help="only the first N stocks (testing)")
    args = ap.parse_args()

    DATA.mkdir(exist_ok=True)
    HIST.mkdir(exist_ok=True)
    started = dt.datetime.now(dt.timezone.utc)
    status = {"run_started_utc": started.isoformat(timespec="seconds"), "as_of_date": None,
              "tickers_attempted": 0, "tickers_ok": 0, "fail_rate": 1.0, "failed": [],
              "latest_written": False}
    try:
        reasons = run(args, status)
    except Exception as e:  # noqa: BLE001
        traceback.print_exc()
        reasons = [f"crash: {type(e).__name__}: {e}"]
    status["degraded"] = bool(reasons)
    status["ok"] = not reasons
    status["failure_reason"] = "; ".join(reasons) or None
    status["limit"] = args.limit or None
    status["run_finished_utc"] = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
    status["yfinance_version"] = yf.__version__
    status["pandas_version"] = pd.__version__
    # --limit test runs never touch the files the scanner reads
    (DATA / ("test_status.json" if args.limit else "status.json")).write_text(json.dumps(status, indent=2) + "\n")
    log(json.dumps({k: v for k, v in status.items() if k not in ("failed", "failures")}))
    if reasons:
        log(f"DEGRADED: {status['failure_reason']}")
        sys.exit(1)  # data that arrived is still committed; non-zero exit -> GitHub failure email


if __name__ == "__main__":
    main()

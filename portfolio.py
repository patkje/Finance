"""Portfolio simulation of the oversold scan, with a market-stress gauge. Run by backtest.yml (mode=portfolio).

backtest.py measures single events. This asks what an ACCOUNT would have earned under the scan's real
rules, and whether that beats (a) SPY, (b) random stocks bought on the same days with the same rules.

Rules simulated (values from the tracker's Rules tab):
  - the scan sees the close of session t; orders fill at the close of t+1 (no same-close trading)
  - size = min(5%, 0.5% / stop distance); stop = 1 x ATR14 x sqrt(21), closes only, filled next close
  - max 2 names and 15% of the account per sector; max 3 new names a day; no re-entry for 63 sessions
  - no sale at a profit until 31 calendar days after purchase; a loss can be sold at any time
  - time exit after `hold` sessions; costs charged on every buy and sell
Idle money sits either in T-bills (BIL) or in SPY.

The score (0-10) is NOT simulated: it uses news judgement and estimates that have no history here.

Stress gauge = number of stocks that newly fell 25% below their 200-day average in the last 5 sessions
(a stock counts once per 63 sessions).

Caveats: survivorship bias (today's index members only), US$ returns, no tax, closes only.
"""

import argparse
import math
import os

os.environ.setdefault("PRICE_PERIOD", "10y")
os.environ.setdefault("PRICE_DEADLINE_SEC", "2400")

import numpy as np   # noqa: E402
import pandas as pd  # noqa: E402

import backtest as bt  # noqa: E402
import fetch           # noqa: E402

OUT = fetch.DATA / "backtest"
LOCK_DAYS = 31
COOLDOWN = 63
MAX_NEW = 3
COST = 0.0025          # per side, stocks: commission + FX + spread (assumption)
COST_IDLE = 0.0010     # per side, on money moved in or out of SPY when idle money sits there
STRESS_MIN = 6
SPLIT = "2023-01-01"   # rules judged before this date, checked after it
EXTRA = ["SPY", "BIL", "RSP", "MDY", "^VIX"]


def build_signals(close, vol, high, low, sector_of, earn) -> dict:
    """Arrays (sessions x stocks) known at each close. Same formulas as backtest.find_events."""
    stocks = [t for t in close.columns if t in sector_of and sector_of[t] in close.columns]
    idx = close["SPY"].dropna().index
    close, vol, high, low = (x.reindex(idx) for x in (close, vol, high, low))
    cs = close[stocks]
    rs = cs.pct_change(fill_method=None)
    cb = pd.DataFrame({t: close[sector_of[t]] for t in stocks})
    beta, idio = bt.rolling_beta(rs, cb.pct_change(fill_method=None))
    chg5 = cs.pct_change(5, fill_method=None)
    resid5 = chg5 - beta * cb.pct_change(5, fill_method=None)
    rz5 = resid5 / (idio * math.sqrt(5))
    hi52 = cs.rolling(252, min_periods=200).max()
    d200 = cs / cs.rolling(200, min_periods=150).mean() - 1
    at_high = cs >= hi52
    run10 = cs.pct_change(10, fill_method=None)
    spike = ((run10.rolling(21, min_periods=1).max() >= 0.40) & at_high).astype(float)
    last_spike = spike.where(at_high).ffill().fillna(0).astype(bool)
    tv = (cs * vol[stocks]).rolling(20).mean() / 1e6
    seasoned = cs.notna() & (cs.notna().cumsum() > 252)
    ok = ((tv >= bt.MIN_TV_M) & seasoned).to_numpy()
    recent_earn = np.zeros(cs.shape, bool)
    known = np.zeros(cs.shape[1], bool)
    for k, t in enumerate(stocks):
        ed = earn.get(t)
        if ed is None:
            continue
        known[k] = True
        for p in idx.searchsorted(ed):
            # the report day and the 5 sessions after it
            recent_earn[p:p + 6, k] = True
    deep_now = ((d200 <= -0.25) & ~last_spike).to_numpy() & ok
    return {"idx": idx, "stocks": stocks, "px": cs.ffill().to_numpy(), "ok": ok,
            "sector": np.array([sector_of[t] for t in stocks]),
            "atr": bt.atr(cs, high[stocks], low[stocks]).to_numpy(),
            "d200": d200.to_numpy(), "rz5": rz5.to_numpy(),
            "deep": deep_now & (chg5 > -0.15).to_numpy(),
            "resid": ((rz5 <= -2.5) & (resid5 <= -0.08)).to_numpy() & ok,
            "quiet": ~recent_earn & known, "stress": stress_gauge(deep_now),
            "vix": close["^VIX"].ffill().to_numpy() if "^VIX" in close else np.full(len(idx), np.nan),
            "bench": close[[c for c in EXTRA if c in close and c != "^VIX"]].ffill()}


def stress_gauge(deep_now: np.ndarray, window=5, cooldown=COOLDOWN) -> np.ndarray:
    last = np.full(deep_now.shape[1], -10 ** 9)
    new = np.zeros(len(deep_now))
    for i in range(len(deep_now)):
        hit = deep_now[i] & (i - last >= cooldown)
        last[hit] = i
        new[i] = hit.sum()
    return pd.Series(new).rolling(window, min_periods=1).sum().to_numpy()


def picks(s: dict, kind: str) -> list:
    """Ranked stock positions to consider at each close."""
    out = []
    for i in range(len(s["idx"])):
        deep = np.flatnonzero(s["deep"][i])
        deep = list(deep[np.argsort(s["d200"][i, deep])])
        res = np.flatnonzero(s["resid"][i] & (s["quiet"][i] if kind != "resid_all" else True))
        res = list(res[np.argsort(s["rz5"][i, res])])
        if kind == "deep":
            p = deep
        elif kind in ("resid_quiet", "resid_all"):
            p = res
        elif kind == "both":
            p = res + [k for k in deep if k not in set(res)]
        elif kind == "deep_stress":
            p = deep if s["stress"][i] >= STRESS_MIN else []
        elif kind == "deep_calm":
            p = deep if s["stress"][i] < STRESS_MIN else []
        elif kind == "deep_vix20":
            p = deep if s["vix"][i] >= 20 else []
        else:
            raise ValueError(kind)
        out.append(p)
    return out


def simulate(s: dict, cand: list, hold=63, idle="BIL", start=253, end=None, sector_names=2, sector_cap=0.15,
             max_new=MAX_NEW, cost=COST, max_size=0.05, risk=0.005, rng=None, match=False, wipe=0.0, wipe_ret=-0.6,
             wipe_rng=None):
    """Returns (daily equity Series, trades DataFrame, invested share Series).

    rng: placebo mode. Each name the rules would buy is replaced by a random eligible stock, any sector
    with room, on the same day (match=True: one of the 40 stocks closest in ATR). wipe: chance that a trade ends at `wipe_ret` (stands in for delisted losers).
    """
    px, atr, sec, idx = s["px"], s["atr"], s["sector"], s["idx"]
    n = len(idx) if end is None else end
    ib = s["bench"][idle].to_numpy()
    ci = COST_IDLE if idle != "BIL" else 0.0
    cash, pos, eq, inv, trades = 1.0, {}, [], [], []
    last_entry = {}
    sells, buys = [], []

    def close_pos(k, i, why):
        nonlocal cash
        p = pos.pop(k)
        price = px[i, k]
        if p["wiped"]:
            price, why = p["px"] * (1 + wipe_ret), "wiped"
        val = p["sh"] * price
        cash += val * (1 - cost - ci)
        trades.append({"ticker": s["stocks"][k], "sector": sec[k], "entry": idx[p["i"]], "exit": idx[i],
                       "ret": price / p["px"] * (1 - cost) / (1 + cost) - 1, "size": p["size"],
                       "sessions": i - p["i"], "why": why,
                       "spy": s["bench"]["SPY"].iloc[i] / s["bench"]["SPY"].iloc[p["i"]] - 1})

    for i in range(start, n):
        if i > start and ib[i - 1] > 0:
            cash *= ib[i] / ib[i - 1]
        # 1. fill yesterday's orders at today's close
        for k, why in sells:
            p = pos[k]
            if px[i, k] > p["px"] and (idx[i] - idx[p["i"]]).days < LOCK_DAYS:
                continue                                   # rebounded: a profit sale is still locked
            close_pos(k, i, why)
        equity = cash + sum(p["sh"] * px[i, k] for k, p in pos.items())
        for k, stop in buys:
            size = min(max_size, risk / abs(stop))
            in_sec = [q for q in pos if sec[q] == sec[k]]
            held = sum(pos[q]["sh"] * px[i, q] for q in in_sec) / equity
            spend = size * equity
            if (k in pos or len(in_sec) >= sector_names or held + size > sector_cap
                    or spend * (1 + cost + ci) > cash or not px[i, k] > 0):
                continue
            cash -= spend * (1 + cost + ci)
            pos[k] = {"sh": spend / px[i, k], "px": px[i, k], "i": i, "stop": px[i, k] * (1 + stop),
                      "size": size, "wiped": bool(wipe and wipe_rng.random() < wipe)}
            last_entry[k] = i
        value = sum(p["sh"] * px[i, k] for k, p in pos.items())
        eq.append(cash + value)
        inv.append(value / (cash + value))
        # 2. decide at today's close, fill tomorrow
        sells = []
        for k, p in pos.items():
            if px[i, k] <= p["stop"]:
                sells.append((k, "stop"))
            elif i + 1 - p["i"] >= hold:
                sells.append((k, "time"))
        buys, leaving, taken = [], {k for k, _ in sells}, {}
        for q in pos:
            if q not in leaving:
                taken[sec[q]] = taken.get(sec[q], 0) + 1
        pool = None
        for k in cand[i]:
            if len(buys) >= max_new:
                break
            if k in pos or i - last_entry.get(k, -10 ** 9) < COOLDOWN or taken.get(sec[k], 0) >= sector_names:
                continue
            if rng is not None:
                if pool is None:
                    pool = [int(q) for q in rng.permutation(np.flatnonzero(s["ok"][i]))]
                chosen = {b[0] for b in buys}
                near = pool
                if match:
                    near = sorted(pool, key=lambda q: abs(atr[i, q] - atr[i, k]) if atr[i, q] > 0 else 9.0)[:40]
                    near = [near[j] for j in rng.permutation(len(near))]
                k = next((q for q in near if q not in pos and q not in chosen
                          and i - last_entry.get(q, -10 ** 9) >= COOLDOWN
                          and taken.get(sec[q], 0) < sector_names), None)
                if k is None:
                    break
            a = atr[i, k]
            stop = max(-0.5, -a * math.sqrt(21)) if a > 0 else -0.12
            buys.append((k, stop))
            taken[sec[k]] = taken.get(sec[k], 0) + 1
    last = n - 1
    for k in list(pos):
        close_pos(k, last, "open at end")
    dates = idx[start:n]
    return pd.Series(eq, dates), pd.DataFrame(trades), pd.Series(inv, dates)


# ---------- statistics ----------

def perf(e: pd.Series, spy: pd.Series, rf: pd.Series) -> dict:
    e = e / e.iloc[0]
    yrs = (e.index[-1] - e.index[0]).days / 365.25
    r = e.pct_change().dropna()
    rs = spy.reindex(e.index).pct_change().dropna()
    f = rf.reindex(e.index).pct_change().dropna()
    m, ms, mf = ((1 + x).resample("ME").prod() - 1 for x in (r, rs, f))
    y, x = (m - mf).to_numpy(), (ms - mf).to_numpy()
    X = np.column_stack([np.ones(len(x)), x])
    coef, *_ = np.linalg.lstsq(X, y, rcond=None)
    res = y - X @ coef
    cov = res @ res / (len(y) - 2) * np.linalg.inv(X.T @ X)
    ex = r - f
    return {"cagr": e.iloc[-1] ** (1 / yrs) - 1, "vol": r.std() * 252 ** .5,
            "sharpe": ex.mean() / ex.std() * 252 ** .5 if ex.std() > 0 else np.nan,
            "maxdd": (e / e.cummax() - 1).min(), "beta": coef[1], "alpha": coef[0] * 12,
            "alpha_t": coef[0] / cov[0, 0] ** .5 if cov[0, 0] > 1e-18 else np.nan}


def boot_diff(e, spy, n=2000, block=6, seed=1):
    """5-95% interval of the yearly log-return gap to SPY: 6-month blocks."""
    g = (np.log(e).diff() - np.log(spy.reindex(e.index)).diff()).dropna().resample("ME").sum().to_numpy()
    rng = np.random.default_rng(seed)
    k = math.ceil(len(g) / block)
    st = rng.integers(0, len(g) - block + 1, (n, k))
    means = np.array([np.concatenate([g[a:a + block] for a in row])[:len(g)].mean() * 12 for row in st])
    return np.percentile(means, [5, 95])


def pc(x, d=1):
    return "n/a" if pd.isna(x) else f"{x * 100:+.{d}f}%"


def perf_row(name, e, spy, rf, tr=None, inv=None):
    p = perf(e, spy, rf)
    cells = [name, pc(p["cagr"]), f"{p['vol'] * 100:.1f}%", f"{p['sharpe']:.2f}", pc(p["maxdd"]),
             f"{p['beta']:.2f}", pc(p["alpha"]), f"{p['alpha_t']:.1f}"]
    if tr is None:
        cells += ["", "", "", "", ""]
    else:
        cells += [f"{inv.mean() * 100:.0f}%", str(len(tr)), f"{(tr.ret > 0).mean() * 100:.0f}%",
                  f"{pc(tr.ret.mean())} / {pc(tr.ret.median())}", pc((tr.ret - tr.spy).mean())]
    return "| " + " | ".join(cells) + " |"


HEAD = ("| strategy | CAGR | vol | Sharpe | max drawdown | beta | alpha/yr | t | invested | trades | win rate | "
        "trade mean / median | vs SPY same days |\n|" + "---|" * 13)
KINDS = {"both": "Both triggers (closest to today's scan)", "resid_all": "Main residual-z trigger, all",
         "resid_quiet": "Main residual-z trigger, no earnings", "deep": "Deep drawdown, always",
         "deep_stress": f"Deep drawdown, stress >= {STRESS_MIN}", "deep_calm": f"Deep drawdown, stress < {STRESS_MIN}",
         "deep_vix20": "Deep drawdown, VIX >= 20"}


def report(s: dict, placebo=200) -> tuple[str, pd.DataFrame, pd.DataFrame]:
    idx, B = s["idx"], s["bench"]
    start, n = 253, len(idx)
    cut = int(idx.searchsorted(pd.Timestamp(SPLIT)))
    spy, rf = B["SPY"], B["BIL"]
    P = {k: picks(s, k) for k in KINDS}
    L = [f"# Portfolio simulation ({idx[-1].date()})", "",
         f"{len(s['stocks'])} current index members, {idx[start].date()} to {idx[-1].date()}. "
         f"Costs {COST:.2%} per side. {s['quiet'].any(axis=0).sum()} stocks have earnings dates.", "",
         "**Survivorship bias flatters every stock-picking row.** The scan's 0-10 score is not simulated. "
         "The stress threshold was picked after looking at all years, so the 2023+ check of it is not clean.", ""]
    curves, trades = {"SPY": spy.iloc[start:]}, []

    L += ["## 1. Account results, idle money in T-bills (63-session hold)", HEAD]
    keep = {}
    for k, nm in KINDS.items():
        e, t, inv = simulate(s, P[k], start=start)
        keep[k] = (e, t, inv)
        curves[k] = e
        trades.append(t.assign(strategy=k))
        L.append(perf_row(nm, e, spy, rf, t, inv))
    univ = pd.DataFrame(np.where(s["ok"], 1.0, np.nan), idx).shift(1)
    ew = (pd.DataFrame(s["px"], idx).pct_change(fill_method=None) * univ).mean(axis=1).iloc[start:]
    ew = (1 + ew.fillna(0)).cumprod()
    L.append(perf_row("SPY (buy and hold)", spy.iloc[start:], spy, rf))
    if "RSP" in B:
        L.append(perf_row("RSP (equal-weight S&P 500 ETF)", B["RSP"].iloc[start:], spy, rf))
    if "MDY" in B:
        L.append(perf_row("MDY (S&P 400 ETF)", B["MDY"].iloc[start:], spy, rf))
    L.append(perf_row("All today's members, equal weight (shows the bias)", ew, spy, rf))

    L += ["", "## 2. Same, idle money in SPY (is it better than just holding SPY?)", HEAD]
    for k, nm in KINDS.items():
        e, t, inv = simulate(s, P[k], start=start, idle="SPY")
        curves[k + "_spy"] = e
        lo, hi = boot_diff(e, spy)
        L.append(perf_row(nm, e, spy, rf, t, inv) + f" gap to SPY {pc(lo)} to {pc(hi)} a year (90%)")

    L += ["", f"## 3. Before and after {SPLIT} (fresh account in each period, T-bills)", HEAD]
    for k in ("both", "resid_quiet", "deep", "deep_stress"):
        for nm, a, b in (("before", start, cut), ("after", cut, n)):
            e, t, inv = simulate(s, P[k], start=a, end=b)
            L.append(perf_row(f"{KINDS[k]}: {nm}", e, spy, rf, t, inv))
    for k in ("both", "deep", "deep_stress"):
        for nm, a, b in (("before", start, cut), ("after", cut, n)):
            e, t, inv = simulate(s, P[k], start=a, end=b, idle="SPY")
            L.append(perf_row(f"{KINDS[k]}, idle in SPY: {nm}", e, spy, rf, t, inv))
    L.append(perf_row("SPY: before", spy.iloc[start:cut], spy, rf))
    L.append(perf_row("SPY: after", spy.iloc[cut:], spy, rf))

    L += ["", f"## 4. Placebo: other stocks, same days, same rules ({placebo} runs each)",
          "| strategy | comparison | real CAGR | placebo CAGR median (5-95%) | share of placebo runs beaten | "
          "real trade mean | placebo trade mean |", "|---|---|---|---|---|---|---|"]
    for k in ("both", "resid_quiet", "deep", "deep_stress"):
        for match, lab in ((False, "any random stock"), (True, "random stock, similar volatility")):
            c, tm = [], []
            for r in range(placebo):
                e, t, _ = simulate(s, P[k], start=start, rng=np.random.default_rng(r), match=match)
                c.append(perf(e, spy, rf)["cagr"])
                tm.append(t.ret.mean())
            real = perf(keep[k][0], spy, rf)["cagr"]
            q = np.percentile(c, [5, 50, 95])
            L.append(f"| {KINDS[k]} | {lab} | {pc(real)} | {pc(q[1])} ({pc(q[0])} to {pc(q[2])}) | "
                     f"{np.mean(np.array(c) < real):.0%} | {pc(keep[k][1].ret.mean())} | {pc(np.mean(tm))} |")

    L += ["", "## 5. Sensitivity (T-bills)", HEAD]
    for k in ("deep", "deep_stress"):
        for nm, kw in (("hold 23 sessions (just past the lock)", {"hold": 23}), ("hold 126 sessions", {"hold": 126}),
                       ("costs 0.50% per side", {"cost": 0.005}),
                       ("4 names / 30% per sector", {"sector_names": 4, "sector_cap": 0.30}),
                       ("double size (1% risk, 10% cap), 30% sector",
                        {"risk": 0.01, "max_size": 0.10, "sector_cap": 0.30}),
                       ("3% of trades end at -60%", {"wipe": 0.03}), ("6% of trades end at -60%", {"wipe": 0.06})):
            if "wipe" in kw:    # average over seeds: show the run with the median final value
                runs = [simulate(s, P[k], start=start, wipe_rng=np.random.default_rng(r), **kw) for r in range(41)]
                e, t, inv = sorted(runs, key=lambda z: z[0].iloc[-1])[20]
            else:
                e, t, inv = simulate(s, P[k], start=start, **kw)
            L.append(perf_row(f"{KINDS[k]}: {nm}", e, spy, rf, t, inv))

    L += ["", "## 6. Calendar years", "| year | " + " | ".join(KINDS[k] for k in ("both", "deep", "deep_stress"))
          + " | SPY |", "|" + "---|" * 5]
    ys = {k: curves[k].resample("YE").last().pct_change() for k in ("both", "deep", "deep_stress", "SPY")}
    for k in ys:
        ys[k].iloc[0] = curves[k].resample("YE").last().iloc[0] / curves[k].iloc[0] - 1
    for d in ys["SPY"].index:
        L.append(f"| {d.year} | " + " | ".join(pc(ys[k][d]) for k in ("both", "deep", "deep_stress", "SPY")) + " |")

    g = pd.Series(s["stress"], idx).iloc[start:]
    v = pd.Series(s["vix"], idx).iloc[start:]
    L += ["", "## 7. Stress gauge", f"Days at {STRESS_MIN} or more: {(g >= STRESS_MIN).mean():.0%}. Latest: "
          f"{g.iloc[-1]:.0f} (VIX {v.iloc[-1]:.1f}).", "",
          "| year | average gauge | highest | share of days >= " + str(STRESS_MIN) + " |", "|---|---|---|---|"]
    for y, q in g.groupby(g.index.year):
        L.append(f"| {y} | {q.mean():.1f} | {q.max():.0f} | {(q >= STRESS_MIN).mean():.0%} |")
    cv = pd.DataFrame({k: e / e.iloc[0] for k, e in curves.items()})
    cv["stress"], cv["vix"] = g, v
    return "\n".join(L), cv, pd.concat(trades)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--earnings-budget", type=float, default=1500)
    ap.add_argument("--placebo", type=int, default=200)
    ap.add_argument("--save-inputs", default="")
    ap.add_argument("--load-inputs", default="")
    a = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    if a.load_inputs:
        d = pd.read_pickle(a.load_inputs)
    else:
        uni, _ = fetch.build_universe()
        st = uni[(uni["type"] == "Stock") & ~uni["ticker"].map(fetch.is_oslo)]
        if a.limit:
            st = st.head(a.limit)
        sector_of = {r.ticker: fetch.GICS_ETF.get(r.sector, "SPY") for r in st.itertuples()}
        px = fetch.download_prices(list(sector_of) + sorted(set(fetch.GICS_ETF.values()) | set(EXTRA)))
        earn = bt.earnings_dates(list(sector_of), a.earnings_budget) if a.earnings_budget > 0 else {}
        d = {"px": px, "sector_of": sector_of, "earn": earn}
        if a.save_inputs:
            pd.to_pickle(d, a.save_inputs)
    s = build_signals(*d["px"], d["sector_of"], d["earn"])
    txt, curves, trades = report(s, a.placebo)
    (OUT / "portfolio.md").write_text(txt + "\n")
    curves.to_csv(OUT / "portfolio_curves.csv.gz", float_format="%.5g")
    trades.to_csv(OUT / "portfolio_trades.csv.gz", index=False, float_format="%.5g")
    fetch.log(f"portfolio: {len(trades)} trades written to {OUT}")


if __name__ == "__main__":
    main()

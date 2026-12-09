"""Pure signal functions shared by fetch.py (daily file) and backtest.py.

Everything here takes pandas objects and does no I/O, so it can be tested offline.
Returns are simple daily returns; changes are fractions (-0.18 = -18%).
"""

import math

import numpy as np
import pandas as pd

JUMP_MADS = 5.0        # a day further than this many robust sigmas from the median is a "jump"
VOL_WINDOW = 60        # sessions for the robust volatility, ending the session before the latest
BETA_WINDOW = 120      # sessions for beta vs the sector ETF ...
BETA_GAP = 5           # ... ending this many sessions before the latest, so the event is not in it
MIN_OBS = 40
SPIKE_RUNUP = 0.40     # a 52-week high reached after a +40% run in 10 sessions is a "spike high"
SPIKE_LOOKBACK = 10


def robust_std(r: pd.Series) -> float:
    """Std of daily returns with jump days (earnings gaps etc.) removed.

    A day is a jump when it is more than JUMP_MADS robust sigmas (1.4826 x MAD) from the median.
    """
    r = pd.Series(r).dropna()
    if len(r) < MIN_OBS // 2:
        return np.nan
    med = r.median()
    mad = (r - med).abs().median() * 1.4826
    if not mad > 0:
        return float(r.std())
    kept = r[(r - med).abs() <= JUMP_MADS * mad]
    return float(kept.std()) if len(kept) >= MIN_OBS // 2 else float(r.std())


def vol_before(r: pd.Series, end: int = -1, window: int = VOL_WINDOW) -> float:
    """Robust vol over `window` sessions ending just before position `end` (default: the latest)."""
    r = pd.Series(r).dropna()
    stop = len(r) + end if end < 0 else end
    return robust_std(r.iloc[max(0, stop - window):stop])


def beta_idio(rs: pd.Series, rb: pd.Series, end: int = -1) -> tuple[float, float]:
    """Beta of stock returns `rs` on benchmark returns `rb`, and the robust std of the residual.

    Uses BETA_WINDOW sessions ending BETA_GAP sessions before position `end`, so a crash
    being measured does not drag its own beta. Beta is clipped to [0, 3].
    """
    df = pd.concat([rs, rb], axis=1, keys=["s", "b"]).dropna()
    if df.empty:
        return np.nan, np.nan
    stop = len(df) + end + 1 - BETA_GAP if end < 0 else end + 1 - BETA_GAP
    w = df.iloc[max(0, stop - BETA_WINDOW):max(0, stop)]
    if len(w) < MIN_OBS or not w["b"].var() > 0:
        return np.nan, np.nan
    beta = float(np.clip(w["s"].cov(w["b"]) / w["b"].var(), 0.0, 3.0))
    return beta, robust_std(w["s"] - beta * w["b"])


def atr_pct(close: pd.Series, high: pd.Series, low: pd.Series, n: int = 14) -> float:
    """Average true range over the last n sessions, as a fraction of the latest close."""
    df = pd.concat([close, high, low], axis=1, keys=["c", "h", "l"]).dropna()
    if len(df) < n + 1:
        return np.nan
    prev = df["c"].shift(1)
    tr = pd.concat([df["h"] - df["l"], (df["h"] - prev).abs(), (df["l"] - prev).abs()], axis=1).max(axis=1)
    return float(tr.iloc[-n:].mean() / df["c"].iloc[-1])


def high_profile(s: pd.Series) -> dict:
    """Date of the 52-week (window) closing high and whether it was a spike high."""
    s = pd.Series(s).dropna()
    if s.empty:
        return {"high_52w_date": None, "runup_into_high": np.nan, "spike_high": False}
    pos = int(np.argmax(s.values))
    # largest 10-session run-up in the 20 sessions up to the high (catches a spike that
    # kept grinding a little higher afterwards)
    lo = max(SPIKE_LOOKBACK, pos - 20)
    ups = [s.iloc[k] / s.iloc[k - SPIKE_LOOKBACK] - 1 for k in range(lo, pos + 1)]
    runup = float(max(ups)) if ups else np.nan
    return {"high_52w_date": s.index[pos].date().isoformat(),
            "runup_into_high": runup,
            "spike_high": bool(runup >= SPIKE_RUNUP) if not math.isnan(runup) else False}


def from_ma(s: pd.Series, n: int = 200, min_obs: int = 150) -> float:
    s = pd.Series(s).dropna()
    if len(s) < min_obs:
        return np.nan
    return float(s.iloc[-1] / s.iloc[-n:].mean() - 1)


def residual_moves(chg_1d, chg_5d, bench_1d, bench_5d, beta, idio):
    """Beta-adjusted residual moves and their z-scores (5d uses idio x sqrt(5))."""
    out = {"resid_1d": np.nan, "resid_5d": np.nan, "resid_z_1d": np.nan, "resid_z_5d": np.nan}
    if beta is None or (isinstance(beta, float) and math.isnan(beta)):
        return out
    out["resid_1d"] = chg_1d - beta * bench_1d
    out["resid_5d"] = chg_5d - beta * bench_5d
    if idio and idio > 0:
        out["resid_z_1d"] = out["resid_1d"] / idio
        out["resid_z_5d"] = out["resid_5d"] / (idio * math.sqrt(5))
    return out


def stop_and_size(atr: float, risk_per_trade: float, atr_months: float, max_size: float,
                  fallback_stop: float) -> tuple[float, float]:
    """Stop distance (fraction, negative) and position size (fraction of account).

    Stop = atr_months x one month of typical movement (ATR14 x sqrt(21)), because a Locked
    holding must survive at least a month. Size = risk_per_trade / |stop|, capped at max_size.
    Falls back to `fallback_stop` (e.g. -0.12) when ATR is missing.
    """
    if atr and atr > 0:
        stop = -atr_months * atr * math.sqrt(21)
    else:
        stop = fallback_stop
    stop = max(stop, -0.5)
    size = min(max_size, risk_per_trade / abs(stop)) if stop < 0 else max_size
    return stop, size


# ---------- trend and MACD (added Dec 2026) ----------

def macd_frame(close, fast: int = 12, slow: int = 26, signal: int = 9):
    """MACD line, signal line and histogram (all in price units) for a Series or DataFrame."""
    macd = close.ewm(span=fast, adjust=False).mean() - close.ewm(span=slow, adjust=False).mean()
    sig = macd.ewm(span=signal, adjust=False).mean()
    return macd, sig, macd - sig


def trend_profile(s: pd.Series) -> dict:
    """Latest moving-average and MACD readings for one close series.

    from_sma20 / from_sma50: close vs its 20 / 50-session average. sma50_vs_200: 50-day average vs
    the 200-day (positive = golden-cross side). macd_hist_pct: MACD histogram as a fraction of the
    close (positive = MACD above its signal line). macd_below_zero: MACD line below zero (a cross
    there is the early, still-in-downtrend signal). macd_up_days: sessions since the histogram turned
    positive (0 = turned today), NaN while it is negative.
    """
    out = {k: np.nan for k in ("from_sma20", "from_sma50", "sma50_vs_200", "macd_hist_pct",
                               "macd_up_days")}
    out["macd_below_zero"] = np.nan
    s = s.dropna()
    if len(s) < 35:
        return out
    px = float(s.iloc[-1])
    out["from_sma20"] = px / s.iloc[-20:].mean() - 1
    if len(s) >= 50:
        out["from_sma50"] = px / s.iloc[-50:].mean() - 1
    if len(s) >= 200:
        out["sma50_vs_200"] = s.iloc[-50:].mean() / s.iloc[-200:].mean() - 1
    macd, _, hist = macd_frame(s)
    out["macd_hist_pct"] = float(hist.iloc[-1] / px)
    out["macd_below_zero"] = bool(macd.iloc[-1] < 0)
    if hist.iloc[-1] > 0:
        neg = np.flatnonzero(hist.to_numpy() <= 0)
        out["macd_up_days"] = float(len(hist) - 1 - neg[-1] - 1) if len(neg) else np.nan
    return out

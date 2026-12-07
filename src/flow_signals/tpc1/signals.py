"""TPC-1 daily features. Every value on row t uses bars up to and including t only."""

from __future__ import annotations

import numpy as np
import pandas as pd

from flow_signals.tpc1.rules import RULES


def sma(x: pd.Series, n: int) -> pd.Series:
    return x.rolling(n, min_periods=n).mean()


def wilder_rsi(close: pd.Series, n: int) -> pd.Series:
    """Wilder RSI: the first average is a simple mean of n changes, then (prev*(n-1)+x)/n."""

    delta = close.diff()
    gain, loss = delta.clip(lower=0.0), (-delta).clip(lower=0.0)
    avg_g = pd.Series(np.nan, index=close.index)
    avg_l = pd.Series(np.nan, index=close.index)
    if len(close) <= n:
        return avg_g
    avg_g.iloc[n] = gain.iloc[1 : n + 1].mean()
    avg_l.iloc[n] = loss.iloc[1 : n + 1].mean()
    for i in range(n + 1, len(close)):
        avg_g.iloc[i] = (avg_g.iloc[i - 1] * (n - 1) + gain.iloc[i]) / n
        avg_l.iloc[i] = (avg_l.iloc[i - 1] * (n - 1) + loss.iloc[i]) / n
    rs = avg_g / avg_l
    rsi = 100.0 - 100.0 / (1.0 + rs)
    return rsi.where(avg_l > 0, 100.0).where(avg_g.notna())


def wilder_atr(high: pd.Series, low: pd.Series, close: pd.Series, n: int = 14) -> pd.Series:
    prev = close.shift(1)
    tr = pd.concat([high - low, (high - prev).abs(), (low - prev).abs()], axis=1).max(axis=1)
    tr.iloc[0] = high.iloc[0] - low.iloc[0]
    atr = pd.Series(np.nan, index=close.index)
    if len(close) <= n:
        return atr
    atr.iloc[n] = tr.iloc[1 : n + 1].mean()
    for i in range(n + 1, len(close)):
        atr.iloc[i] = (atr.iloc[i - 1] * (n - 1) + tr.iloc[i]) / n
    return atr


def features(bars: pd.DataFrame) -> pd.DataFrame:
    """Per-symbol features. `bars` has date, open, high, low, close, volume in date order."""

    c, h, lo, v = (bars[k].astype(float) for k in ("close", "high", "low", "volume"))
    out = pd.DataFrame({"date": bars["date"].astype(str).to_numpy()}, index=bars.index)
    out["open"] = bars["open"].astype(float)
    out["high"] = h
    out["low"] = lo
    out["close"] = c
    out["sma200"] = sma(c, RULES["sma_trend"])
    out["sma50"] = sma(c, 50)
    out["sma5"] = sma(c, RULES["exit_sma"])
    out["mom12_1"] = c.shift(RULES["mom_to"]) / c.shift(RULES["mom_from"]) - 1.0
    out["rsi2"] = wilder_rsi(c, 2)
    out["rsi14"] = wilder_rsi(c, 14)
    out["atr14"] = wilder_atr(h, lo, c, 14)
    out["ret63"] = c / c.shift(RULES["rs_days"]) - 1.0
    out["low20"] = lo.rolling(
        RULES["support_low_days"], min_periods=RULES["support_low_days"]
    ).min()
    out["vol_ratio"] = v / v.rolling(20, min_periods=20).mean().shift(1)
    out["div14"] = rsi_divergence(c, out["rsi14"], RULES["div_days"])
    out["ret"] = c.pct_change()
    return out


def rsi_divergence(close: pd.Series, rsi: pd.Series, days: int) -> pd.Series:
    """Bullish divergence at t: close at a lower low than the prior `days` window's low while RSI
    makes a higher low than the RSI at that prior low."""

    out = pd.Series(False, index=close.index)
    for i in range(days, len(close)):
        window = close.iloc[i - days : i]
        if window.empty or pd.isna(rsi.iloc[i]):
            continue
        j = window.idxmin()
        out.iloc[i] = bool(close.iloc[i] < window.min() and rsi.iloc[i] > rsi.loc[j])
    return out


def beta(sym_ret: pd.Series, spy_ret: pd.Series, n: int = 60) -> float | None:
    joined = pd.concat([sym_ret, spy_ret], axis=1).dropna().iloc[-n:]
    if len(joined) < n // 2 or joined.iloc[:, 1].var() == 0:
        return None
    return float(joined.cov().iloc[0, 1] / joined.iloc[:, 1].var())

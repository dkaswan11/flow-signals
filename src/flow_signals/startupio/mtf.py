"""Multi-timeframe alignment without look-ahead.

TradingView stamps every bar at its OPEN. A higher-timeframe (HTF) value may be used only after
that bar has CLOSED, so each bar gets a close time and lower-timeframe decisions (made at the
lower bar's close) see the latest HTF bar whose close time is <= the decision time.

Close times are conservative (never earlier than the true close): US equities use 16:00 ET as
the session close (13:00 half days therefore look later than they are), weekly equity bars close
on that week's Friday 16:00 ET, 4H equity session bars close at min(open + 4h, 16:00), crypto
bars close at open + their length.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

NY = "America/New_York"
LENGTH = {
    "1H": pd.Timedelta(hours=1),
    "4H": pd.Timedelta(hours=4),
    "1D": pd.Timedelta(days=1),
    "1W": pd.Timedelta(days=7),
}
SESSION_CLOSE = pd.Timedelta(hours=16)


def as_ny(t: pd.Series) -> pd.Series:
    t = pd.to_datetime(t)
    if t.dt.tz is None:
        return t.dt.tz_localize(NY)
    return t.dt.tz_convert(NY)


def close_times(open_times: pd.Series, timeframe: str, crypto: bool) -> pd.Series:
    """Close time of each bar, tz-aware (America/New_York)."""

    t = pd.to_datetime(open_times)
    if crypto:
        if t.dt.tz is None:
            t = t.dt.tz_localize("UTC")
        return (t + LENGTH[timeframe]).dt.tz_convert(NY)
    if timeframe == "1D":
        day = pd.to_datetime(t.dt.strftime("%Y-%m-%d"))
        return (day + SESSION_CLOSE).dt.tz_localize(NY)
    if timeframe == "1W":
        day = pd.to_datetime(t.dt.strftime("%Y-%m-%d"))
        friday = day + pd.to_timedelta((4 - day.dt.weekday) % 7, unit="D")
        return (friday + SESSION_CLOSE).dt.tz_localize(NY)
    local = as_ny(t)
    session_end = local.dt.normalize() + SESSION_CLOSE
    return pd.Series(np.minimum(local + LENGTH[timeframe], session_end), index=t.index)


def as_of(
    htf_close: pd.Series, htf_values: np.ndarray, decision: pd.Series, extra_lag: int = 0
) -> np.ndarray:
    """For each decision time, the HTF value of the latest bar closed at or before it; NaN/False
    before the first closed bar. `extra_lag` steps back further HTF bars (the HTF lag test)."""

    hc = pd.to_datetime(htf_close).dt.tz_convert("UTC").dt.tz_localize(None).to_numpy()
    dc = pd.to_datetime(decision).dt.tz_convert("UTC").dt.tz_localize(None).to_numpy()
    idx = np.searchsorted(hc, dc, side="right") - 1 - extra_lag
    vals = np.asarray(htf_values)
    if vals.dtype == bool:
        out = np.zeros(len(dc), dtype=bool)
    else:
        out = np.full(len(dc), np.nan)
    ok = idx >= 0
    out[ok] = vals[idx[ok]]
    return out

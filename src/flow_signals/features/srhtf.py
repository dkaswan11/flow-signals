"""Close-confirmed support and a weekly trend filter (preregister_srhtf). Point in time.

`htf_trend` for a period uses only weeks that closed before it starts. `sr_close_confirm`
reads one 5-minute feature row (its own bar's low and close plus levels known before the
session or, for the ORB low, before the bar closes).
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from typing import Any

import numpy as np
import pandas as pd

from flow_signals.preregister_srhtf import HTF, SR

DAY_MS = 86_400_000


def trend_from_weekly(closes: np.ndarray, weeks: int = int(HTF["weeks"])) -> np.ndarray:
    """For week w, compare close[w-1] with the mean of close[w-weeks..w-1]: +1 up, -1 down,
    0 equal, NaN until `weeks` completed weeks exist."""

    c = pd.Series(np.asarray(closes, dtype=float))
    sma = c.rolling(weeks, min_periods=weeks).mean()
    sign = np.sign(c - sma)
    return sign.shift(1).to_numpy()


def label(sign: float) -> str | None:
    if not math.isfinite(sign):
        return None
    return "up" if sign > 0 else "down" if sign < 0 else "flat"


def spy_week_table(bars_1m: pd.DataFrame) -> pd.DataFrame:
    """Per session: `pwl` (the previous ISO week's low) and `htf` ("up"/"down"/"flat"/None)
    from completed weeks before the session's week."""

    day = bars_1m.groupby("session", sort=True).agg(low=("low", "min"), close=("close", "last"))
    dates = pd.to_datetime(day.index)
    iso = dates.isocalendar()
    day["week"] = (iso["year"] * 100 + iso["week"]).to_numpy()
    wk = day.groupby("week", sort=True).agg(low=("low", "min"), close=("close", "last"))
    wk["pwl"] = wk["low"].shift(1)
    wk["htf"] = [label(s) for s in trend_from_weekly(wk["close"].to_numpy())]
    out = day[["week"]].join(wk[["pwl", "htf"]], on="week")
    return out.drop(columns="week").reset_index()


def sr_close_confirm(row: Mapping[str, Any], params: Mapping[str, Any] = SR) -> bool:
    """The bar's low came within `buffer_atr` ATR5 of a support and its close held it."""

    low, close, atr5 = (_num(row, k) for k in ("low", "close", "atr5"))
    if not (math.isfinite(low) and math.isfinite(close) and math.isfinite(atr5)):
        return False
    buf = float(params["buffer_atr"]) * atr5
    for name in params["levels"]:
        level = _num(row, name)
        if math.isfinite(level) and low <= level + buf and close >= level:
            return True
    return False


def crypto_week_trend(ts_ms: np.ndarray, close: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Weekly trend for Monday-start UTC weeks: (week ids, sign per week), from bars with
    epoch-ms open times. The sign for week w uses weeks that closed before w."""

    week = week_id(ts_ms)
    frame = pd.DataFrame({"week": week, "close": np.asarray(close, dtype=float)})
    wk = frame.groupby("week", sort=True)["close"].last()
    ids = wk.index.to_numpy()
    full = np.arange(ids.min(), ids.max() + 1)
    closes = wk.reindex(full).ffill().to_numpy()  # a week with no bars keeps the last close
    return full, trend_from_weekly(closes)


def week_id(ts_ms: np.ndarray) -> np.ndarray:
    """Monday-start week index: 1970-01-01 was a Thursday, so shift by 3 days."""

    return (np.asarray(ts_ms, dtype="int64") // DAY_MS + 3) // 7


def trend_at(ts_ms: np.ndarray, weeks: np.ndarray, signs: np.ndarray) -> np.ndarray:
    """The trend sign in force at each bar (NaN outside the known weeks)."""

    w = week_id(ts_ms)
    pos = np.searchsorted(weeks, w)
    ok = (pos < len(weeks)) & (weeks[np.minimum(pos, len(weeks) - 1)] == w)
    out = np.full(len(w), np.nan)
    out[ok] = signs[pos[ok]]
    return out


def filter_labels(signal: np.ndarray, trend: np.ndarray) -> np.ndarray:
    """Keep longs where the trend is up and shorts where it is down."""

    keep = ((signal == 1) & (trend > 0)) | ((signal == -1) & (trend < 0))
    return np.where(keep, signal, 0).astype(signal.dtype)


def _num(row: Mapping[str, Any], key: str) -> float:
    try:
        return float(row.get(key, math.nan))  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return math.nan

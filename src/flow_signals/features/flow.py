"""Volume and order-flow proxies on minute bars: RVOL and tick-rule CVD (spec R1, F1).

Slot statistics compare a value with the same time-of-day slot in earlier sessions only,
so a session's own bars never enter its baseline.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

CVD_SHORT_MINUTES = 15  # PB-MR item 4: "15-min tick-rule CVD"
CVD_Z_SESSIONS = 20  # spec F1: z-scored vs the trailing 20 sessions


def tick_rule_sign(bars_1m: pd.DataFrame) -> pd.Series:
    """Sign of close minus the prior close in the same session.

    The first bar of a session compares its close with its own open, so the overnight
    gap is not counted as flow. A zero tick takes the last non-zero sign of the session.
    """

    prev = bars_1m.groupby("session", sort=False)["close"].shift(1)
    ref = prev.fillna(bars_1m["open"])
    raw = np.sign(bars_1m["close"] - ref).replace(0.0, np.nan)
    carried = raw.groupby(bars_1m["session"], sort=False).ffill()
    return carried.fillna(0.0)


def signed_volume(bars_1m: pd.DataFrame) -> pd.Series:
    return tick_rule_sign(bars_1m) * bars_1m["volume"]


def session_rolling_sum(values: pd.Series, session: pd.Series, window: int) -> pd.Series:
    """Sum of the last `window` bars in the same session. NaN until the window fills."""

    return values.groupby(session, sort=False).transform(
        lambda s: s.rolling(window, min_periods=window).sum()
    )


def slot_baseline(values: pd.Series, slot: pd.Series, sessions: int) -> tuple[pd.Series, pd.Series]:
    """Mean and sample std of the same slot over the prior `sessions` occurrences.

    Rows must be in time order. NaN until `sessions` earlier values exist for the slot.
    """

    grouped = values.groupby(slot, sort=False)
    mean = grouped.transform(lambda s: s.shift(1).rolling(sessions, min_periods=sessions).mean())
    std = grouped.transform(lambda s: s.shift(1).rolling(sessions, min_periods=sessions).std())
    return mean, std


def slot_rvol(volume: pd.Series, slot: pd.Series, sessions: int) -> pd.Series:
    """Volume over the mean volume of the same slot in the prior `sessions` sessions."""

    mean, _ = slot_baseline(volume, slot, sessions)
    return (volume / mean.where(mean > 0)).astype(float)


def slot_zscore(values: pd.Series, slot: pd.Series, sessions: int) -> pd.Series:
    mean, std = slot_baseline(values, slot, sessions)
    return ((values - mean) / std.where(std > 0)).astype(float)

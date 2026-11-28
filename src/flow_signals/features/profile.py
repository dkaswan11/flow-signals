"""Prior-session volume profile from 1-minute bars (docs/CONFLUENCE.md, spec P2).

Each bar's volume is spread evenly over the $0.05 price levels its high-low range
touches. The point of control is the level with the most volume; the value area grows
from it one level at a time toward the heavier neighbour until it holds 70% of volume.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

PROFILE_TICK = 0.05
VALUE_AREA = 0.70


def _level_index(price: np.ndarray, tick: float) -> np.ndarray:
    # Round to the tick grid; the small epsilon keeps 100.05 / 0.05 from landing on 2000.9999.
    return np.floor(np.asarray(price, dtype=float) / tick + 0.5 + 1e-9).astype(np.int64)


def profile_histogram(
    high: np.ndarray, low: np.ndarray, volume: np.ndarray, tick: float = PROFILE_TICK
) -> tuple[np.ndarray, np.ndarray]:
    """Return (level prices, volume per level) on the tick grid."""

    lo_i = _level_index(low, tick)
    hi_i = _level_index(high, tick)
    vol = np.asarray(volume, dtype=float)
    ok = np.isfinite(vol) & (hi_i >= lo_i) & (vol > 0)
    if not np.any(ok):
        return np.zeros(0), np.zeros(0)
    lo_i, hi_i, vol = lo_i[ok], hi_i[ok], vol[ok]
    base = int(lo_i.min())
    size = int(hi_i.max()) - base + 1
    # Difference array: add vol/n on [lo, hi] for each bar.
    diff = np.zeros(size + 1)
    per_level = vol / (hi_i - lo_i + 1)
    np.add.at(diff, lo_i - base, per_level)
    np.add.at(diff, hi_i - base + 1, -per_level)
    hist = np.cumsum(diff)[:size]
    levels = (np.arange(size) + base) * tick
    return levels, hist


def value_area(
    levels: np.ndarray, hist: np.ndarray, share: float = VALUE_AREA
) -> tuple[float, float, float]:
    """(poc, vah, val). Ties for the POC go to the lowest level; neighbour ties go up."""

    if len(hist) == 0 or float(hist.sum()) <= 0:
        return float("nan"), float("nan"), float("nan")
    poc = int(np.argmax(hist))
    target = share * float(hist.sum())
    lo = hi = poc
    held = float(hist[poc])
    while held < target - 1e-12 and (lo > 0 or hi < len(hist) - 1):
        up = float(hist[hi + 1]) if hi < len(hist) - 1 else -1.0
        down = float(hist[lo - 1]) if lo > 0 else -1.0
        if up >= down:
            hi += 1
            held += up
        else:
            lo -= 1
            held += down
    return float(levels[poc]), float(levels[hi]), float(levels[lo])


def session_profiles(bars_1m: pd.DataFrame, tick: float = PROFILE_TICK) -> pd.DataFrame:
    """POC/VAH/VAL of each session from its own bars (not lagged)."""

    rows = []
    for session, part in bars_1m.groupby("session", sort=True):
        levels, hist = profile_histogram(
            part["high"].to_numpy(), part["low"].to_numpy(), part["volume"].to_numpy(), tick
        )
        poc, vah, val = value_area(levels, hist)
        rows.append({"session": session, "poc": poc, "vah": vah, "val": val})
    return pd.DataFrame(rows, columns=["session", "poc", "vah", "val"])


def prior_session_profiles(bars_1m: pd.DataFrame, tick: float = PROFILE_TICK) -> pd.DataFrame:
    """Profile of the previous session in the data, keyed by the session it is used in."""

    prof = session_profiles(bars_1m, tick).sort_values("session").reset_index(drop=True)
    lagged = prof[["poc", "vah", "val"]].shift(1)
    lagged.columns = ["prior_poc", "prior_vah", "prior_val"]
    return pd.concat([prof[["session"]], lagged], axis=1)

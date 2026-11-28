"""Synthetic SPY-like minute bars and daily context for the intraday tests."""

from __future__ import annotations

import numpy as np
import pandas as pd

TZ = "America/New_York"


def session_minutes(session: str, *, half_day: bool = False) -> pd.DatetimeIndex:
    start = pd.Timestamp(f"{session} 09:30", tz=TZ)
    n = 210 if half_day else 390
    return pd.date_range(start, periods=n, freq="1min")


def bars_from_path(session: str, opens: np.ndarray, closes: np.ndarray, **kw) -> pd.DataFrame:
    """Bars for one session from explicit opens and closes; high/low hug the two."""

    ts = session_minutes(session, half_day=kw.get("half_day", False))[: len(opens)]
    hi = np.maximum(opens, closes) + kw.get("wick", 0.01)
    lo = np.minimum(opens, closes) - kw.get("wick", 0.01)
    vol = kw.get("volume", np.full(len(opens), 1000.0))
    return pd.DataFrame(
        {
            "ts": ts,
            "open": np.asarray(opens, float),
            "high": hi,
            "low": lo,
            "close": np.asarray(closes, float),
            "volume": np.asarray(vol, float),
            "session": session,
        }
    )


def random_bars(
    sessions: list[str], seed: int = 0, *, half_days: frozenset[str] = frozenset(), px=100.0
) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    frames = []
    for session in sessions:
        half = session in half_days
        n = 210 if half else 390
        rets = rng.normal(0.0, 0.0006, n)
        closes = px * np.cumprod(1.0 + rets)
        opens = np.concatenate(([px * (1.0 + rng.normal(0, 0.002))], closes[:-1]))
        wick = np.abs(rng.normal(0, 0.02, n))
        vol = rng.integers(500, 3000, n).astype(float)
        frame = bars_from_path(session, opens, closes, half_day=half, volume=vol)
        frame["high"] = np.maximum(frame["open"], frame["close"]) + wick
        frame["low"] = np.minimum(frame["open"], frame["close"]) - wick
        frames.append(frame)
        px = float(closes[-1])
    return pd.concat(frames, ignore_index=True)


def business_sessions(start: str, periods: int) -> list[str]:
    return list(pd.bdate_range(start, periods=periods).strftime("%Y-%m-%d"))


def context(sessions: list[str], seed: int = 1, **overrides) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    n = len(sessions)
    frame = pd.DataFrame(
        {
            "session": sessions,
            "gex": rng.normal(0.5e9, 2e9, n),
            "gex_pct": rng.uniform(0, 1, n),
            "vix_prior_close": rng.uniform(12, 35, n),
            "is_opex": False,
            "half_day": False,
        }
    )
    for key, value in overrides.items():
        frame[key] = value
    return frame

"""Building blocks for the ADD improvement round (preregister_add_variants). Pure functions.

- aggregate_bars: 1m -> N-minute bars (UTC-aligned), delta summed from the 1m deltas.
- widen_stops: the 4x-cost stop floor with a 2R target from the widened stop.
- simulate_maker: limit entry at the signal close, risk-averse queue model (trade-through
  only), maker target, taker stop and time exit.
- daily context gates: prior-day levels, weekly-trend + daily-breakout, balance-day open,
  funding positioning.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import numpy as np
import pandas as pd

from flow_signals.studies import adr_trades as at

DAY_MS = 86_400_000


def aggregate_bars(
    ts: np.ndarray,
    o: np.ndarray,
    h: np.ndarray,
    lo: np.ndarray,
    c: np.ndarray,
    v: np.ndarray,
    delta: np.ndarray,
    minutes: int,
) -> dict[str, np.ndarray]:
    """N-minute bars keyed by bucket start (epoch ms), only buckets that have 1m bars."""

    key = np.asarray(ts, dtype="int64") // (minutes * 60_000)
    starts = np.flatnonzero(np.concatenate(([True], key[1:] != key[:-1])))
    ends = np.append(starts[1:], len(key)) - 1
    return {
        "ts": key[starts] * minutes * 60_000,
        "open": o[starts],
        "high": np.maximum.reduceat(h, starts),
        "low": np.minimum.reduceat(lo, starts),
        "close": c[ends],
        "volume": np.add.reduceat(v, starts),
        "delta": np.add.reduceat(delta, starts),
    }


def widen_stops(
    signal: np.ndarray,
    close: np.ndarray,
    stop: np.ndarray,
    target: np.ndarray,
    floor_frac: float,
    rr: float,
) -> tuple[np.ndarray, np.ndarray]:
    """Stop at least `floor_frac` of the signal close away; target rr x the stop distance."""

    stop, target = stop.copy(), target.copy()
    idx = np.flatnonzero(signal)
    side = signal[idx].astype(float)
    c = close[idx]
    dist = side * (c - stop[idx])
    floor = floor_frac * c
    wide = dist < floor
    new_stop = np.where(wide, c - side * floor, stop[idx])
    stop[idx] = new_stop
    target[idx] = np.where(wide, c + rr * (c - new_stop), target[idx])  # sign follows the side
    return stop, target


def simulate_maker(
    bars: at.Bars,
    signal: np.ndarray,
    target: np.ndarray,
    stop: np.ndarray,
    taker: Mapping[str, float],
    maker_fee: float,
    live_bars: int,
    slip_mult: float = 1.0,
) -> list[dict[str, Any]]:
    """Limit at the signal bar's close; fills only when a later bar trades strictly through
    it within `live_bars` bars (cancelled on a session end or new day). Fill bar: the stop is
    checked, the target is not. After it: stop first, the target fills only when traded
    strictly through, time exit at the session end or new UTC day."""

    o, h, lo, c, d, sess = bars.open, bars.high, bars.low, bars.close, bars.day, bars.session
    n = len(o)
    trades: list[dict[str, Any]] = []
    busy_until = -1
    for i in np.flatnonzero(signal):
        if i <= busy_until:
            continue
        side, limit = int(signal[i]), float(c[i])
        stp, tgt = float(stop[i]), float(target[i])
        fill = _first_fill(lo, h, d, sess, i, side, limit, live_bars)
        if fill < 0:
            busy_until = min(i + live_bars, n - 1)
            continue
        exit_px, reason, j = _maker_walk(o, h, lo, d, sess, fill, side, stp, tgt)
        busy_until = j
        gross = side * (exit_px - limit) / limit
        c_in = maker_fee
        if reason == "target":
            c_out = maker_fee * exit_px / limit
        else:
            c_out = at.side_cost(taker, slip_mult, True) * exit_px / limit
        trades.append(
            {
                "signal_bar": int(i),
                "exit_bar": int(j),
                "side": side,
                "entry_ts": int(bars.ts[fill]),
                "exit_ts": int(bars.ts[j]),
                "entry_px": limit,
                "exit_px": exit_px,
                "target": tgt,
                "stop": stp,
                "reason": reason,
                "gross_ret": gross,
                "net_ret": gross - c_in - c_out,
                "risk": abs(limit - stp) / limit,
            }
        )
    return trades


def _first_fill(lo, h, d, sess, i, side, limit, live) -> int:  # noqa: ANN001
    n = len(lo)
    for j in range(i + 1, min(i + 1 + live, n)):
        if not sess[j] or d[j] != d[i]:
            return -1
        if (lo[j] < limit) if side == 1 else (h[j] > limit):
            return j
    return -1


def _maker_walk(o, h, lo, d, sess, j0, side, stp, tgt) -> tuple[float, str, int]:  # noqa: ANN001
    if (lo[j0] <= stp) if side == 1 else (h[j0] >= stp):
        return stp, "stop", j0
    n = len(o)
    for j in range(j0 + 1, n):
        if not sess[j] or d[j] != d[j0]:
            return float(o[j]), "time", j
        if side == 1:
            if o[j] <= stp:
                return float(o[j]), "stop", j
            if lo[j] <= stp:
                return stp, "stop", j
            if h[j] > tgt:
                return tgt, "target", j
        else:
            if o[j] >= stp:
                return float(o[j]), "stop", j
            if h[j] >= stp:
                return stp, "stop", j
            if lo[j] < tgt:
                return tgt, "target", j
    return float(o[n - 1]), "end", n - 1


# ---------------------------------------------------------------- daily context


def daily_table(
    ts: np.ndarray, o: np.ndarray, h: np.ndarray, lo: np.ndarray, c: np.ndarray
) -> pd.DataFrame:
    """UTC-day OHLC indexed by day id (epoch day), consecutive days only where data exists."""

    day = np.asarray(ts, dtype="int64") // DAY_MS
    frame = pd.DataFrame({"day": day, "o": o, "h": h, "lo": lo, "c": c})
    return frame.groupby("day", sort=True).agg(
        open=("o", "first"), high=("h", "max"), low=("lo", "min"), close=("c", "last")
    )


def prior_day_levels(daily: pd.DataFrame) -> pd.DataFrame:
    """For each day D: pdl/pdh = day D-1's low/high (calendar D-1; NaN if missing), the
    breakout flags from D-1's close vs D-2's range, and whether D opened inside D-1's range."""

    full = daily.reindex(np.arange(daily.index.min(), daily.index.max() + 1))
    p1, p2 = full.shift(1), full.shift(2)
    out = pd.DataFrame(index=full.index)
    out["pdl"], out["pdh"] = p1["low"], p1["high"]
    out["brk_up"] = p1["close"] > p2["high"]
    out["brk_dn"] = p1["close"] < p2["low"]
    out["balance"] = (full["open"] >= p1["low"]) & (full["open"] <= p1["high"])
    return out


def day_lookup(table: pd.DataFrame, ts: np.ndarray, col: str) -> np.ndarray:
    day = np.asarray(ts, dtype="int64") // DAY_MS
    return table[col].reindex(day).to_numpy()


def funding_median_gate(
    signal_close_ms: np.ndarray, calc_time: np.ndarray, rate: np.ndarray, lookback: int
) -> tuple[np.ndarray, np.ndarray]:
    """(last rate settled before each time, median of the `lookback` settlements before it).
    NaN until `lookback` + 1 settlements exist."""

    order = np.argsort(calc_time)
    t, r = np.asarray(calc_time)[order], np.asarray(rate, dtype=float)[order]
    med = pd.Series(r).shift(1).rolling(lookback, min_periods=lookback).median().to_numpy()
    pos = np.searchsorted(t, signal_close_ms, side="left") - 1  # settled strictly before
    last = np.where(pos >= 0, r[np.maximum(pos, 0)], np.nan)
    m = np.where(pos >= 0, med[np.maximum(pos, 0)], np.nan)
    return last, m


def keep_labels(signal: np.ndarray, long_ok: np.ndarray, short_ok: np.ndarray) -> np.ndarray:
    keep = ((signal == 1) & long_ok) | ((signal == -1) & short_ok)
    return np.where(keep, signal, 0).astype(signal.dtype)

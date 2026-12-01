"""Axum ADR V7 (Oncha1nd, Pine v6, v2.0) ported to Python. docs/ADR.md.

Bar-close confirmation only: a signal on bar i uses bars 0..i and nothing later. One pass
over the bars in time order, the same state machine as the Pine `if barstate.isconfirmed`
block. Differences from TradingView (documented in docs/ADR.md):
- `delta` is supplied by the caller ("tv" candle-signed volume or Binance taker delta).
- Percentile windows need 50 prior bars; before that they are NaN and nothing qualifies.
- The VWAP variance is computed about the day's first hlc3 for float precision (same value).
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

import numpy as np
import pandas as pd

from flow_signals.preregister_adr import ADR

DAY_MS = 86_400_000


@dataclass(frozen=True)
class AdrOutput:
    signal: np.ndarray  # +1 long, -1 short, 0 none, at the bar that confirms
    band: np.ndarray  # setup band of the signal (1 or 2), 0 otherwise
    target: np.ndarray  # fixed target price for the signal, NaN otherwise
    stop: np.ndarray  # invalidation (auction extreme), NaN otherwise
    vwap: np.ndarray
    upper1: np.ndarray
    lower1: np.ndarray
    upper2: np.ndarray
    lower2: np.ndarray
    n_primary: int
    n_secondary: int


def tv_delta(open_: np.ndarray, close: np.ndarray, volume: np.ndarray) -> np.ndarray:
    """TradingView Up/Down Volume on the bar itself: up if close > open, down if close < open;
    on close == open, up if close >= the prior close, else down."""

    prev = np.concatenate(([np.nan], close[:-1]))
    up = np.where(close > open_, True, np.where(close < open_, False, ~(close < prev)))
    return np.where(up, volume, -volume).astype(float)


def taker_delta(volume: np.ndarray, taker_buy: np.ndarray) -> np.ndarray:
    return (2.0 * taker_buy - volume).astype(float)


def in_session(ts_ms: np.ndarray, params: Mapping[str, Any] = ADR) -> np.ndarray:
    """Bar open time inside [start, end) in the session time zone."""

    local = pd.to_datetime(ts_ms, unit="ms", utc=True).tz_convert(str(params["session_tz"]))
    minute = np.asarray(local.hour * 60 + local.minute)
    lo, hi = (int(h) * 60 + int(m) for h, m in (s.split(":") for s in params["session"]))
    return (minute >= lo) & (minute < hi)


def utc_day(ts_ms: np.ndarray) -> np.ndarray:
    return np.asarray(ts_ms, dtype="int64") // DAY_MS


def day_vwap(
    high: np.ndarray, low: np.ndarray, close: np.ndarray, volume: np.ndarray, day: np.ndarray
) -> tuple[np.ndarray, np.ndarray]:
    """ta.vwap(hlc3, newDay): VWAP and the volume-weighted standard deviation, reset daily."""

    src = (high + low + close) / 3.0
    frame = pd.DataFrame({"day": day, "src": src, "v": volume})
    anchor = frame.groupby("day")["src"].transform("first").to_numpy()
    x = src - anchor
    frame["vx"] = volume * x
    frame["vxx"] = volume * x * x
    sums = frame.groupby("day")[["v", "vx", "vxx"]].cumsum().to_numpy()
    with np.errstate(invalid="ignore", divide="ignore"):
        mean_x = sums[:, 1] / sums[:, 0]
        var = np.maximum(sums[:, 2] / sums[:, 0] - mean_x * mean_x, 0.0)
    return anchor + mean_x, np.sqrt(var)


def prior_percentile(
    values: np.ndarray, length: int, pct: float, chunk: int = 200_000
) -> np.ndarray:
    """ta.percentile_nearest_rank(values[1], length, pct): nearest rank over the previous
    `length` bars (the current bar excluded). NaN until `length` prior bars exist."""

    n = len(values)
    out = np.full(n, np.nan)
    rank = int(np.ceil(pct / 100.0 * length)) - 1  # 0-based index into the sorted window
    for lo in range(length, n, chunk):
        hi = min(lo + chunk, n)
        win = np.lib.stride_tricks.sliding_window_view(values[lo - length : hi - 1], length)
        out[lo:hi] = np.partition(win, rank, axis=1)[:, rank]
    return out


def day_cvd(delta: np.ndarray, day: np.ndarray) -> np.ndarray:
    return pd.Series(delta).groupby(day).cumsum().to_numpy()


def compute(
    ts_ms: np.ndarray,
    open_: np.ndarray,
    high: np.ndarray,
    low: np.ndarray,
    close: np.ndarray,
    volume: np.ndarray,
    delta: np.ndarray,
    params: Mapping[str, Any] = ADR,
    *,
    day: np.ndarray | None = None,
    session: np.ndarray | None = None,
) -> AdrOutput:
    """Run the indicator. `day` defaults to the UTC day (Binance's daily boundary) and
    `session` to the 00:00-16:00 Los Angeles filter."""

    day = utc_day(ts_ms) if day is None else np.asarray(day)
    sess = in_session(ts_ms, params) if session is None else np.asarray(session, dtype=bool)
    vwap, sd = day_vwap(high, low, close, volume, day)
    vol_thr = prior_percentile(volume, int(params["lookback"]), float(params["vol_pct"]))
    dlt_thr = prior_percentile(np.abs(delta), int(params["lookback"]), float(params["delta_pct"]))
    bands = (vwap + sd, vwap - sd, vwap + 2 * sd, vwap - 2 * sd)
    cvd = day_cvd(delta, day)
    n = len(close)
    signal, band = np.zeros(n, dtype=np.int8), np.zeros(n, dtype=np.int8)
    target, stop = np.full(n, np.nan), np.full(n, np.nan)
    n_primary = n_secondary = 0
    # The state resets on every new day, so day-aligned chunks give the same result as one
    # pass and keep the per-bar Python lists small.
    for a, b in _day_chunks(day, CHUNK_BARS):
        part = slice(a, b)
        m = _Machine(
            params, delta[part], sess[part], cvd[part], tuple(x[part] for x in bands), vwap[part]
        )
        m.run(
            open_[part],
            high[part],
            low[part],
            close[part],
            volume[part],
            vol_thr[part],
            dlt_thr[part],
            day[part],
        )
        signal[part], band[part], target[part], stop[part] = m.signal, m.band, m.target, m.stop
        n_primary += m.n_primary
        n_secondary += m.n_secondary
    upper1, lower1, upper2, lower2 = bands
    return AdrOutput(
        signal, band, target, stop, vwap, upper1, lower1, upper2, lower2, n_primary, n_secondary
    )


CHUNK_BARS = 100_000


def _day_chunks(day: np.ndarray, size: int) -> list[tuple[int, int]]:
    """[a, b) slices that start on a day boundary, each about `size` bars."""

    n = len(day)
    if n == 0:
        return []
    starts = np.flatnonzero(np.concatenate(([True], day[1:] != day[:-1])))
    out, a = [], 0
    for s in starts[1:]:
        if s - a >= size:
            out.append((a, int(s)))
            a = int(s)
    out.append((a, n))
    return out


class _Machine:
    """The Pine auction state, one bar at a time."""

    def __init__(self, params, delta, sess, cvd, bands, vwap) -> None:
        self.p = params
        self.delta = delta.tolist()
        self.sess = sess.tolist()
        self.cvd = cvd.tolist()
        self.u1, self.l1, self.u2, self.l2 = (b.tolist() for b in bands)
        self.vwap = vwap.tolist()
        n = len(delta)
        self.signal = np.zeros(n, dtype=np.int8)
        self.band = np.zeros(n, dtype=np.int8)
        self.target = np.full(n, np.nan)
        self.stop = np.full(n, np.nan)
        self.n_primary = 0
        self.n_secondary = 0
        self.sd1, self.sd2 = bool(params["use_sd1"]), bool(params["use_sd2"])
        self.weak = float(params["weakness"])
        self.cbars, self.cwin = int(params["confirm_bars"]), int(params["confirm_window"])
        self.max_wait, self.use_cvd = int(params["max_wait"]), bool(params["use_cvd"])
        self._reset()

    def _reset(self) -> None:
        self.direction = 0
        self.setup_band = 0
        self.primary_bar = -1
        self.primary_delta = float("nan")
        self.primary_price = float("nan")
        self.primary_cvd = float("nan")
        self.secondary = False
        self.cvd_ok = False
        self.extreme_bar = -1
        self.extreme = float("nan")

    def _opposing(self, i: int, side: int) -> int:
        count = 0
        for k in range(self.cwin):
            j = i - k
            if j < 0 or j <= self.extreme_bar:
                continue
            d = self.delta[j]
            if (d > 0 if side == 1 else d < 0) and self.sess[j]:
                count += 1
        return count

    def run(self, o, h, lo, c, v, vol_thr, dlt_thr, day) -> None:
        o, h, lo, c, v = (np.asarray(x).tolist() for x in (o, h, lo, c, v))
        vol_thr, dlt_thr, day = vol_thr.tolist(), dlt_thr.tolist(), np.asarray(day).tolist()
        for i in range(len(c)):
            new_day = i == 0 or day[i] != day[i - 1]
            start = self.sess[i] and (i == 0 or not self.sess[i - 1])
            d = self.delta[i]
            if new_day or d != d or not self.sess[i] or start:
                self._reset()
            if not self.sess[i] or d != d:
                continue
            self._bar(
                i,
                o[i],
                h[i],
                lo[i],
                c[i],
                c[i - 1] if i else float("nan"),
                v[i] >= vol_thr[i] and abs(d) >= dlt_thr[i],
                d,
            )

    def _bands_hit(self, i: int, h: float, lo: float) -> tuple[int, int]:
        lb = (
            (2 if self.sd2 else 0)
            if lo < self.l2[i]
            else (1 if lo < self.l1[i] and self.sd1 else 0)
        )
        sb = (2 if self.sd2 else 0) if h > self.u2[i] else (1 if h > self.u1[i] and self.sd1 else 0)
        return lb, sb

    def _bar(self, i, o, h, lo, c, c_prev, climax, d) -> None:
        if self.direction != 0 and i - self.primary_bar > self.max_wait:
            self.direction = 0
            self.secondary = False
        long_band, short_band = self._bands_hit(i, h, lo)
        sell_climax = climax and d < 0 and long_band > 0
        buy_climax = climax and d > 0 and short_band > 0
        replace_long = (
            self.direction == 1 and sell_climax and d < self.primary_delta and lo <= self.extreme
        )
        replace_short = (
            self.direction == -1 and buy_climax and d > self.primary_delta and h >= self.extreme
        )
        new_long = sell_climax and (self.direction == 0 or replace_long)
        new_short = buy_climax and (self.direction == 0 or replace_short)
        if new_long or new_short:
            self.direction = 1 if new_long else -1
            self.setup_band = long_band if new_long else short_band
            self.primary_bar = i
            self.primary_delta = d
            self.primary_price = lo if new_long else h
            self.primary_cvd = self.cvd[i]
            self.extreme = self.primary_price
            self.extreme_bar = i
            self.secondary = False
            self.cvd_ok = False
            self.n_primary += 1
        elif self.direction != 0:
            self._auction(i, o, h, lo, c, c_prev, d, self.direction)

    def _band_price(self, i: int, side: int) -> float:
        if side == 1:
            return self.l2[i] if self.setup_band == 2 else self.l1[i]
        return self.u2[i] if self.setup_band == 2 else self.u1[i]

    def _target_price(self, i: int, side: int) -> float:
        if self.setup_band == 1:
            return self.vwap[i]
        return self.l1[i] if side == 1 else self.u1[i]

    def _auction(self, i, o, h, lo, c, c_prev, d, side) -> None:
        beyond2 = lo < self.l2[i] if side == 1 else h > self.u2[i]
        if self.setup_band == 1 and beyond2:
            if self.sd2:
                self.setup_band = 2
                self.secondary = False
                self.cvd_ok = False
            else:
                self.direction = 0
        band = self._band_price(i, side)
        new_ext = (lo < self.extreme) if side == 1 else (h > self.extreme)
        if self.direction == side and new_ext:
            self.extreme = lo if side == 1 else h
            self.extreme_bar = i
            self._secondary(i, lo if side == 1 else h, d, band, side)
        count = self._opposing(i, side)
        if side == 1:
            reclaimed = c > band
            rewarded = d > 0 and c > c_prev and c > o
        else:
            reclaimed = c < band
            rewarded = d < 0 and c < c_prev and c < o
        nxt = self._target_price(i, side)
        available = c < nxt if side == 1 else c > nxt
        confirmed = (
            self.direction == side
            and self.secondary
            and count >= self.cbars
            and reclaimed
            and rewarded
            and available
            and (not self.use_cvd or self.cvd_ok)
        )
        if confirmed:
            self.signal[i] = side
            self.band[i] = self.setup_band
            self.target[i] = nxt
            self.stop[i] = self.extreme
            self.direction = 0
        elif self.direction == side and not available:
            self.direction = 0
            self.secondary = False

    def _secondary(self, i: int, px: float, d: float, band: float, side: int) -> None:
        beyond_primary = px < self.primary_price if side == 1 else px > self.primary_price
        beyond_band = px < band if side == 1 else px > band
        same_sign = d < 0 if side == 1 else d > 0
        weaker = abs(d) <= abs(self.primary_delta) * self.weak
        cvd_div = (
            (self.cvd[i] > self.primary_cvd) if side == 1 else (self.cvd[i] < self.primary_cvd)
        )
        if beyond_primary and same_sign and weaker and beyond_band:
            self.secondary = True
            self.cvd_ok = cvd_div
            self.n_secondary += 1
        elif (d <= self.primary_delta) if side == 1 else (d >= self.primary_delta):
            self.secondary = False
            self.cvd_ok = False
        elif self.secondary:
            self.cvd_ok = cvd_div

"""Axum ADD v4.0 "1D + 2D Auction Sweep" (Oncha1nd, Pine v6) ported to Python. docs/ADR.md.

A signal on bar i uses bars 0..i only. One pass in time order reproduces the Pine
`if barstate.isconfirmed` blocks: the script's internal TP/SL tracking first, then the setup
reset, then detection (primary -> secondary -> sweep -> confirmation). The shared pieces
(delta, session, VWAP bands, percentiles, CVD) are the ADR port's. The internal trade state
carries across days, as in Pine (only setups reset daily). Pass `carry` to continue it across
calls (the study runs one year at a time).
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

import numpy as np

from flow_signals.preregister_add import ADD
from flow_signals.signals.adr import (
    day_cvd,
    day_vwap,
    in_session,
    prior_percentile,
    taker_delta,
    tv_delta,
    utc_day,
)

__all__ = ["AddOutput", "Carry", "compute", "taker_delta", "tv_delta"]


@dataclass
class Carry:
    """The script's internal trade, which survives day resets."""

    active: int = 0
    stop: float = math.nan
    target: float = math.nan


@dataclass(frozen=True)
class AddOutput:
    signal: np.ndarray  # +1 long, -1 short, 0 none, on the confirmation bar
    band: np.ndarray  # 1 or 2 (setup band), 0 otherwise
    target: np.ndarray  # the script's take-profit, NaN otherwise
    stop: np.ndarray  # the script's stop, NaN otherwise
    upper1: np.ndarray
    lower1: np.ndarray
    upper2: np.ndarray
    lower2: np.ndarray
    n_primary: int
    n_secondary: int
    n_sweeps: int
    carry: Carry = field(default_factory=Carry)


def round_tick(x: float, tick: float) -> float:
    return round(x / tick) * tick


def compute(
    ts_ms: np.ndarray,
    open_: np.ndarray,
    high: np.ndarray,
    low: np.ndarray,
    close: np.ndarray,
    volume: np.ndarray,
    delta: np.ndarray,
    tick: float,
    params: Mapping[str, Any] = ADD,
    *,
    day: np.ndarray | None = None,
    session: np.ndarray | None = None,
    carry: Carry | None = None,
) -> AddOutput:
    day = utc_day(ts_ms) if day is None else np.asarray(day)
    sess = in_session(ts_ms, params) if session is None else np.asarray(session, dtype=bool)
    vwap, sd = day_vwap(high, low, close, volume, day)
    lb, pct = int(params["lookback"]), float(params["vol_pct"])
    vol_thr = prior_percentile(volume, lb, pct)
    dlt_thr = prior_percentile(np.abs(delta), lb, float(params["delta_pct"]))
    with np.errstate(invalid="ignore"):
        climax = (volume >= vol_thr) & (np.abs(delta) >= dlt_thr)
    bands = (vwap + sd, vwap - sd, vwap + 2 * sd, vwap - 2 * sd)
    m = _Machine(params, tick, carry or Carry())
    m.run(open_, high, low, close, delta, sess, day, climax, day_cvd(delta, day), bands)
    u1, l1, u2, l2 = bands
    return AddOutput(
        m.signal,
        m.band,
        m.target,
        m.stop,
        u1,
        l1,
        u2,
        l2,
        m.n_primary,
        m.n_secondary,
        m.n_sweeps,
        m.carry_out(),
    )


class _Machine:
    def __init__(self, params: Mapping[str, Any], tick: float, carry: Carry) -> None:
        self.p = params
        self.tick = float(tick)
        self.sd1, self.sd2 = bool(params["use_sd1"]), bool(params["use_sd2"])
        self.weak = float(params["weakness"])
        self.max_wait = int(params["max_wait"])
        self.use_cvd = bool(params["use_cvd"])
        self.sweep_wait, self.confirm_wait = int(params["sweep_wait"]), int(params["confirm_wait"])
        self.sweep_dist = self.tick * int(params["min_sweep_ticks"])
        self.separate = bool(params["require_separate_candle"])
        self.opp_delta = bool(params["require_opposing_delta"])
        self.rr = float(params["rr"])
        self.buffer = self.tick * int(params["stop_buffer_ticks"])
        self.one_trade = bool(params["one_trade_only"])
        self.active, self.t_stop, self.t_target = carry.active, carry.stop, carry.target
        # Pine checks exits only on bars after the entry bar; a carried trade was entered
        # before this call, so its exits are checked from bar 0.
        self.entry_bar = -1
        self.n_primary = self.n_secondary = self.n_sweeps = 0
        self._reset()

    def carry_out(self) -> Carry:
        return Carry(self.active, self.t_stop, self.t_target)

    def _reset(self) -> None:
        self.direction = 0
        self.setup_band = 0
        self.primary_bar = -1
        self.primary_delta = math.nan
        self.primary_price = math.nan
        self.primary_cvd = math.nan
        self.extreme = math.nan
        self._clear_pending()

    def _clear_pending(self) -> None:
        self.pending = 0
        self.pending_band = 0
        self.secondary_bar = -1
        self.first_sweep = -1
        self.latest_sweep = -1
        self.ref = math.nan
        self.sweep_ext = math.nan
        self.swept = False

    def run(self, o, h, lo, c, delta, sess, day, climax, cvd, bands) -> None:  # noqa: ANN001
        o, h, lo, c, d = (np.asarray(x, dtype=float).tolist() for x in (o, h, lo, c, delta))
        sess, day, climax, cvd = (np.asarray(x).tolist() for x in (sess, day, climax, cvd))
        self.u1, self.l1, self.u2, self.l2 = (np.asarray(b).tolist() for b in bands)
        self.cvd = cvd
        n = len(c)
        self.signal = np.zeros(n, dtype=np.int8)
        self.band = np.zeros(n, dtype=np.int8)
        self.target = np.full(n, np.nan)
        self.stop = np.full(n, np.nan)
        for i in range(n):
            if self.active != 0 and i > self.entry_bar:
                self._exit(h[i], lo[i])
            new_day = i == 0 or day[i] != day[i - 1]
            start = sess[i] and (i == 0 or not sess[i - 1])
            if new_day or d[i] != d[i] or not sess[i] or start:
                self._reset()
            if not sess[i] or d[i] != d[i] or (self.one_trade and self.active != 0):
                continue
            self._detect(i, o[i], h[i], lo[i], c[i], d[i], bool(climax[i]))

    def _exit(self, h: float, lo: float) -> None:
        if self.active == 1:
            hit = lo <= self.t_stop or h >= self.t_target
        else:
            hit = h >= self.t_stop or lo <= self.t_target
        if hit:
            self.active, self.t_stop, self.t_target = 0, math.nan, math.nan

    def _bands(self, i: int, h: float, lo: float) -> tuple[int, int]:
        long_band = (
            2 if self.sd2 and lo < self.l2[i] else (1 if self.sd1 and lo < self.l1[i] else 0)
        )
        short_band = 2 if self.sd2 and h > self.u2[i] else (1 if self.sd1 and h > self.u1[i] else 0)
        return long_band, short_band

    def _detect(self, i, o, h, lo, c, d, climax) -> None:  # noqa: ANN001
        if self.direction != 0 and i - self.primary_bar > self.max_wait:
            self.direction, self.setup_band = 0, 0
        if self.pending != 0:
            before = not self.swept and i - self.secondary_bar > self.sweep_wait
            after = self.swept and i - self.first_sweep > self.confirm_wait
            if before or after:
                self._clear_pending()
        if self.pending == 0:
            self._setups(i, h, lo, d, climax)
        if self.pending != 0 and i > self.secondary_bar:
            self._sweep(i, o, h, lo, c, d)

    def _setups(self, i, h, lo, d, climax) -> None:  # noqa: ANN001
        long_band, short_band = self._bands(i, h, lo)
        sell = climax and d < 0 and long_band > 0
        buy = climax and d > 0 and short_band > 0
        rep_long = self.direction == 1 and sell and d < self.primary_delta and lo <= self.extreme
        rep_short = self.direction == -1 and buy and d > self.primary_delta and h >= self.extreme
        new_long = sell and (self.direction == 0 or rep_long)
        new_short = buy and (self.direction == 0 or rep_short)
        if new_long or new_short:
            self.direction = 1 if new_long else -1
            self.setup_band = long_band if new_long else short_band
            self.primary_bar = i
            self.primary_delta = d
            self.primary_price = lo if new_long else h
            self.primary_cvd = self.cvd[i]
            self.extreme = self.primary_price
            self.n_primary += 1
        elif self.direction == 1 and lo < self.extreme:
            self.extreme = lo
            ok = lo < self.primary_price and d < 0 and long_band >= self.setup_band
            ok = ok and abs(d) <= abs(self.primary_delta) * self.weak
            if ok and (not self.use_cvd or self.cvd[i] > self.primary_cvd):
                self._arm(i, 1, max(self.setup_band, long_band), lo)
        elif self.direction == -1 and h > self.extreme:
            self.extreme = h
            ok = h > self.primary_price and d > 0 and short_band >= self.setup_band
            ok = ok and abs(d) <= abs(self.primary_delta) * self.weak
            if ok and (not self.use_cvd or self.cvd[i] < self.primary_cvd):
                self._arm(i, -1, max(self.setup_band, short_band), h)

    def _arm(self, i: int, side: int, band: int, ref: float) -> None:
        self.n_secondary += 1
        self._clear_pending()
        self.pending, self.pending_band, self.ref, self.secondary_bar = side, band, ref, i
        self.direction, self.setup_band = 0, 0

    def _sweep(self, i, o, h, lo, c, d) -> None:  # noqa: ANN001
        side = self.pending
        if side == 1:
            if not self.swept and lo <= self.ref - self.sweep_dist:
                self.swept, self.sweep_ext, self.first_sweep, self.latest_sweep = True, lo, i, i
                self.n_sweeps += 1
            if not self.swept:
                return
            if lo < self.sweep_ext:
                self.sweep_ext, self.latest_sweep = lo, i
            ok = c > self.ref and c > o and (not self.opp_delta or d > 0)
        else:
            if not self.swept and h >= self.ref + self.sweep_dist:
                self.swept, self.sweep_ext, self.first_sweep, self.latest_sweep = True, h, i, i
                self.n_sweeps += 1
            if not self.swept:
                return
            if h > self.sweep_ext:
                self.sweep_ext, self.latest_sweep = h, i
            ok = c < self.ref and c < o and (not self.opp_delta or d < 0)
        if not ok or (self.separate and i <= self.latest_sweep):
            return
        stop = round_tick(self.sweep_ext - side * self.buffer, self.tick)
        risk = side * (c - stop)
        if risk <= 0:
            return
        target = round_tick(c + side * risk * self.rr, self.tick)
        self.signal[i], self.band[i] = side, self.pending_band
        self.target[i], self.stop[i] = target, stop
        self.active, self.t_stop, self.t_target, self.entry_bar = side, stop, target, i
        self._clear_pending()

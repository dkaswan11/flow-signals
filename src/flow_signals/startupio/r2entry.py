"""H9 / D7a: a daily signal known at day D's close, entered on day D+1.. on a 60m trigger.

Only 60m bars from D+1's session onward are used. Triggers fire at a 60m bar close and fill at the
next 60m open, except the Dynamic Support touch, a resting limit that fills at min(open, level).
Stop = the trigger bar's low (open baseline: the first 60m bar's low, live from the second bar).
Exit: the first daily pink (Continuation Down or Positive Cross) after entry fills at the next 60m
open; stops fill intrabar (gaps at the open); cap 120 60m bars. Costs on both fills.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from flow_signals.startupio import atoms, engine

TRIGGERS = ("open", "cont_up", "neg_cross", "touch_ds", "reclaim_first_hour")
CAP = 120


@dataclass(frozen=True)
class Fill:
    signal_day: str
    trigger: str
    window: int
    filled: bool
    entry: float = float("nan")
    stop: float = float("nan")
    pnl: float = 0.0
    r: float = 0.0
    entry_day: str = ""
    exit_day: str = ""


def _sessions(h: atoms.Bars) -> dict[str, np.ndarray]:
    out: dict[str, list[int]] = {}
    for i, d in enumerate(h.day):
        out.setdefault(d, []).append(i)
    return {d: np.array(v) for d, v in out.items()}


def _find_entry(
    h: atoms.Bars, idx: np.ndarray, trig: str, level: float
) -> tuple[int, float, float] | None:
    """(entry bar, entry price, stop) inside the window bars `idx`, or None."""

    if trig == "open":
        j = idx[0]
        return (j, h.o[j], h.lo[j]) if len(idx) > 1 else None
    first_high = {}
    for k, j in enumerate(idx):
        d = h.day[j]
        first_high.setdefault(d, (j, h.h[j]))
        if trig == "touch_ds":
            if np.isfinite(level) and h.lo[j] <= level:
                return j, min(h.o[j], level), h.lo[j]
            continue
        if k + 1 >= len(idx):
            break
        if trig in ("cont_up", "neg_cross") and h.events[trig][j]:
            return idx[k + 1], h.o[idx[k + 1]], h.lo[j]
        if trig == "reclaim_first_hour":
            j0, hi0 = first_high[d]
            if j != j0 and h.c[j] > hi0:
                return idx[k + 1], h.o[idx[k + 1]], h.lo[j]
    return None


def simulate(
    daily: atoms.Bars,
    hourly: atoms.Bars,
    signal: np.ndarray,
    trig: str,
    window: int,
    cost: engine.Costs,
) -> list[Fill]:
    sess = _sessions(hourly)
    days = list(daily.day)
    pink = daily.events["cont_down"] | daily.events["pos_cross"]
    pink_days = {daily.day[i] for i in np.flatnonzero(pink)}
    out = []
    busy_until = ""
    for d in np.flatnonzero(signal):
        nxt = days[d + 1 : d + 1 + window]
        bars_ = [sess[x] for x in nxt if x in sess]
        if not bars_ or days[d] < busy_until:
            continue
        idx = np.concatenate(bars_)
        level = daily.ds[d]
        hit = _find_entry(hourly, idx, trig, level)
        if hit is None:
            out.append(Fill(days[d], trig, window, False))
            continue
        j, e, stop = hit
        if not np.isfinite(stop) or stop >= e:
            stop = e - 2.0 * daily.atr[d]
        x, jx = _exit(hourly, j, e, stop, pink_days, trig in ("open", "touch_ds"))
        pnl = (x - e) / e - 2 * cost.per_side
        out.append(
            Fill(
                days[d],
                trig,
                window,
                True,
                e,
                stop,
                pnl,
                pnl * e / (e - stop),
                hourly.day[j],
                hourly.day[jx],
            )
        )
        busy_until = hourly.day[jx]
    return out


def _exit(
    h: atoms.Bars, j: int, e: float, stop: float, pink_days: set[str], stop_from_next: bool
) -> tuple[float, int]:
    end = min(h.n - 1, j + CAP)
    for k in range(j, end + 1):
        live = k > j or not stop_from_next
        if k > j and h.o[k] <= stop:
            return h.o[k], k
        if live and h.lo[k] <= stop:
            return stop, k
        last_of_day = k + 1 > end or h.day[k + 1] != h.day[k]
        if last_of_day and h.day[k] in pink_days and k + 1 <= h.n - 1:
            return h.o[k + 1], k + 1
    return h.c[end], end

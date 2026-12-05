"""Bar-by-bar trade engine for the Startup.io round (preregistration section 6).

Signal at bar t's close -> entry at bar t+1+delay open. Shorts run the long logic on mirrored
prices.
P&L is per unit of notional at the entry price, marked to market every bar. Stops are live from the
entry bar, targets from the bar after it; a bar that can fill both fills the stop (full exit). Gaps
through a level fill at the open. Signal, time and management reactions fill at the next open.
Every fill pays the per-side cost on its fraction; shorts also pay borrow per bar held.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

from flow_signals import preregister_startupio as P
from flow_signals.startupio.atoms import Bars, counter_masks, exit_masks

EPS = 1e-12


@dataclass(frozen=True)
class Costs:
    per_side: float
    borrow_per_bar: float = 0.0


@dataclass
class Trade:
    signal: int
    entry: int
    exit: int
    side: int
    pnl: float
    r: float
    reason: str


def costs_for(b: Bars, side: int, mult: float = 1.0, retail: bool = False) -> Costs:
    if b.asset == "cr":
        return Costs(P.COSTS["cr_us_retail" if retail else "cr"]["per_side"] * mult)
    bars_per_year = 252.0 * (7.0 if b.timeframe == "1H" else 1.0)
    borrow = P.COSTS["eq"]["borrow_per_year"] / bars_per_year if side == -1 else 0.0
    return Costs(P.COSTS["eq"]["per_side"] * mult, borrow * mult)


@dataclass
class Plan:
    stop: float | None
    targets: list[tuple[float, float]]
    be_after_tp1: bool = False
    trail_atr: float | None = None
    trail_level: bool = False
    hold: int | None = None
    cap: int = P.MAX_HOLD
    exit_mask: np.ndarray | None = None
    both_masks: tuple[np.ndarray, np.ndarray] | None = None
    counter: np.ndarray | None = None
    reaction: str | None = None
    confirm: np.ndarray | None = None
    confirm_reaction: str | None = None


def _plan(
    b: Bars, side: int, t: int, e: float, exit_spec: tuple, masks: dict, lvl: np.ndarray, a: float
) -> Plan | None:
    """Exit plan in mirrored (long) price space; None when the stop is on the wrong side."""

    kind = exit_spec[0]
    lo_m = side * b.lo if side == 1 else -b.h
    if kind == "hold":
        return Plan(None, [], hold=int(exit_spec[1]), cap=int(exit_spec[1]))
    if kind == "r2":
        cap = int(exit_spec[2])
        if exit_spec[1] == "E1":
            return Plan(None, [], cap=cap, exit_mask=masks["r1b_first"])
        stop = lvl[t] - P.LEVEL_BUFFER_ATR * a
        valid = math.isfinite(stop) and stop < e
        return Plan(stop if valid else None, [], cap=cap, exit_mask=masks["r1b_first"])
    if kind == "signal":
        name = exit_spec[1]
        if name == "r1_both":
            return Plan(None, [], both_masks=(masks["pink_a"], masks["pink_b"]))
        return Plan(None, [], exit_mask=masks[name])
    if kind == "bracket":
        m, rr, cap = float(exit_spec[1]), float(exit_spec[2]), int(exit_spec[3])
        return Plan(e - m * a, [(e + rr * m * a, 1.0)], cap=cap)
    if kind == "level":
        stop = lvl[t] - P.LEVEL_BUFFER_ATR * a
        if not math.isfinite(stop) or stop >= e:
            return None
        risk = e - stop
        if exit_spec[1] == "opposite":
            opp = (side * b.dr[t]) if side == 1 else (-b.ds[t])
            tgt = opp if math.isfinite(opp) and opp > e else e + 3.0 * risk
            return Plan(stop, [(tgt, 1.0)])
        return Plan(stop, [(e + float(exit_spec[1]) * risk, 1.0)])
    if kind == "swing":
        n = int(exit_spec[1])
        stop = float(np.min(lo_m[max(0, t - n + 1) : t + 1]))
        if stop >= e:
            return None
        return Plan(stop, [(e + float(exit_spec[2]) * (e - stop), 1.0)])
    if kind == "pct":
        stop = e - abs(e) * float(exit_spec[1])
        return Plan(stop, [(e + float(exit_spec[2]) * (e - stop), 1.0)])
    if kind == "scaled":
        m, split = float(exit_spec[1]), exit_spec[2]
        risk = m * a
        tg = [(e + k * risk, float(q)) for k, q in zip((1, 2, 3), split, strict=True)]
        return Plan(e - risk, tg, be_after_tp1=True)
    if kind == "trail_atr":
        k = float(exit_spec[1])
        return Plan(e - k * a, [], trail_atr=k)
    if kind == "trail_level":
        return Plan(e - 2.0 * a, [], trail_level=True)
    raise ValueError(exit_spec)


def simulate(
    b: Bars,
    signal: np.ndarray,
    side: int,
    exit_spec: tuple,
    mgmt: tuple | None = None,
    cost: Costs | None = None,
    delay: int = 0,
    end: int | None = None,
    at_close: bool = False,
) -> tuple[list[Trade], np.ndarray]:
    """Trades and the per-bar P&L array (fractions of notional) for one config."""

    n = b.n if end is None else min(end, b.n)
    cost = cost or costs_for(b, side)
    o, h, lo, c = (
        (side * x for x in (b.o, b.h, b.lo, b.c)) if side == 1 else (-b.o, -b.lo, -b.h, -b.c)
    )
    lvl = side * b.ds if side == 1 else -b.dr
    masks = exit_masks(b, side)
    cmasks = counter_masks(b, side) if mgmt else {}
    pnl = np.zeros(b.n)
    trades: list[Trade] = []
    busy = -1
    for t in np.flatnonzero(signal[:n]):
        j0 = t if at_close else t + 1 + delay
        if j0 <= busy or j0 >= n:
            continue
        a = b.atr[t]
        if not math.isfinite(a) or a <= 0:
            continue
        e = c[t] if at_close else o[j0]
        plan = _plan(b, side, t, e, mgmt and P.MGMT_BASE or exit_spec, masks, lvl, a)
        if plan is None:
            continue
        if mgmt:
            if mgmt[0] == "counter":
                plan.counter, plan.reaction = cmasks[mgmt[1]], mgmt[2]
            else:
                plan.confirm, plan.confirm_reaction = cmasks["confirm"], mgmt[1]
        tr = _run(o, h, lo, c, lvl, b.atr, t, j0, n, e, a, plan, cost, pnl, at_close)
        tr.side = side
        trades.append(tr)
        busy = tr.exit
    return trades, pnl


def _run(
    o: np.ndarray,
    h: np.ndarray,
    lo: np.ndarray,
    c: np.ndarray,
    lvl: np.ndarray,
    atr: np.ndarray,
    t: int,
    j0: int,
    n: int,
    e: float,
    a: float,
    plan: Plan,
    cost: Costs,
    pnl: np.ndarray,
    at_close: bool,
) -> Trade:
    base = abs(e)
    risk0 = (e - plan.stop) if plan.stop is not None else 2.0 * a
    pieces = [[1.0, plan.stop]]
    targets = list(plan.targets)
    total = -cost.per_side
    pnl[j0] -= cost.per_side
    mark = e
    pending_exit = 0.0
    pending_add = False
    reacted = confirmed = False
    seen_a = seen_b = False
    peak = e
    reason = "end"
    last = min(n - 1, j0 + (plan.cap if plan.hold is None else plan.hold) - 1)

    def fill(j: int, frac: float, px: float) -> None:
        nonlocal total, mark
        rem = frac
        for p in pieces:
            q = min(p[0], rem)
            if q <= 0:
                continue
            gain = q * (px - mark) / base - q * cost.per_side
            pnl[j] += gain
            total += gain
            p[0] -= q
            rem -= q

    def open_frac() -> float:
        return sum(p[0] for p in pieces)

    j = j0
    while True:
        first = j == j0
        if not first:
            op = o[j]
            if pending_exit > 0:
                fill(j, min(pending_exit, open_frac()), op)
                pending_exit = 0.0
            if pending_add and open_frac() > EPS:
                add = P.ADD_SIZE
                pnl[j] -= add * cost.per_side + add * (op - mark) / base
                total -= add * cost.per_side + add * (op - mark) / base
                pieces.append(
                    [add, max(pieces[0][1] if pieces[0][1] is not None else -np.inf, op - 2.0 * a)]
                )
                pending_add = False
            for p in pieces:
                if p[0] > EPS and p[1] is not None and op <= p[1]:
                    q = p[0]
                    g = q * (op - mark) / base - q * cost.per_side
                    pnl[j] += g
                    total += g
                    p[0] = 0.0
                    reason = "stop_gap"
            while targets and open_frac() > EPS and op >= targets[0][0]:
                lvl_t, q = targets.pop(0)
                fill(j, open_frac() if not targets else min(q, open_frac()), op)
                reason = "target_gap"
                if plan.be_after_tp1:
                    for p in pieces:
                        p[1] = max(p[1], e) if p[1] is not None else e
        if open_frac() > EPS and not (first and at_close):
            stopped = False
            for p in pieces:
                if p[0] > EPS and p[1] is not None and lo[j] <= p[1]:
                    q = p[0]
                    g = q * (p[1] - mark) / base - q * cost.per_side
                    pnl[j] += g
                    total += g
                    p[0] = 0.0
                    stopped = True
                    reason = "stop"
            if not stopped and not first:
                while targets and open_frac() > EPS and h[j] >= targets[0][0]:
                    lvl_t, q = targets.pop(0)
                    fill(j, open_frac() if not targets else min(q, open_frac()), lvl_t)
                    reason = "target"
                    if plan.be_after_tp1:
                        for p in pieces:
                            p[1] = max(p[1], e) if p[1] is not None else e
        f = open_frac()
        if f > EPS:
            g = f * (c[j] - mark) / base - f * cost.borrow_per_bar
            pnl[j] += g
            total += g
        mark = c[j]
        if f <= EPS:
            break
        peak = max(peak, h[j])
        if plan.trail_atr is not None:
            for p in pieces:
                p[1] = max(p[1], peak - plan.trail_atr * a)
        if plan.trail_level and math.isfinite(lvl[j]):
            for p in pieces:
                p[1] = max(p[1], lvl[j] - P.LEVEL_BUFFER_ATR * a)
        if plan.exit_mask is not None and plan.exit_mask[j]:
            pending_exit, reason = 1e9, "signal"
        if plan.both_masks is not None:
            seen_a |= bool(plan.both_masks[0][j])
            seen_b |= bool(plan.both_masks[1][j])
            if seen_a and seen_b:
                pending_exit, reason = 1e9, "signal"
        if plan.counter is not None and not reacted and plan.counter[j]:
            reacted = True
            r = plan.reaction
            if r == "exit_full":
                pending_exit, reason = 1e9, "counter"
            elif r in ("exit_third", "exit_half"):
                pending_exit = 1.0 / 3.0 if r == "exit_third" else 0.5
            elif r == "stop_be":
                for p in pieces:
                    p[1] = max(p[1], e)
            elif r == "stop_level" and math.isfinite(lvl[j]):
                new = lvl[j] - P.LEVEL_BUFFER_ATR * a
                if new < c[j]:
                    for p in pieces:
                        p[1] = max(p[1], new)
            elif r == "tp_near" and targets:
                k = max(1.0, math.ceil((c[j] - e) / risk0 - EPS))
                targets = [(e + k * risk0, 1.0)]
        if plan.confirm is not None and not confirmed and j > j0 and plan.confirm[j]:
            confirmed = True
            cr = plan.confirm_reaction
            if cr in ("add", "add_hold_tp"):
                pending_add = True
            if cr in ("hold_tp", "add_hold_tp") and targets:
                targets = [(e + P.HOLD_TP_R * risk0, 1.0)]
        if j >= last:
            if j + 1 < n:
                pending_exit, reason = 1e9, "time"
                j += 1
                fill(j, open_frac(), o[j])
                mark = o[j]
            else:
                fill(j, open_frac(), c[j])
            break
        if j + 1 >= n:
            fill(j, open_frac(), c[j])
            break
        j += 1
    return Trade(t, j0, j, 1, total, total * base / risk0 if risk0 > 0 else 0.0, reason)


def daily(b: Bars, pnl: np.ndarray) -> np.ndarray:
    return np.bincount(b.day_id, weights=pnl, minlength=int(b.day_id.max()) + 1)

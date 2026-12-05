"""Signal atoms, entry signals and exit masks for the frozen grid (preregister_startupio).

Every array is aligned to the export's bars and uses only values known at that bar's close.
Shorts use the mirrored names from the preregistration; Mountain never confirms a short.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from flow_signals import preregister_startupio as P
from flow_signals.startupio.load import CRYPTO, Export


@dataclass
class Bars:
    symbol: str
    timeframe: str
    asset: str
    time: np.ndarray
    day: np.ndarray
    day_id: np.ndarray
    o: np.ndarray
    h: np.ndarray
    lo: np.ndarray
    c: np.ndarray
    atr: np.ndarray
    ds: np.ndarray
    dr: np.ndarray
    fv: np.ndarray
    lvl: np.ndarray
    flags: dict[str, np.ndarray]
    events: dict[str, np.ndarray] = field(default_factory=dict)
    states: dict[str, np.ndarray] = field(default_factory=dict)

    @property
    def n(self) -> int:
        return len(self.c)


def wilder_atr(h: np.ndarray, lo: np.ndarray, c: np.ndarray, n: int = P.ATR_BARS) -> np.ndarray:
    prev = np.r_[c[0], c[:-1]]
    tr = np.maximum(h - lo, np.maximum(np.abs(h - prev), np.abs(lo - prev)))
    out = np.full(len(c), np.nan)
    if len(c) <= n:
        return out
    out[n] = tr[1 : n + 1].mean()
    for i in range(n + 1, len(c)):
        out[i] = (out[i - 1] * (n - 1) + tr[i]) / n
    return out


def live(on: np.ndarray, off: np.ndarray) -> np.ndarray:
    """1 from an `on` bar until the next `off` bar (an `off` on the same bar wins)."""

    out = np.zeros(len(on), dtype=bool)
    cur = False
    for i in range(len(on)):
        if off[i]:
            cur = False
        elif on[i]:
            cur = True
        out[i] = cur
    return out


def within(x: np.ndarray, w: int) -> np.ndarray:
    """True if x fired on any of the last w+1 bars (inclusive)."""

    if w == 0:
        return x.copy()
    s = pd.Series(x.astype(np.int8)).rolling(w + 1, min_periods=1).max().to_numpy()
    return s > 0


def cross_up(x: np.ndarray, level: np.ndarray) -> np.ndarray:
    a = x > level
    prev = np.r_[False, a[:-1]]
    return a & ~prev & ~np.isnan(level)


def trailing_rank(x: np.ndarray, n: int) -> np.ndarray:
    s = pd.Series(x)
    return s.rolling(n, min_periods=n // 2).rank(pct=True).to_numpy()


def efficiency_ratio(c: np.ndarray, n: int = P.ER_BARS) -> np.ndarray:
    s = pd.Series(c)
    num = (s - s.shift(n)).abs()
    den = s.diff().abs().rolling(n).sum()
    return (num / den).to_numpy()


def from_export(ex: Export) -> Bars:
    f = ex.frame
    flags = {k: f[k].to_numpy().astype(bool) for k in f.columns if f[k].dtype == np.int8}
    o, h, lo, c = (f[k].to_numpy(float) for k in ("open", "high", "low", "close"))
    day = f["session"].to_numpy()
    _, day_id = np.unique(day, return_inverse=True)
    b = Bars(
        ex.symbol,
        ex.timeframe,
        "cr" if ex.symbol in CRYPTO else "eq",
        f["time"].to_numpy(),
        day,
        day_id,
        o,
        h,
        lo,
        c,
        wilder_atr(h, lo, c),
        f["dyn_support"].to_numpy(float),
        f["dyn_resistance"].to_numpy(float),
        f["flow_value"].to_numpy(float),
        f["flow_level"].to_numpy().astype(int),
        flags,
    )
    build_atoms(b)
    return b


def build_atoms(b: Bars) -> None:
    fl, c, lvl, fv = b.flags, b.c, b.lvl, b.fv
    lvl_prev = np.r_[lvl[0], lvl[:-1]]
    lvl_5 = pd.Series(lvl).shift(P.MTN_SLOPE_BARS).fillna(lvl[0] if len(lvl) else 0).to_numpy()
    fvz = np.nan_to_num(fv)
    rank = trailing_rank(fv, P.FV_RANK_BARS)
    ds, dr = b.ds, b.dr
    b.events = {
        "cont_up": fl["cont_up"],
        "white_bull": fl["white_bull"],
        "down_square": fl["down_square"],
        "xbar_down": fl["xbar1_down"] | fl["xbar2_down"],
        "up_triangle": fl["up_triangle"],
        "down_circle": fl["down_circle"],
        "oversold": fl["oversold"],
        "dr_break": cross_up(c, dr),
        "neg_cross": fl["neg_cross"],
        "fv_up0": cross_up(fv, np.zeros_like(fv)),
        "mtn_step_up": lvl > lvl_prev,
        "mtn_to_strong": (lvl >= 3) & (lvl_prev < 3),
        "cont_down": fl["cont_down"],
        "white_bear": fl["white_bear"],
        "up_square": fl["up_square"],
        "xbar_up": fl["xbar1_up"] | fl["xbar2_up"],
        "down_triangle": fl["down_triangle"],
        "up_circle": fl["up_circle"],
        "overbought": fl["overbought"],
        "ds_break": cross_up(-c, -ds),
        "pos_cross": fl["pos_cross"],
        "fv_dn0": cross_up(-fv, np.zeros_like(fv)),
    }
    bravo_blue = live(fl["cont_up"], fl["cont_down"])
    bravo_pink = live(fl["cont_down"], fl["cont_up"])
    echo_bull = live(fl["neg_cross"], fl["pos_cross"])
    echo_bear = live(fl["pos_cross"], fl["neg_cross"])
    with np.errstate(invalid="ignore"):
        b.states = {
            "bravo_blue_live": bravo_blue,
            "echo_bull_live": echo_bull,
            "fv_pos": fvz > 0,
            "fv_hi": np.nan_to_num(rank) >= P.FV_HI,
            "fv_lo": np.nan_to_num(rank, nan=1.0) <= P.FV_LO,
            "above_ds": c > np.nan_to_num(ds, nan=np.inf),
            "above_dr": c > np.nan_to_num(dr, nan=np.inf),
            "mtn_gt0": lvl > 0,
            "mtn_ge2": lvl >= 2,
            "mtn_ge3": lvl >= 3,
            "mtn_eq1": lvl == 1,
            "mtn_eq2": lvl == 2,
            "mtn_eq3": lvl == 3,
            "mtn_eq4": lvl == 4,
            "mtn_rising5": lvl > lvl_5,
            "mtn_falling5": lvl < lvl_5,
            "bravo_pink_live": bravo_pink,
            "echo_bear_live": echo_bear,
            "fv_neg": fvz < 0,
            "below_ds": c < np.nan_to_num(ds, nan=-np.inf),
            "below_dr": c < np.nan_to_num(dr, nan=-np.inf),
            "mtn_zero": lvl == 0,
            "mtn_drop1": lvl < lvl_prev,
            "mtn_to_zero": (lvl == 0) & (lvl_prev > 0),
            "er": efficiency_ratio(c),
        }
    if b.timeframe == "1D":
        b.states["weekly_r1_live"] = weekly_r1_live(b)


def weekly_r1_live(b: Bars) -> np.ndarray:
    """Weekly R1 state from daily flags, completed weeks only, usable from the next week."""

    t = pd.to_datetime(pd.Series(b.day))
    week = t.dt.to_period("W-FRI")
    df = pd.DataFrame(
        {
            "week": week,
            "cu": b.flags["cont_up"],
            "cd": b.flags["cont_down"],
            "nc": b.flags["neg_cross"],
            "pc": b.flags["pos_cross"],
        }
    )
    wk = df.groupby("week").max()
    blue = within(wk["cu"].to_numpy(), 1) & within(wk["nc"].to_numpy(), 1)
    entry = blue & (wk["cu"].to_numpy() | wk["nc"].to_numpy())
    state = np.zeros(len(wk), dtype=bool)
    on, seen_cd, seen_pc = False, False, False
    for i in range(len(wk)):
        if on:
            seen_cd |= bool(wk["cd"].iloc[i])
            seen_pc |= bool(wk["pc"].iloc[i])
            if seen_cd and seen_pc:
                on = False
        if not on and entry[i] and not (wk["cd"].iloc[i] or wk["pc"].iloc[i]):
            on, seen_cd, seen_pc = True, False, False
        state[i] = on
    usable = pd.Series(np.r_[False, state[:-1]], index=wk.index)
    return usable.reindex(week).to_numpy().astype(bool)


def entry_signal(b: Bars, spec: tuple) -> np.ndarray:
    kind = spec[0]
    ev, st = b.events, b.states
    if kind == "single":
        return ev[spec[1]].copy()
    if kind == "pair":
        _, a, c2, w = spec
        return (ev[a] & within(ev[c2], w)) | (ev[c2] & within(ev[a], w))
    if kind == "filter":
        return ev[spec[1]] & st[spec[2]]
    if kind == "triple":
        return ev[spec[1]] & st[spec[2]] & st[spec[3]]
    raise ValueError(spec)


def no_pink_since_blue(b: Bars, w: int) -> tuple[np.ndarray, np.ndarray]:
    """R1 core: both blues within w bars, and no pink of either type since the earlier blue."""

    ev = b.events
    both = (ev["cont_up"] & within(ev["neg_cross"], w)) | (
        ev["neg_cross"] & within(ev["cont_up"], w)
    )
    pink = ev["cont_down"] | ev["pos_cross"]
    clean = ~within(pink, w)
    return both & clean, pink


def author_signal(b: Bars, spec: tuple) -> np.ndarray:
    name = spec[0]
    ev, st = b.events, b.states
    if name in ("R1", "R1w"):
        sig, _ = no_pink_since_blue(b, int(spec[1]))
    elif name in ("R2", "R2w"):
        sig, _ = no_pink_since_blue(b, int(spec[1]))
        sig = sig & (b.lvl >= int(spec[2]))
    elif name == "R3":
        sig, _ = no_pink_since_blue(b, 3)
        sig = sig & pristine(b, int(spec[1]), int(spec[2])) & (np.nan_to_num(st["er"]) >= spec[3])
    elif name == "R4":
        us = ev["up_square"]
        prev_low = np.r_[np.nan, b.lo[:-1]]
        sig = np.r_[False, us[:-1]] & (b.c >= prev_low) & st["bravo_blue_live"]
    elif name == "R5":
        x, pos = float(spec[1]), float(spec[2])
        rng = np.where(b.h > b.lo, b.h - b.lo, np.nan)
        with np.errstate(invalid="ignore"):
            strong = (b.c > b.dr * (1 + x)) & ((b.c - b.lo) / rng >= pos)
        strong = np.nan_to_num(strong).astype(bool)
        sig = strong & ~np.r_[False, strong[:-1]]
    else:
        raise ValueError(spec)
    if name in ("R1w", "R2w"):
        sig = sig & st["weekly_r1_live"]
    return sig


def pristine(b: Bars, min_run: int, min_gap: int) -> np.ndarray:
    """At each bar: the previous completed blue run lasted >= min_run bars and the last cont_up is
    >= min_gap bars after the cont_down before it."""

    cu = np.flatnonzero(b.events["cont_up"])
    cd = np.flatnonzero(b.events["cont_down"])
    out = np.zeros(b.n, dtype=bool)
    for k in range(1, len(cu)):
        i = cu[k]
        prev_cd = cd[cd < i]
        if not len(prev_cd):
            continue
        last_cd = prev_cd[-1]
        start = cu[k - 1]
        run_end = cd[(cd > start)]
        if not len(run_end) or run_end[0] > i:
            continue
        run = run_end[0] - start
        nxt = cu[k + 1] if k + 1 < len(cu) else b.n
        if run >= min_run and i - last_cd >= min_gap:
            out[i:nxt] = True
    return out


def exit_masks(b: Bars, side: int) -> dict[str, np.ndarray]:
    ev, st = b.events, b.states
    if side == 1:
        below = b.c < np.nan_to_num(b.ds, nan=-np.inf)
        return {
            "opp_bravo": ev["cont_down"],
            "echo_cross": ev["pos_cross"],
            "mtn_drop1": st["mtn_drop1"],
            "mtn_zero": st["mtn_to_zero"],
            "author_order": ev["up_square"] | ev["cont_down"] | ev["pos_cross"] | below,
            "r1b_first": ev["cont_down"] | ev["pos_cross"],
            "close_below_level": below,
            "pink_a": ev["cont_down"],
            "pink_b": ev["pos_cross"],
        }
    above = b.c > np.nan_to_num(b.dr, nan=np.inf)
    return {
        "opp_bravo": ev["cont_up"],
        "echo_cross": ev["neg_cross"],
        "author_order": ev["down_square"] | ev["cont_up"] | ev["neg_cross"] | above,
        "r1b_first": ev["cont_up"] | ev["neg_cross"],
        "close_below_level": above,
        "pink_a": ev["cont_up"],
        "pink_b": ev["neg_cross"],
    }


def counter_masks(b: Bars, side: int) -> dict[str, np.ndarray]:
    ev, st = b.events, b.states
    if side == 1:
        out = {
            "cont_down": ev["cont_down"],
            "pos_cross": ev["pos_cross"],
            "up_square": ev["up_square"],
            "up_circle": ev["up_circle"],
            "mtn_drop1": st["mtn_drop1"],
            "white_bear": ev["white_bear"],
            "overbought": ev["overbought"],
            "xbar_up": ev["xbar_up"],
        }
        out["any_author"] = (
            out["cont_down"]
            | out["pos_cross"]
            | out["up_square"]
            | out["up_circle"]
            | out["mtn_drop1"]
        )
        out["confirm"] = ev["cont_up"] | ev["neg_cross"]
        return out
    out = {
        "cont_up": ev["cont_up"],
        "neg_cross": ev["neg_cross"],
        "down_square": ev["down_square"],
        "down_circle": ev["down_circle"],
        "white_bull": ev["white_bull"],
        "oversold": ev["oversold"],
        "xbar_down": ev["xbar_down"],
    }
    out["any_author"] = out["cont_up"] | out["neg_cross"] | out["down_square"] | out["down_circle"]
    out["confirm"] = ev["cont_down"] | ev["pos_cross"]
    return out

"""Round-2 portfolio-style hypotheses on daily bars: cross-sectional ranking (H3), filter/sizing on
buy-and-hold (H4), event magnitude (H5).

Positions are decided at day t's close and earn the open(t+1) -> open(t+2) return, so nothing uses
a bar before it closes. Costs are charged on every change of weight.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from flow_signals.startupio import atoms, engine


def open_to_open(b: atoms.Bars) -> pd.Series:
    """Return earned by a position decided at day t's close: open(t+1) -> open(t+2), stamped t."""

    o = pd.Series(b.o, index=b.day)
    return (o.shift(-2) / o.shift(-1) - 1.0).fillna(0.0)


def book(weights: pd.DataFrame, rets: pd.DataFrame, cost: dict[str, engine.Costs]) -> pd.Series:
    """Daily P&L of a weight matrix (rows = decision days, cols = symbols), net of turnover."""

    w = weights.reindex(rets.index).fillna(0.0)
    gross = (w * rets.reindex(columns=w.columns).fillna(0.0)).sum(axis=1)
    per_side = pd.Series({s: cost[s].per_side for s in w.columns})
    turnover = w.diff().abs().fillna(w.abs())
    borrow = pd.Series({s: cost[s].borrow_per_bar for s in w.columns})
    shorts = (-w.clip(upper=0.0) * borrow).sum(axis=1)
    return gross - (turnover * per_side).sum(axis=1) - shorts


def panel(bars: dict[str, atoms.Bars], values: dict[str, np.ndarray]) -> pd.DataFrame:
    cols = {s: pd.Series(values[s], index=bars[s].day).groupby(level=0).last() for s in bars}
    return pd.DataFrame(cols).sort_index()


def rank_score(b: atoms.Bars) -> np.ndarray:
    fresh = atoms.within(b.events["cont_up"] | b.events["neg_cross"], 4)
    return (
        b.states["bravo_blue_live"].astype(float)
        + b.states["echo_bull_live"].astype(float)
        + b.lvl / 4.0
        + fresh.astype(float)
    )


def momentum(b: atoms.Bars, n: int = 60) -> np.ndarray:
    c = pd.Series(b.c)
    return (c / c.shift(n) - 1.0).to_numpy()


def week_ends(days: pd.Index) -> np.ndarray:
    """True on the last trading day of each ISO week (the weekly rebalance decision day)."""

    wk = pd.to_datetime(days).to_period("W-FRI").to_numpy()
    return np.r_[wk[1:] != wk[:-1], True]


def top_n_weights(scores: pd.DataFrame, n: int, weekly: bool, short_n: int = 0) -> pd.DataFrame:
    w = pd.DataFrame(0.0, index=scores.index, columns=scores.columns)
    rebalance = week_ends(scores.index) if weekly else np.ones(len(scores), dtype=bool)
    current = pd.Series(0.0, index=scores.columns)
    for i, day in enumerate(scores.index):
        if rebalance[i]:
            row = scores.loc[day].dropna()
            current = pd.Series(0.0, index=scores.columns)
            if len(row) >= max(n, 1):
                ranked = row.sort_values(ascending=False, kind="stable")
                current[ranked.index[:n]] = 1.0 / n
                if short_n:
                    current[ranked.index[-short_n:]] = -1.0 / short_n
        w.loc[day] = current
    return w


def filter_weights(bars: dict[str, atoms.Bars], rule: str, state_fn) -> pd.DataFrame:
    vals = {}
    for s, b in bars.items():
        if rule == "F1":
            vals[s] = state_fn(b).astype(float)
        elif rule == "F2":
            vals[s] = np.where(b.lvl >= 3, 1.0, 0.5)
        else:
            vals[s] = b.states["bravo_blue_live"].astype(float)
    w = panel(bars, vals)
    active = w.notna().sum(axis=1).clip(lower=1)
    return w.fillna(0.0).div(active, axis=0)


def equal_weight(bars: dict[str, atoms.Bars]) -> pd.DataFrame:
    w = panel(bars, {s: np.ones(b.n) for s, b in bars.items()})
    active = w.notna().sum(axis=1).clip(lower=1)
    return w.fillna(0.0).div(active, axis=0)


def magnitude(b: atoms.Bars, event: np.ndarray, h: int) -> pd.DataFrame:
    """Per bar: |close[t+h]-close[t]|/ATR_t and forward/trailing realised-vol ratio, event flag."""

    c = pd.Series(b.c)
    move = (c.shift(-h) - c).abs() / pd.Series(b.atr)
    r = np.log(c).diff()
    fwd = r[::-1].rolling(h).std()[::-1].shift(-1)
    trail = r.rolling(20).std()
    return pd.DataFrame(
        {"day": b.day, "event": event, "move_atr": move, "rv_ratio": fwd / trail}
    ).dropna()


EVENT_GROUPS = {
    "bravo_diamond": ("cont_up", "cont_down"),
    "echo_cross": ("neg_cross", "pos_cross"),
    "mountain_change": ("mtn_step_up", "mtn_drop1"),
    "square": ("up_square", "down_square"),
}


def event_mask(b: atoms.Bars, group: str) -> np.ndarray:
    out = np.zeros(b.n, dtype=bool)
    for k in EVENT_GROUPS[group]:
        out |= b.events.get(k, b.states.get(k, np.zeros(b.n, dtype=bool)))
    return out


def clustered_diff(
    df: pd.DataFrame, col: str, draws: int = 2000, seed: int = 41
) -> dict[str, float]:
    """Event-minus-non-event mean of `col`, bootstrap resampling whole dates (cluster by date)."""

    by_day = df.groupby("day").apply(
        lambda g: pd.Series(
            {
                "e_sum": g.loc[g.event, col].sum(),
                "e_n": g.event.sum(),
                "n_sum": g.loc[~g.event, col].sum(),
                "n_n": (~g.event).sum(),
            }
        ),
        include_groups=False,
    )
    rng = np.random.default_rng(seed)
    arr = by_day.to_numpy()

    def diff(a: np.ndarray) -> float:
        e = a[:, 0].sum() / max(a[:, 1].sum(), 1)
        n = a[:, 2].sum() / max(a[:, 3].sum(), 1)
        return float(e - n)

    point = diff(arr)
    sims = np.array([diff(arr[rng.integers(0, len(arr), len(arr))]) for _ in range(draws)])
    return {
        "event_minus_other": round(point, 4),
        "ci95": [
            round(float(np.percentile(sims, 2.5)), 4),
            round(float(np.percentile(sims, 97.5)), 4),
        ],
        "events": int(arr[:, 1].sum()),
        "event_days": int((arr[:, 1] > 0).sum()),
    }

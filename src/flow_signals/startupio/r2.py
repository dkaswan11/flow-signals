"""Round-2 building blocks: frozen states, triggers, higher-timeframe gates, per-asset costs and
pooled daily scoring (preregister_startupio_r2)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import numpy as np
import pandas as pd

from flow_signals import preregister_startupio_r2 as R
from flow_signals.startupio import atoms, engine, mtf
from flow_signals.startupio.load import CRYPTO


def state(b: atoms.Bars, name: str) -> np.ndarray:
    out = np.ones(b.n, dtype=bool)
    for part in R.STATES[name]:
        out &= b.states[part]
    return out


def trigger(b: atoms.Bars, name: str, side: int) -> np.ndarray:
    s = state(b, name)
    turned_on = s & ~np.r_[False, s[:-1]]
    fresh = (
        (b.events["cont_up"] | b.events["neg_cross"])
        if side == 1
        else (b.events["cont_down"] | b.events["pos_cross"])
    )
    return turned_on | (fresh & s)


def bar_close(b: atoms.Bars) -> pd.Series:
    return mtf.close_times(pd.Series(b.time), b.timeframe, b.symbol in CRYPTO)


def gate(ltf: atoms.Bars, htf: atoms.Bars, name: str, extra_lag: int = 0) -> np.ndarray:
    """HTF state as of each LTF decision (LTF bar close), using closed HTF bars only."""

    return mtf.as_of(bar_close(htf), state(htf, name), bar_close(ltf), extra_lag).astype(bool)


def costs(b: atoms.Bars, side: int, mult: float = 1.0, retail: bool = False) -> engine.Costs:
    sym = b.symbol
    if sym in CRYPTO:
        return engine.Costs(R.COSTS["crypto_us_retail" if retail else "crypto"]["per_side"] * mult)
    tier = "etf" if sym in R.ETFS else ("stock_small" if sym in R.SMALL_TIER else "stock_large")
    per_year = {"1H": 252 * 7, "4H": 252 * 2, "1D": 252, "1W": 52}[b.timeframe]
    borrow = R.COSTS[tier]["borrow_per_year"] / per_year if side == -1 else 0.0
    return engine.Costs(R.COSTS[tier]["per_side"] * mult, borrow * mult)


def exit_spec(exit_name: str, timeframe: str) -> tuple:
    return ("r2", exit_name, R.CAP_BARS[timeframe])


@dataclass
class Result:
    daily: pd.Series
    trades: list[dict[str, Any]] = field(default_factory=list)


def run(
    b: atoms.Bars,
    signal: np.ndarray,
    side: int,
    exit_name: str,
    *,
    start: int = 0,
    end: int | None = None,
    delay: int = 0,
    cost_mult: float = 1.0,
    retail: bool = False,
    exit_override: tuple | None = None,
) -> Result:
    end = b.n if end is None else end
    sig = signal.copy()
    sig[:start] = False
    sig[end:] = False
    ex = exit_override or exit_spec(exit_name, b.timeframe)
    trades, pnl = engine.simulate(
        b, sig, side, ex, None, costs(b, side, cost_mult, retail), delay, end
    )
    daily = pd.Series(pnl[start:end]).groupby(b.day[start:end]).sum()
    rows = [
        {
            "symbol": b.symbol,
            "entry_day": b.day[t.entry],
            "exit_day": b.day[t.exit],
            "pnl": t.pnl,
            "r": t.r,
            "bars": t.exit - t.entry,
        }
        for t in trades
    ]
    return Result(daily, rows)


def pooled(results: list[Result]) -> pd.Series:
    """Equal weight across the symbols that have a bar on each day."""

    frame = pd.concat([r.daily for r in results], axis=1).sort_index()
    have = frame.notna().sum(axis=1).clip(lower=1)
    return frame.fillna(0.0).sum(axis=1) / have

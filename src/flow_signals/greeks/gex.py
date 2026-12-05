"""Dealer gamma profile, flip and walls from an option chain with open interest.

Sign convention (the GEX spec and bs.dealer_dollar_gamma): dealers are long customer-sold calls
(+gamma) and short customer-bought puts (-gamma). Dollar gamma per strike = sign x gamma x OI x
100 x S^2 x 0.01 (per 1% move). The flip is the spot level where total dealer gamma crosses
zero on a grid; walls are the strikes with the largest |$gamma| within +-5% of spot.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from flow_signals.greeks import bsm


@dataclass(frozen=True)
class Leg:
    strike: float
    cp: str
    oi: float
    iv: float
    t: float


@dataclass(frozen=True)
class Profile:
    total: float  # dealer $gamma at spot per 1% move
    flip: float | None
    put_wall: float | None
    call_wall: float | None


def dollar_gamma(leg: Leg, spot: float, r: float, q: float) -> float:
    g = bsm.greeks(spot, leg.strike, leg.t, r, q, leg.iv, leg.cp).gamma
    sign = 1.0 if leg.cp == "C" else -1.0
    return sign * g * leg.oi * 100.0 * spot * spot * 0.01


def total_gamma(legs: list[Leg], spot: float, r: float, q: float) -> float:
    return float(sum(dollar_gamma(leg, spot, r, q) for leg in legs))


def flip_level(
    legs: list[Leg], spot: float, r: float, q: float, span: float = 0.10, steps: int = 201
) -> float | None:
    """The grid level nearest spot where total dealer gamma changes sign, or None."""

    grid = np.linspace(spot * (1 - span), spot * (1 + span), steps)
    vals = np.array([total_gamma(legs, float(x), r, q) for x in grid])
    crossings = np.flatnonzero(np.sign(vals[:-1]) * np.sign(vals[1:]) < 0)
    if not len(crossings):
        return None
    pts = []
    for i in crossings:
        x0, x1, y0, y1 = grid[i], grid[i + 1], vals[i], vals[i + 1]
        pts.append(float(x0 - y0 * (x1 - x0) / (y1 - y0)))
    return min(pts, key=lambda x: abs(x - spot))


def walls(
    legs: list[Leg], spot: float, r: float, q: float, band: float = 0.05
) -> tuple[float | None, float | None]:
    by: dict[tuple[str, float], float] = {}
    for leg in legs:
        if abs(leg.strike / spot - 1.0) <= band:
            key = (leg.cp, leg.strike)
            by[key] = by.get(key, 0.0) + abs(dollar_gamma(leg, spot, r, q))
    puts = {k: v for (cp, k), v in by.items() if cp == "P" and v > 0}
    calls = {k: v for (cp, k), v in by.items() if cp == "C" and v > 0}
    return (
        max(puts, key=lambda k: puts[k]) if puts else None,
        max(calls, key=lambda k: calls[k]) if calls else None,
    )


def profile(legs: list[Leg], spot: float, r: float, q: float) -> Profile:
    put_wall, call_wall = walls(legs, spot, r, q)
    return Profile(total_gamma(legs, spot, r, q), flip_level(legs, spot, r, q), put_wall, call_wall)

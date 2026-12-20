"""Black-Scholes-Merton with a continuous dividend yield q.

Conventions: T in years (ACT/365 to the 16:00 ET expiry), r and q continuously compounded,
sigma annualized. `vega` is per 1.00 of volatility (divide by 100 for per vol point) and
`theta` per year (divide by 365 for per calendar day).
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime, time
from zoneinfo import ZoneInfo

NY = ZoneInfo("America/New_York")
SQRT_2PI = math.sqrt(2.0 * math.pi)


def norm_pdf(x: float) -> float:
    return math.exp(-0.5 * x * x) / SQRT_2PI


def norm_cdf(x: float) -> float:
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def year_fraction(now: datetime, expiry_day: datetime | object) -> float:
    """ACT/365 from `now` to 16:00 ET on the expiry date."""

    exp = datetime.combine(expiry_day, time(16, 0), NY)  # type: ignore[arg-type]
    return max((exp - now.astimezone(NY)).total_seconds(), 0.0) / (365.0 * 86400.0)


def _d1_d2(s: float, k: float, t: float, r: float, q: float, sigma: float) -> tuple[float, float]:
    vs = sigma * math.sqrt(t)
    d1 = (math.log(s / k) + (r - q + 0.5 * sigma * sigma) * t) / vs
    return d1, d1 - vs


def price(s: float, k: float, t: float, r: float, q: float, sigma: float, cp: str) -> float:
    if t <= 0 or sigma <= 0:
        intrinsic = max(s - k, 0.0) if cp == "C" else max(k - s, 0.0)
        return intrinsic
    d1, d2 = _d1_d2(s, k, t, r, q, sigma)
    dq, dr = math.exp(-q * t), math.exp(-r * t)
    if cp == "C":
        return s * dq * norm_cdf(d1) - k * dr * norm_cdf(d2)
    return k * dr * norm_cdf(-d2) - s * dq * norm_cdf(-d1)


@dataclass(frozen=True)
class Greeks:
    delta: float
    gamma: float
    vega: float
    theta: float


def greeks(s: float, k: float, t: float, r: float, q: float, sigma: float, cp: str) -> Greeks:
    if t <= 0 or sigma <= 0 or s <= 0 or k <= 0:
        return Greeks(0.0, 0.0, 0.0, 0.0)
    d1, d2 = _d1_d2(s, k, t, r, q, sigma)
    dq, dr = math.exp(-q * t), math.exp(-r * t)
    pdf = norm_pdf(d1)
    gamma = dq * pdf / (s * sigma * math.sqrt(t))
    vega = s * dq * pdf * math.sqrt(t)
    decay = -s * dq * pdf * sigma / (2.0 * math.sqrt(t))
    if cp == "C":
        delta = dq * norm_cdf(d1)
        theta = decay - r * k * dr * norm_cdf(d2) + q * s * dq * norm_cdf(d1)
    else:
        delta = -dq * norm_cdf(-d1)
        theta = decay + r * k * dr * norm_cdf(-d2) - q * s * dq * norm_cdf(-d1)
    return Greeks(delta, gamma, vega, theta)


def implied_vol(
    target: float, s: float, k: float, t: float, r: float, q: float, cp: str
) -> float | None:
    """Bisection on [1e-4, 5] to 1e-10 (price rises monotonically in vol). None when the price is
    outside no-arbitrage bounds."""

    if target <= 0 or t <= 0:
        return None
    lo, hi = 1e-4, 5.0
    f_lo = price(s, k, t, r, q, lo, cp) - target
    f_hi = price(s, k, t, r, q, hi, cp) - target
    if f_lo > 0 or f_hi < 0:
        return None
    while hi - lo > 1e-10:
        mid = 0.5 * (lo + hi)
        if price(s, k, t, r, q, mid, cp) < target:
            lo = mid
        else:
            hi = mid
    return 0.5 * (lo + hi)

"""Black-Scholes gamma and a dealer gamma-exposure estimate.

Dealer sign follows the common squeeze-style convention: customer-sold calls
leave dealers long calls (positive gamma) and customer-bought puts leave
dealers short puts (negative gamma). Dollar gamma is per 1% move in the spot.
"""

from __future__ import annotations

import math


def _norm_pdf(x: float) -> float:
    return math.exp(-0.5 * x * x) / math.sqrt(2.0 * math.pi)


def _norm_cdf(x: float) -> float:
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def d1(spot: float, strike: float, t_years: float, sigma: float, rate: float, div: float) -> float:
    vol_sqrt = sigma * math.sqrt(t_years)
    return (math.log(spot / strike) + (rate - div + 0.5 * sigma * sigma) * t_years) / vol_sqrt


def gamma(
    spot: float, strike: float, t_years: float, sigma: float, rate: float, div: float
) -> float:
    """European call and put gamma. Zero when inputs are not a live option."""

    if spot <= 0 or strike <= 0 or t_years <= 0 or sigma <= 0:
        return 0.0
    pdf = _norm_pdf(d1(spot, strike, t_years, sigma, rate, div))
    return math.exp(-div * t_years) * pdf / (spot * sigma * math.sqrt(t_years))


def dealer_dollar_gamma(
    option_gamma: float,
    open_interest: float,
    spot: float,
    *,
    right: str,
    multiplier: float = 100.0,
) -> float:
    """Dealer dollar gamma for a 1% spot move. `right` is 'C' or 'P'."""

    if open_interest <= 0 or spot <= 0:
        return 0.0
    sign = 1.0 if right == "C" else -1.0 if right == "P" else 0.0
    return sign * option_gamma * open_interest * multiplier * spot * spot * 0.01


def call_delta(
    spot: float, strike: float, t_years: float, sigma: float, rate: float, div: float
) -> float:
    if spot <= 0 or strike <= 0 or t_years <= 0 or sigma <= 0:
        return 0.0
    return math.exp(-div * t_years) * _norm_cdf(d1(spot, strike, t_years, sigma, rate, div))

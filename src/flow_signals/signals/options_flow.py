"""Options scores. Rolling medians use only prior sessions."""

from __future__ import annotations

import numpy as np
import pandas as pd

from flow_signals.bs import dealer_dollar_gamma, gamma
from flow_signals.preregister import GEX


def excess_vs_past_median(values: np.ndarray, window: int) -> np.ndarray:
    series = pd.Series(np.asarray(values, dtype=float))
    median = series.shift(1).rolling(window, min_periods=window).median()
    return (series - median).to_numpy(dtype=float)


def contract_dollar_gamma(
    *,
    spot: float,
    strike: float,
    t_years: float,
    iv: float,
    open_interest: float,
    right: str,
    rate: float,
    div: float,
) -> float:
    model = gamma(spot, strike, t_years, iv, rate, div)
    return dealer_dollar_gamma(
        model,
        open_interest,
        spot,
        right=right,
        multiplier=float(GEX["multiplier"]),
    )

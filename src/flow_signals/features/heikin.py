"""Heikin-Ashi bars (preregister.ECLIPSE_PROXY). Each value uses only bars up to its close."""

from __future__ import annotations

import numpy as np


def heikin_ashi(
    open_: np.ndarray, high: np.ndarray, low: np.ndarray, close: np.ndarray
) -> tuple[np.ndarray, np.ndarray]:
    """(ha_open, ha_close). ha_open[0] = (o+c)/2; then the mean of the prior HA open/close."""
    o, h, lo, c = (np.asarray(x, dtype=float) for x in (open_, high, low, close))
    ha_close = (o + h + lo + c) / 4.0
    ha_open = np.empty_like(ha_close)
    if len(ha_close):
        ha_open[0] = (o[0] + c[0]) / 2.0
    for i in range(1, len(ha_close)):
        ha_open[i] = (ha_open[i - 1] + ha_close[i - 1]) / 2.0
    return ha_open, ha_close


def ha_green(open_: np.ndarray, high: np.ndarray, low: np.ndarray, close: np.ndarray) -> np.ndarray:
    ha_open, ha_close = heikin_ashi(open_, high, low, close)
    return ha_close > ha_open

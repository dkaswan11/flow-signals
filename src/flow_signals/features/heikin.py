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


def _ema(x: np.ndarray, span: int) -> np.ndarray:
    """Causal EMA (adjust=False): each value uses only bars up to its own."""
    alpha = 2.0 / (span + 1.0)
    out = np.empty(len(x), dtype=float)
    if len(x):
        out[0] = x[0]
    for i in range(1, len(x)):
        out[i] = alpha * x[i] + (1.0 - alpha) * out[i - 1]
    return out


def _sma(x: np.ndarray, window: int) -> np.ndarray:
    out = np.full(len(x), np.nan)
    if len(x) >= window:
        csum = np.cumsum(np.concatenate(([0.0], x)))
        out[window - 1 :] = (csum[window:] - csum[:-window]) / window
    return out


def variant_green(
    variant: str,
    open_: np.ndarray,
    high: np.ndarray,
    low: np.ndarray,
    close: np.ndarray,
    *,
    sha_ema: int = 10,
    trend_sma: int = 50,
) -> np.ndarray:
    """preregister.ECLIPSE_PROXY variants: ha, sha (EMA-smoothed OHLC first), ha_trend."""
    o, h, lo, c = (np.asarray(x, dtype=float) for x in (open_, high, low, close))
    if variant == "ha":
        return ha_green(o, h, lo, c)
    if variant == "sha":
        return ha_green(*(_ema(x, sha_ema) for x in (o, h, lo, c)))
    if variant == "ha_trend":
        sma = _sma(c, trend_sma)
        above = np.where(np.isfinite(sma), c > sma, False)
        return ha_green(o, h, lo, c) & above
    raise ValueError(variant)

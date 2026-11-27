"""Causal rolling features. Index i uses only observations at or before i."""

from __future__ import annotations

import numpy as np


def rolling_sum_inclusive(values: np.ndarray, window: int) -> np.ndarray:
    """Sum of values[i-window+1 : i+1]. NaN until the window is full."""

    x = np.asarray(values, dtype=float)
    n = len(x)
    out = np.full(n, np.nan)
    if window < 1 or n < window:
        return out
    c = np.cumsum(x)
    prev = np.concatenate((np.array([0.0]), c[:-window]))
    out[window - 1 :] = c[window - 1 :] - prev
    return out


def rolling_past_mean_std(values: np.ndarray, window: int) -> tuple[np.ndarray, np.ndarray]:
    """Mean and sample std of values[i-window:i], excluding i. NaN for i < window."""

    x = np.asarray(values, dtype=float)
    n = len(x)
    mean = np.full(n, np.nan)
    std = np.full(n, np.nan)
    if window < 2 or n <= window:
        return mean, std
    c1 = np.cumsum(x)
    c2 = np.cumsum(x * x)
    idx = np.arange(window, n)
    end = c1[idx - 1]
    end_sq = c2[idx - 1]
    base_idx = idx - window - 1
    base = np.where(base_idx >= 0, c1[np.clip(base_idx, 0, None)], 0.0)
    base_sq = np.where(base_idx >= 0, c2[np.clip(base_idx, 0, None)], 0.0)
    total = end - base
    total_sq = end_sq - base_sq
    mean[idx] = total / window
    var = (total_sq - (total * total) / window) / (window - 1)
    std[idx] = np.sqrt(np.maximum(var, 0.0))
    return mean, std


def past_zscore(values: np.ndarray, window: int) -> np.ndarray:
    """Z-score of values[i] against the previous `window` observations."""

    mean, std = rolling_past_mean_std(values, window)
    out = np.full(len(values), np.nan)
    ok = np.isfinite(mean) & np.isfinite(std) & (std > 0)
    out[ok] = (np.asarray(values, dtype=float)[ok] - mean[ok]) / std[ok]
    return out

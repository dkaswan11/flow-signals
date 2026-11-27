"""GEX scores. Every value at index d uses data known at the close of d only."""

from __future__ import annotations

import math

import numpy as np
import pandas as pd


def trailing_percentile(values: np.ndarray, window: int) -> np.ndarray:
    """Share of the prior `window` values strictly below today's. NaN until warm."""
    x = np.asarray(values, dtype=float)
    out = np.full(len(x), np.nan)
    for i in range(window, len(x)):
        past = x[i - window : i]
        past = past[np.isfinite(past)]
        if len(past) == window and np.isfinite(x[i]):
            out[i] = float(np.mean(past < x[i]))
    return out


def s1_size(gex_pct: np.ndarray, floor: float) -> np.ndarray:
    """S1 overlay: hold clip(pct, floor, 1) of the account in SPY. Flat while not warm."""
    pct = np.asarray(gex_pct, dtype=float)
    return np.where(np.isfinite(pct), np.clip(pct, floor, 1.0), 0.0)


def inverse_size(risk_pct: np.ndarray, floor: float) -> np.ndarray:
    """Baseline overlays: size down when a risk gauge (VIX, trailing RV) is high."""
    pct = np.asarray(risk_pct, dtype=float)
    return np.where(np.isfinite(pct), np.clip(1.0 - pct, floor, 1.0), 0.0)


def _ranks(x: np.ndarray) -> np.ndarray:
    return pd.Series(x).rank(method="average").to_numpy(dtype=float)


def partial_spearman(
    x: np.ndarray, y: np.ndarray, controls: list[np.ndarray]
) -> tuple[float | None, float | None, int]:
    """Spearman of x and y after regressing both ranks on the control ranks.

    The p-value is two-sided from the normal approximation to the t statistic
    (n is in the hundreds or more here), with n - 2 - len(controls) degrees of freedom.
    """
    cols = [np.asarray(x, float), np.asarray(y, float)] + [np.asarray(c, float) for c in controls]
    ok = np.all(np.isfinite(np.column_stack(cols)), axis=1)
    n = int(ok.sum())
    k = len(controls)
    if n < k + 10:
        return None, None, n
    rx, ry = _ranks(cols[0][ok]), _ranks(cols[1][ok])
    if k:
        design = np.column_stack([np.ones(n)] + [_ranks(c[ok]) for c in cols[2:]])
        rx = rx - design @ np.linalg.lstsq(design, rx, rcond=None)[0]
        ry = ry - design @ np.linalg.lstsq(design, ry, rcond=None)[0]
    r = float(np.corrcoef(rx, ry)[0, 1])
    df = n - 2 - k
    t = r * math.sqrt(df / max(1e-12, 1.0 - r * r))
    p = math.erfc(abs(t) / math.sqrt(2.0))
    return r, p, n

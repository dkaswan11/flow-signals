"""Pre-registered order-flow scores. Windows end at the current bar."""

from __future__ import annotations

import numpy as np
import pandas as pd


def _past_z(series: pd.Series, window: int) -> pd.Series:
    past = series.shift(1)
    mean = past.rolling(window, min_periods=window).mean()
    std = past.rolling(window, min_periods=window).std(ddof=1)
    return (series - mean) / std.replace(0.0, np.nan)


def imbalance_score(taker_buy: np.ndarray, volume: np.ndarray, lookback: int) -> np.ndarray:
    buy = pd.Series(np.asarray(taker_buy, dtype=float))
    vol = pd.Series(np.asarray(volume, dtype=float))
    sell = vol - buy
    num = (buy - sell).rolling(lookback, min_periods=lookback).sum()
    den = vol.rolling(lookback, min_periods=lookback).sum()
    score = num / den.replace(0.0, np.nan)
    return score.to_numpy(dtype=float)


def threshold_long(score: np.ndarray, threshold: float) -> np.ndarray:
    values = np.asarray(score, dtype=float)
    out = np.zeros(len(values), dtype=float)
    ok = np.isfinite(values) & (values > threshold)
    out[ok] = 1.0
    return out


def cvd_score(
    taker_buy: np.ndarray, volume: np.ndarray, lookback: int, z_window: int
) -> np.ndarray:
    buy = pd.Series(np.asarray(taker_buy, dtype=float))
    vol = pd.Series(np.asarray(volume, dtype=float))
    delta = (2.0 * buy - vol).rolling(lookback, min_periods=lookback).sum()
    return _past_z(delta, z_window).to_numpy(dtype=float)


def absorption_score(
    open_px: np.ndarray,
    close_px: np.ndarray,
    volume: np.ndarray,
    vol_window: int,
    vol_z_min: float,
    ret_z_max: float,
) -> np.ndarray:
    """Fade a bar whose volume is extreme and whose return is not. +1 is long."""

    opened = pd.Series(np.asarray(open_px, dtype=float))
    closed = pd.Series(np.asarray(close_px, dtype=float))
    vol = pd.Series(np.asarray(volume, dtype=float))
    ret = closed / opened - 1.0
    vol_z = _past_z(vol, vol_window).to_numpy(dtype=float)
    ret_z = _past_z(ret, vol_window).to_numpy(dtype=float)
    ret_v = ret.to_numpy(dtype=float)
    score = np.zeros(len(opened), dtype=float)
    fade = (
        np.isfinite(vol_z)
        & np.isfinite(ret_z)
        & (vol_z > vol_z_min)
        & (np.abs(ret_z) < ret_z_max)
        & (ret_v != 0)
    )
    score[fade] = -np.sign(ret_v[fade])
    return score


def large_print_score(
    large_buy_qty: np.ndarray, large_sell_qty: np.ndarray, volume: np.ndarray
) -> np.ndarray:
    buy = np.asarray(large_buy_qty, dtype=float)
    sell = np.asarray(large_sell_qty, dtype=float)
    vol = np.asarray(volume, dtype=float)
    out = np.full(len(vol), np.nan)
    ok = np.isfinite(vol) & (vol > 0)
    out[ok] = (buy[ok] - sell[ok]) / vol[ok]
    return out

"""Information coefficient, hit rate, and a circular block-bootstrap Sharpe CI."""

from __future__ import annotations

import math
from typing import Any

import numpy as np

from flow_signals.preregister import BOOTSTRAP_BLOCK, BOOTSTRAP_REPS, BOOTSTRAP_SEED


def _finite_pair(score: np.ndarray, forward: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    s = np.asarray(score, dtype=float)
    f = np.asarray(forward, dtype=float)
    ok = np.isfinite(s) & np.isfinite(f)
    return s[ok], f[ok]


def information_coefficient(score: np.ndarray, forward: np.ndarray) -> float | None:
    """Spearman rank correlation. None when fewer than 3 finite pairs."""

    s, f = _finite_pair(score, forward)
    if len(s) < 3:
        return None
    if np.unique(s).size < 2 or np.unique(f).size < 2:
        return None
    s_rank = np.argsort(np.argsort(s)).astype(float)
    f_rank = np.argsort(np.argsort(f)).astype(float)
    s_rank -= s_rank.mean()
    f_rank -= f_rank.mean()
    denom = math.sqrt(float(np.dot(s_rank, s_rank) * np.dot(f_rank, f_rank)))
    if denom == 0:
        return None
    return float(np.dot(s_rank, f_rank) / denom)


def hit_rate(score: np.ndarray, forward: np.ndarray) -> float | None:
    """Share of non-zero scores whose sign matches the forward return."""

    s, f = _finite_pair(score, forward)
    active = (s != 0) & (f != 0)
    if not np.any(active):
        return None
    return float(np.mean(np.sign(s[active]) == np.sign(f[active])))


def sharpe_ratio(daily_returns: np.ndarray, ann_factor: float) -> float | None:
    r = np.asarray(daily_returns, dtype=float)
    r = r[np.isfinite(r)]
    if len(r) < 2:
        return None
    sd = float(r.std(ddof=1))
    if sd == 0:
        return None
    return float(r.mean() / sd * math.sqrt(ann_factor))


def block_bootstrap_ci(
    daily_pnl: np.ndarray,
    starting_equity: float,
    ann_factor: float,
    *,
    block: int = BOOTSTRAP_BLOCK,
    n_boot: int = BOOTSTRAP_REPS,
    seed: int = BOOTSTRAP_SEED,
    ci_level: float = 0.95,
) -> dict[str, Any] | None:
    """Circular block bootstrap of daily pnl.

    Sharpe uses pnl / starting equity as a fixed-notional daily return.
    The net-pnl interval is the bootstrap distribution of the summed pnl,
    scaled back to the original sample length.
    """

    pnl = np.asarray(daily_pnl, dtype=float)
    pnl = pnl[np.isfinite(pnl)]
    n = len(pnl)
    point = sharpe_ratio(pnl / starting_equity, ann_factor)
    if point is None or n < block:
        return None
    rng = np.random.default_rng(seed)
    n_blocks = int(math.ceil(n / block))
    sharpes: list[float] = []
    totals: list[float] = []
    returns = pnl / starting_equity
    for _ in range(n_boot):
        starts = rng.integers(0, n, size=n_blocks)
        sample = np.empty(n_blocks * block, dtype=float)
        for i, start in enumerate(starts):
            for k in range(block):
                sample[i * block + k] = returns[(int(start) + k) % n]
        sample = sample[:n]
        sd = float(sample.std(ddof=1))
        if sd == 0:
            continue
        sharpes.append(float(sample.mean() / sd * math.sqrt(ann_factor)))
        totals.append(float(sample.sum() * starting_equity))
    if len(sharpes) < 10:
        return None
    alpha = (1.0 - ci_level) / 2.0
    s = np.asarray(sharpes)
    t = np.asarray(totals)
    return {
        "value": point,
        "ci_low": float(np.quantile(s, alpha)),
        "ci_high": float(np.quantile(s, 1.0 - alpha)),
        "ci_level": ci_level,
        "method": "circular_block_bootstrap",
        "n_boot": int(len(sharpes)),
        "block": block,
        "seed": seed,
        "net_pnl_ci_low": float(np.quantile(t, alpha)),
        "net_pnl_ci_high": float(np.quantile(t, 1.0 - alpha)),
    }

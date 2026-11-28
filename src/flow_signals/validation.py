"""Overfitting guards for the confluence study (docs/CONFLUENCE.md, Validation).

- Deflated Sharpe ratio: Bailey & Lopez de Prado (2014), "The Deflated Sharpe Ratio".
- Probability of backtest overfitting by CSCV: Bailey, Borwein, Lopez de Prado & Zhu (2017).
- Placebo gate: permute the per-session gate labels and recompute the gated Sharpe.
- Random entries matched on time of day, holding time and notional.
Sharpe ratios here are per period (not annualized) unless a function says otherwise.
"""

from __future__ import annotations

import itertools
import math
from collections.abc import Sequence
from typing import Any

import numpy as np
import pandas as pd

from flow_signals.costs import CostSchedule
from flow_signals.features.intraday import OPEN_MINUTE, prepare_1m

EULER_GAMMA = 0.5772156649015329
PLACEBO_SHUFFLES = 500  # docs/CONFLUENCE.md: placebo gate shuffle (500x)
RANDOM_DRAWS = 1000  # spec 4.6: random entries, 1,000 draws
VALIDATION_SEED = 38


def norm_cdf(x: float) -> float:
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def norm_ppf(p: float) -> float:
    """Inverse normal CDF: Acklam's rational approximation plus two Newton steps."""

    if not 0.0 < p < 1.0:
        return -math.inf if p <= 0.0 else math.inf
    a = (-39.69683028665376, 220.9460984245205, -275.9285104469687, 138.3577518672690)
    a += (-30.66479806614716, 2.506628277459239)
    b = (-54.47609879822406, 161.5858368580409, -155.6989798598866, 66.80131188771972)
    b += (-13.28068155288572,)
    c = (-0.007784894002430293, -0.3223964580411365, -2.400758277161838, -2.549732539343734)
    c += (4.374664141464968, 2.938163982698783)
    d = (0.007784695709041462, 0.3224671290700398, 2.445134137142996, 3.754408661907416)
    lo = 0.02425
    if p < lo or p > 1.0 - lo:
        q = math.sqrt(-2.0 * math.log(p if p < lo else 1.0 - p))
        x = (((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q + c[5]) / (
            (((d[0] * q + d[1]) * q + d[2]) * q + d[3]) * q + 1.0
        )
        x = x if p < lo else -x
    else:
        q = p - 0.5
        r = q * q
        x = (
            (((((a[0] * r + a[1]) * r + a[2]) * r + a[3]) * r + a[4]) * r + a[5])
            * q
            / (((((b[0] * r + b[1]) * r + b[2]) * r + b[3]) * r + b[4]) * r + 1.0)
        )
    for _ in range(2):
        x -= (norm_cdf(x) - p) * math.sqrt(2.0 * math.pi) * math.exp(0.5 * x * x)
    return x


def expected_max_sharpe(n_trials: int, var_trial_sr: float) -> float:
    """E[max SR] of n independent trials with true SR 0 and the given variance (SR_0)."""

    if n_trials <= 1:
        return 0.0
    n = float(n_trials)
    z1 = norm_ppf(1.0 - 1.0 / n)
    z2 = norm_ppf(1.0 - 1.0 / (n * math.e))
    return math.sqrt(max(var_trial_sr, 0.0)) * ((1.0 - EULER_GAMMA) * z1 + EULER_GAMMA * z2)


def probabilistic_sharpe(sr: float, sr0: float, skew: float, kurtosis: float, n_obs: int) -> float:
    """P(true SR > sr0). `kurtosis` is the raw (non-excess) kurtosis; 3 for a normal."""

    denom = 1.0 - skew * sr + (kurtosis - 1.0) / 4.0 * sr * sr
    if n_obs < 2 or denom <= 0:
        return float("nan")
    return norm_cdf((sr - sr0) * math.sqrt(n_obs - 1.0) / math.sqrt(denom))


def deflated_sharpe(
    sr: float, n_trials: int, var_trial_sr: float, skew: float, kurtosis: float, n_obs: int
) -> float:
    """DSR = PSR against the expected maximum Sharpe of `n_trials` trials."""

    sr0 = expected_max_sharpe(n_trials, var_trial_sr)
    return probabilistic_sharpe(sr, sr0, skew, kurtosis, n_obs)


def return_moments(returns: np.ndarray) -> dict[str, float]:
    r = np.asarray(returns, dtype=float)
    r = r[np.isfinite(r)]
    sd = float(r.std(ddof=1)) if len(r) > 1 else 0.0
    if sd == 0:
        return {"sr": float("nan"), "skew": 0.0, "kurtosis": 3.0, "n": len(r)}
    z = (r - r.mean()) / r.std(ddof=0)
    return {
        "sr": float(r.mean() / sd),
        "skew": float(np.mean(z**3)),
        "kurtosis": float(np.mean(z**4)),
        "n": len(r),
    }


def dsr_for(returns: np.ndarray, trial_srs: Sequence[float]) -> dict[str, Any]:
    """DSR of one return series given the per-period Sharpe of every trial (itself included)."""

    m = return_moments(returns)
    srs = np.asarray([s for s in trial_srs if np.isfinite(s)], dtype=float)
    var = float(srs.var(ddof=1)) if len(srs) > 1 else 0.0
    n_trials = max(len(list(trial_srs)), 1)
    value = float("nan")
    if np.isfinite(m["sr"]):
        value = deflated_sharpe(m["sr"], n_trials, var, m["skew"], m["kurtosis"], m["n"])
    return {**m, "n_trials": n_trials, "var_trial_sr": var, "dsr": value}


def pbo_cscv(matrix: np.ndarray, n_splits: int = 16) -> dict[str, Any]:
    """PBO by combinatorially symmetric cross-validation on (n_periods x n_configs) returns.

    Rows are cut into `n_splits` contiguous groups (leading rows dropped to make them even).
    For each half/half split the in-sample best config is ranked out of sample; PBO is the
    share of splits where its relative rank is at or below the median (logit <= 0).
    """

    m = np.asarray(matrix, dtype=float)
    if n_splits % 2 or n_splits < 2:
        raise ValueError("n_splits must be even")
    t, n = m.shape
    rows = (t // n_splits) * n_splits
    if rows == 0 or n < 2:
        return {"pbo": float("nan"), "n_combinations": 0, "logits": []}
    groups = np.nan_to_num(m[t - rows :]).reshape(n_splits, rows // n_splits, n)
    s1, s2, cnt = groups.sum(axis=1), (groups**2).sum(axis=1), groups.shape[1]
    logits = []
    for train in itertools.combinations(range(n_splits), n_splits // 2):
        mask = np.zeros(n_splits, dtype=bool)
        mask[list(train)] = True
        # A config that never trades has no Sharpe; it ranks last on both halves.
        best = int(np.argmax(np.nan_to_num(_group_sharpe(s1, s2, cnt, mask), nan=-np.inf)))
        oos = _group_sharpe(s1, s2, cnt, ~mask)
        rank = int(np.argsort(np.argsort(np.nan_to_num(oos, nan=-np.inf)))[best]) + 1
        omega = rank / (n + 1.0)
        logits.append(math.log(omega / (1.0 - omega)))
    arr = np.asarray(logits)
    return {"pbo": float(np.mean(arr <= 0.0)), "n_combinations": len(arr), "logits": logits}


def _group_sharpe(s1: np.ndarray, s2: np.ndarray, cnt: int, mask: np.ndarray) -> np.ndarray:
    k = cnt * int(mask.sum())
    total, total_sq = s1[mask].sum(axis=0), s2[mask].sum(axis=0)
    mean = total / k
    var = (total_sq - k * mean * mean) / (k - 1)
    sd = np.sqrt(np.maximum(var, 0.0))
    with np.errstate(divide="ignore", invalid="ignore"):
        return np.where(sd > 0, mean / sd, np.nan)


def shuffle_gate_labels(labels: Sequence[str], seed: int | np.random.Generator) -> np.ndarray:
    """A random permutation of the per-session gate labels (same counts, new days)."""

    rng = seed if isinstance(seed, np.random.Generator) else np.random.default_rng(seed)
    return rng.permutation(np.asarray(labels, dtype=object))


def _gated_sharpe(pnl: np.ndarray, labels: np.ndarray, playbook: str) -> float:
    active = (labels == playbook) | (labels == "both")
    r = np.where(active, pnl, 0.0)
    sd = float(r.std(ddof=1))
    return float(r.mean() / sd) if sd > 0 else float("nan")


def placebo_gate_test(
    session_pnl: np.ndarray,
    labels: Sequence[str],
    playbook: str,
    *,
    n_shuffles: int = PLACEBO_SHUFFLES,
    seed: int = VALIDATION_SEED,
) -> dict[str, Any]:
    """Gate the always-on daily PnL by the real labels, then by shuffled ones.

    Approximation: a session's PnL when active is taken from the ungated run, so equity
    and weekly-pause interactions between sessions are ignored.
    """

    pnl = np.asarray(session_pnl, dtype=float)
    lab = np.asarray(labels, dtype=object)
    real = _gated_sharpe(pnl, lab, playbook)
    rng = np.random.default_rng(seed)
    draws = np.asarray(
        [_gated_sharpe(pnl, shuffle_gate_labels(lab, rng), playbook) for _ in range(n_shuffles)]
    )
    finite = draws[np.isfinite(draws)]
    if not np.isfinite(real) or len(finite) == 0:
        return {"real_sharpe": real, "p95": None, "p_value": None, "beats_p95": False}
    p95 = float(np.quantile(finite, 0.95))
    p_value = float((1 + np.sum(finite >= real)) / (len(finite) + 1))
    return {
        "real_sharpe": real,
        "p95": p95,
        "p_value": p_value,
        "beats_p95": bool(real > p95),
        "n_shuffles": int(len(finite)),
        "seed": seed,
    }


def _open_grid(bars_1m: pd.DataFrame) -> np.ndarray:
    m1 = prepare_1m(bars_1m)
    grid = m1.pivot_table(index="session", columns="mod", values="open", aggfunc="first")
    return grid.reindex(columns=range(int(m1["mod"].max()) + 1)).to_numpy(dtype=float)


def random_entry_baseline(
    bars_1m: pd.DataFrame,
    trades: Sequence[dict],
    cost: CostSchedule,
    *,
    actual_net: float | None = None,
    n_draws: int = RANDOM_DRAWS,
    seed: int = VALIDATION_SEED,
) -> dict[str, Any]:
    """Re-place each trade on a random session at the same entry and exit minute.

    Each placebo trade keeps its notional and pays the same per-side cost rates; it enters
    and exits at the 1-minute opens. Returns the distribution of the summed net PnL.
    """

    if not trades:
        return {"n_draws": 0, "mean_net": None, "p_value": None}
    grid = _open_grid(bars_1m)
    rate = cost.fee_rate + cost.half_spread_rate + cost.slippage_rate
    rng = np.random.default_rng(seed)
    totals = np.zeros(n_draws)
    for t in trades:
        e, x = _minute_of(t["entry_ts"]), _minute_of(t["exit_ts"])
        x = min(max(x, e), grid.shape[1] - 1)
        ok = np.flatnonzero(np.isfinite(grid[:, e]) & np.isfinite(grid[:, x]))
        if len(ok) == 0:
            continue
        rows = rng.choice(ok, size=n_draws)
        notional = float(t["shares"]) * float(t["entry_px"])
        ret = grid[rows, x] / grid[rows, e] - 1.0
        totals += notional * ret - notional * rate * (2.0 + ret)
    out = {
        "n_draws": n_draws,
        "seed": seed,
        "mean_net": float(totals.mean()),
        "p05": float(np.quantile(totals, 0.05)),
        "p95": float(np.quantile(totals, 0.95)),
        "p_value": None,
    }
    if actual_net is not None:
        out["p_value"] = float((1 + np.sum(totals >= actual_net)) / (n_draws + 1))
    return out


def _minute_of(ts: Any) -> int:
    stamp = pd.Timestamp(ts)
    return int(stamp.hour * 60 + stamp.minute - OPEN_MINUTE)

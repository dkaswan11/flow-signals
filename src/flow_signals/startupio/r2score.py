"""Round-2 scoring: window statistics on pooled daily P&L, date-level CIs, effective trades,
equal-weight universe and exposure-matched random baselines, DSR at both trial counts."""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from flow_signals import preregister_startupio_r2 as R
from flow_signals.startupio import atoms, engine
from flow_signals.startupio.evaluate import boot_ci
from flow_signals.validation import deflated_sharpe, return_moments


def window(x: pd.Series, lo: str | None, hi: str | None) -> pd.Series:
    m = np.ones(len(x), dtype=bool)
    if lo:
        m &= x.index >= lo
    if hi:
        m &= x.index <= hi
    return x[m]


def stats(
    daily: pd.Series, trades: list[dict[str, Any]], lo: str | None, hi: str | None, ann: float
) -> dict[str, Any]:
    x = window(daily, lo, hi).to_numpy()
    tr = [
        t for t in trades if (not lo or t["entry_day"] >= lo) and (not hi or t["entry_day"] <= hi)
    ]
    pn = np.array([t["pnl"] for t in tr])
    ci = boot_ci(x) if len(x) > 10 else (float("nan"), float("nan"))
    eq = np.cumsum(x)
    sd = float(np.std(x, ddof=1)) if len(x) > 1 else 0.0
    return {
        "days": int(len(x)),
        "trades": int(len(pn)),
        "eff_trades": len({t["entry_day"] for t in tr}),
        "win_rate": round(float((pn > 0).mean()), 3) if len(pn) else None,
        "net_bp_per_trade": round(float(pn.mean()) * 1e4, 2) if len(pn) else None,
        "R_per_trade": round(float(np.mean([t["r"] for t in tr])), 3) if tr else None,
        "sharpe": round(float(np.mean(x) / sd * np.sqrt(ann)), 3) if sd > 0 else 0.0,
        "daily_mean_bp": round(float(np.mean(x)) * 1e4, 3) if len(x) else 0.0,
        "ci95_daily_bp": [round(ci[0] * 1e4, 3), round(ci[1] * 1e4, 3)],
        "max_dd": round(float((eq - np.maximum.accumulate(eq)).min()), 4) if len(x) else 0.0,
        "total": round(float(np.sum(x)), 4),
    }


def universe_bh(
    bars: dict[str, atoms.Bars], lo: str | None, hi: str | None, ann: float
) -> dict[str, Any]:
    parts = []
    for b in bars.values():
        c = pd.Series(b.c, index=b.day).groupby(level=0).last()
        parts.append(c.pct_change())
    x = window(pd.concat(parts, axis=1).mean(axis=1, skipna=True).dropna(), lo, hi).to_numpy()
    sd = float(np.std(x, ddof=1)) if len(x) > 1 else 0.0
    return {
        "daily_mean_bp": round(float(np.mean(x)) * 1e4, 3) if len(x) else 0.0,
        "sharpe": round(float(np.mean(x) / sd * np.sqrt(ann)), 3) if sd > 0 else 0.0,
        "total": round(float(np.sum(x)), 4),
    }


def random_baseline(
    bars: dict[str, atoms.Bars],
    trades: list[dict[str, Any]],
    side: int,
    lo: str | None,
    hi: str | None,
    costs: dict[str, engine.Costs],
    draws: int = 200,
    seed: int = 23,
) -> dict[str, Any]:
    """Same per-symbol trade count and holding lengths at random non-overlapping entries in the
    window; compares mean net per trade."""

    rng = np.random.default_rng(seed)
    real, sims = [], np.zeros(draws)
    count = 0
    for sym, b in bars.items():
        mine = [
            t
            for t in trades
            if t["symbol"] == sym
            and (not lo or t["entry_day"] >= lo)
            and (not hi or t["entry_day"] <= hi)
        ]
        if not mine:
            continue
        real += [t["pnl"] for t in mine]
        count += len(mine)
        i0 = int(np.searchsorted(b.day, lo)) if lo else 0
        i1 = int(np.searchsorted(b.day, hi, side="right")) - 1 if hi else b.n - 1
        lens = [max(1, int(t["bars"])) for t in mine]
        c = costs[sym]
        for d in range(draws):
            taken = np.zeros(b.n, dtype=bool)
            for L in rng.permutation(lens):
                for _ in range(50):
                    j = int(rng.integers(i0, max(i0 + 1, i1 - L)))
                    if j + L < b.n and not taken[j : j + L + 1].any():
                        taken[j : j + L + 1] = True
                        sims[d] += (
                            side * (b.o[j + L] / b.o[j] - 1.0)
                            - 2 * c.per_side
                            - L * c.borrow_per_bar
                        )
                        break
    if not count:
        return {
            "real_bp": None,
            "random_median_bp": None,
            "random_p90_bp": None,
            "beats_p90": False,
        }
    per = sims / count
    real_bp = float(np.mean(real))
    return {
        "real_bp": round(real_bp * 1e4, 2),
        "random_median_bp": round(float(np.median(per)) * 1e4, 2),
        "random_p90_bp": round(float(np.quantile(per, 0.9)) * 1e4, 2),
        "beats_p90": bool(real_bp > np.quantile(per, 0.9)),
    }


def dsr(daily: pd.Series, n_trials: int, var: float = 0.0) -> float:
    m = return_moments(daily.to_numpy())
    if not np.isfinite(m["sr"]):
        return 0.0
    return float(
        deflated_sharpe(
            m["sr"], n_trials, max(var, 1.0 / m["n"]), m["skew"], m["kurtosis"], int(m["n"])
        )
    )


def dsr_pair(daily: pd.Series, in_sample_informed: bool) -> dict[str, float]:
    tc = R.trial_count()
    cum = round(dsr(daily, tc["cumulative"]), 4)
    if in_sample_informed:
        return {"dsr_rule": cum, "dsr_cumulative": cum, "rule": "cumulative"}
    return {"dsr_rule": round(dsr(daily, tc["N2"]), 4), "dsr_cumulative": cum, "rule": "N2"}

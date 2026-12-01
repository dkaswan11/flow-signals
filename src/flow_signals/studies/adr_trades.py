"""Trade simulation and statistics for the ADR study (preregister_adr.TRADE, COSTS, GO)."""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

import numpy as np
import pandas as pd

from flow_signals.preregister import STARTING_EQUITY
from flow_signals.studies.kronos_keep import paired_edge
from flow_signals.validation import deflated_sharpe, return_moments


@dataclass(frozen=True)
class Bars:
    ts: np.ndarray  # epoch ms UTC, bar open
    open: np.ndarray
    high: np.ndarray
    low: np.ndarray
    close: np.ndarray
    day: np.ndarray  # day id; a change forces the time exit
    session: np.ndarray  # bool; out of session forces the time exit


def side_cost(cost: Mapping[str, float], slip_mult: float, slipped: bool) -> float:
    extra = float(cost["slippage"]) * slip_mult if slipped else 0.0
    return float(cost["fee"]) + float(cost["half_spread"]) + extra


def simulate(
    bars: Bars,
    signal: np.ndarray,
    target: np.ndarray,
    stop: np.ndarray,
    cost: Mapping[str, float],
    slip_mult: float = 1.0,
) -> list[dict[str, Any]]:
    """One position at a time. Signal at bar i -> enter at open[i+1]; stop first."""

    o, h, lo, d, sess = bars.open, bars.high, bars.low, bars.day, bars.session
    trades: list[dict[str, Any]] = []
    n = len(o)
    idx = np.flatnonzero(signal)
    busy_until = -1
    for i in idx:
        if i <= busy_until or i + 1 >= n:
            continue
        side = int(signal[i])
        tgt, stp = float(target[i]), float(stop[i])
        entry_px = float(o[i + 1])
        exit_px, reason, j = _walk(o, h, lo, d, sess, i, side, tgt, stp)
        busy_until = j
        gross = side * (exit_px - entry_px) / entry_px
        c_in = side_cost(cost, slip_mult, True)
        c_out = side_cost(cost, slip_mult, reason != "target") * exit_px / entry_px
        risk = abs(entry_px - stp) / entry_px
        trades.append(
            {
                "signal_bar": int(i),
                "exit_bar": int(j),
                "side": side,
                "entry_ts": int(bars.ts[i + 1]),
                "exit_ts": int(bars.ts[j]),
                "entry_px": entry_px,
                "exit_px": exit_px,
                "target": tgt,
                "stop": stp,
                "reason": reason,
                "gross_ret": gross,
                "net_ret": gross - c_in - c_out,
                "risk": risk,
            }
        )
    return trades


def _walk(o, h, lo, d, sess, i, side, tgt, stp) -> tuple[float, str, int]:
    n = len(o)
    day0 = d[i]
    for j in range(i + 1, n):
        if not sess[j] or d[j] != day0:
            return float(o[j]), "time", j
        if side == 1:
            if o[j] <= stp:
                return float(o[j]), "stop", j
            if lo[j] <= stp:
                return stp, "stop", j
            if o[j] >= tgt:
                return float(o[j]), "target", j
            if h[j] >= tgt:
                return tgt, "target", j
        else:
            if o[j] >= stp:
                return float(o[j]), "stop", j
            if h[j] >= stp:
                return stp, "stop", j
            if o[j] <= tgt:
                return float(o[j]), "target", j
            if lo[j] <= tgt:
                return tgt, "target", j
    return float(o[n - 1]), "end", n - 1


def daily_returns(trades: list[dict[str, Any]], start: str, end: str) -> pd.Series:
    """Net return per UTC calendar day (exit day), 0 on days with no exit."""

    days = pd.date_range(start, end, freq="D").strftime("%Y-%m-%d")
    out = pd.Series(0.0, index=days)
    if trades:
        ex = pd.to_datetime([t["exit_ts"] for t in trades], unit="ms", utc=True).strftime(
            "%Y-%m-%d"
        )
        s = pd.Series([t["net_ret"] for t in trades], index=ex).groupby(level=0).sum()
        out = out.add(s.reindex(days).fillna(0.0), fill_value=0.0)
    return out


def in_window(trades: list[dict[str, Any]], start: str, end: str) -> list[dict[str, Any]]:
    lo = pd.Timestamp(start, tz="UTC").value // 10**6
    hi = (pd.Timestamp(end, tz="UTC") + pd.Timedelta(days=1)).value // 10**6
    return [t for t in trades if lo <= t["exit_ts"] < hi]


def sharpe(r: np.ndarray, ann: float) -> float:
    sd = float(np.std(r, ddof=1)) if len(r) > 1 else 0.0
    return float(np.mean(r) / sd * math.sqrt(ann)) if sd > 0 else 0.0


def mean_ci(r: np.ndarray, block: int, reps: int, seed: int) -> tuple[float, float]:
    """95% circular block bootstrap CI of the mean daily return."""

    n = len(r)
    rng = np.random.default_rng(seed)
    nb = int(math.ceil(n / block))
    means = np.empty(reps)
    for k in range(reps):
        starts = rng.integers(0, n, nb)
        idx = (starts[:, None] + np.arange(block)[None, :]).ravel()[:n] % n
        means[k] = r[idx].mean()
    return float(np.quantile(means, 0.025)), float(np.quantile(means, 0.975))


def trade_stats(trades: list[dict[str, Any]]) -> dict[str, Any]:
    if not trades:
        return {"trades": 0}
    net = np.array([t["net_ret"] for t in trades])
    risk = np.array([t["risk"] for t in trades])
    r_mult = np.where(risk > 0, net / np.where(risk > 0, risk, 1.0), np.nan)
    wins, losses = net[net > 0].sum(), -net[net < 0].sum()
    reasons = pd.Series([t["reason"] for t in trades]).value_counts().to_dict()
    return {
        "trades": len(trades),
        "long": int(sum(t["side"] == 1 for t in trades)),
        "win_rate": round(float((net > 0).mean()), 4),
        "avg_net_bp": round(float(net.mean() * 1e4), 2),
        "avg_gross_bp": round(float(np.mean([t["gross_ret"] for t in trades]) * 1e4), 2),
        "avg_R": round(float(np.nanmean(r_mult)), 3),
        "median_risk_bp": round(float(np.median(risk) * 1e4), 1),
        "profit_factor": round(float(wins / losses), 3) if losses > 0 else None,
        "exits": {str(k): int(v) for k, v in reasons.items()},
    }


def series_stats(r: pd.Series, ann: float, go: Mapping[str, Any]) -> dict[str, Any]:
    x = r.to_numpy()
    equity = STARTING_EQUITY * (1 + np.cumsum(x))
    peak = np.maximum.accumulate(np.concatenate(([STARTING_EQUITY], equity)))[1:]
    lo, hi = mean_ci(x, int(go["block"]), int(go["reps"]), int(go["seed"]))
    return {
        "days": len(x),
        "total_ret": round(float(x.sum()), 4),
        "ann_ret": round(float(x.mean() * ann), 4),
        "sharpe": round(sharpe(x, ann), 3),
        "max_dd": round(float(np.max((peak - equity) / peak)), 4) if len(x) else 0.0,
        "mean_ci95_bp": [round(lo * 1e4, 3), round(hi * 1e4, 3)],
    }


def per_period_sharpe(r: pd.Series) -> float:
    x = r.to_numpy()
    sd = float(np.std(x, ddof=1))
    return float(x.mean() / sd) if sd > 0 else 0.0


def dsr(r: pd.Series, family_srs: list[float], n_trials: int) -> float | None:
    """Deflated Sharpe over the program-wide trial count. The trial-Sharpe variance is the
    ADR family's, floored at 1/n_obs (the sampling variance of a zero-Sharpe series)."""

    m = return_moments(r.to_numpy())
    if not np.isfinite(m["sr"]):
        return None
    srs = np.asarray([s for s in family_srs if np.isfinite(s)], dtype=float)
    var = max(float(srs.var(ddof=1)) if len(srs) > 1 else 0.0, 1.0 / m["n"])
    value = deflated_sharpe(m["sr"], n_trials, var, m["skew"], m["kurtosis"], int(m["n"]))
    return round(float(value), 4)


def edge(a: pd.Series, b: pd.Series, ann: float, go: Mapping[str, Any]) -> dict[str, Any]:
    return paired_edge(
        a.to_numpy(),
        b.to_numpy(),
        ann,
        {"block": go["block"], "reps": go["reps"], "ci_level": 0.95},
    )

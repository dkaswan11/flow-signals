"""Scope matrices and the frozen two-stage selection rule (preregistration section 8)."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

from flow_signals import preregister_startupio as P
from flow_signals.startupio import search


@dataclass
class ScopeMatrix:
    """Pooled (equal-weight across instruments) daily returns per spec, plus per-trade records."""

    specs: list[tuple]
    days: np.ndarray
    mat: np.ndarray
    per_symbol: dict[str, np.ndarray]
    trade_spec: np.ndarray
    trade_day: np.ndarray
    trade_pnl: np.ndarray
    trade_r: np.ndarray


def spec_key(spec: tuple) -> str:
    return json.dumps(spec, default=str)


def combine(paths: dict[str, list[Path]]) -> ScopeMatrix:
    """paths: symbol -> chunk files (same spec order across symbols after concatenation)."""

    per: dict[str, tuple[np.ndarray, np.ndarray, list[str], np.ndarray]] = {}
    for sym, files in paths.items():
        mats, trs, specs = [], [], []
        days = None
        for f in files:
            z = search.load_chunk(f)
            days = z["days"]
            base = len(specs)
            mats.append(z["mat"])
            t = z["trades"].copy()
            t[:, 0] += base
            trs.append(t)
            specs += list(z["specs"])
        per[sym] = (np.vstack(mats), days, specs, np.vstack(trs) if trs else np.zeros((0, 4)))
    all_days = np.unique(np.concatenate([v[1] for v in per.values()]))
    specs0 = per[next(iter(per))][2]
    pooled = np.zeros((len(specs0), len(all_days)))
    per_symbol = {}
    td, tdy, tp, tr = [], [], [], []
    for sym, (mat, days, specs, trades) in per.items():
        if specs != specs0:
            raise ValueError("spec order differs across symbols")
        idx = np.searchsorted(all_days, days)
        full = np.zeros((len(specs0), len(all_days)))
        full[:, idx] = mat
        per_symbol[sym] = full
        pooled += full / len(per)
        if len(trades):
            td.append(trades[:, 0].astype(int))
            tdy.append(idx[trades[:, 1].astype(int)])
            tp.append(trades[:, 2] / len(per))
            tr.append(trades[:, 3])
    return ScopeMatrix(
        [tuple(json.loads(s)) for s in specs0],
        all_days,
        pooled,
        per_symbol,
        np.concatenate(td) if td else np.zeros(0, int),
        np.concatenate(tdy) if tdy else np.zeros(0, int),
        np.concatenate(tp) if tp else np.zeros(0),
        np.concatenate(tr) if tr else np.zeros(0),
    )


def sharpe(x: np.ndarray, ann: float) -> float:
    if len(x) < 2:
        return 0.0
    sd = float(np.std(x, ddof=1))
    return float(np.mean(x) / sd * np.sqrt(ann)) if sd > 0 else 0.0


def day_mask(days: np.ndarray, lo: str | None, hi: str | None) -> np.ndarray:
    m = np.ones(len(days), dtype=bool)
    if lo:
        m &= days >= lo
    if hi:
        m &= days <= hi
    return m


def trade_counts(sm: ScopeMatrix, lo: str | None, hi: str | None) -> np.ndarray:
    m = day_mask(sm.days, lo, hi)[sm.trade_day] if len(sm.trade_day) else np.zeros(0, bool)
    return np.bincount(sm.trade_spec[m], minlength=len(sm.specs))


def window_sharpes(sm: ScopeMatrix, lo: str | None, hi: str | None, ann: float) -> np.ndarray:
    m = day_mask(sm.days, lo, hi)
    x = sm.mat[:, m]
    if x.shape[1] < 2:
        return np.zeros(len(sm.specs))
    sd = x.std(axis=1, ddof=1)
    mu = x.mean(axis=1)
    return np.where(sd > 0, mu / np.where(sd > 0, sd, 1.0) * np.sqrt(ann), 0.0)


def top_k_entries(
    sa: ScopeMatrix, hi: str | None, ann: float, lo: str | None = None
) -> list[tuple]:
    s = window_sharpes(sa, lo, hi, ann)
    n = trade_counts(sa, lo, hi)
    ok = np.flatnonzero(n >= P.STAGE_A_MIN_TRADES)
    order = ok[np.argsort(-s[ok], kind="stable")][: P.TOP_K]
    return [sa.specs[i][1] for i in order]


def pick(
    sa: ScopeMatrix, sb: ScopeMatrix, hi: str | None, ann: float, lo: str | None = None
) -> tuple[tuple | None, float]:
    """The two-stage pick in [lo, hi]: top-K Stage A entries, best Stage B variant; flat if <= 0."""

    entries = {spec_key(e) for e in top_k_entries(sa, hi, ann, lo)}
    s = window_sharpes(sb, lo, hi, ann)
    n = trade_counts(sb, lo, hi)
    cand = [
        i
        for i, sp in enumerate(sb.specs)
        if spec_key(sp[1]) in entries and n[i] >= P.KEEP["min_train_trades"]
    ]
    if not cand:
        return None, 0.0
    best = max(cand, key=lambda i: s[i])
    return (sb.specs[best], float(s[best])) if s[best] > 0 else (None, float(s[best]))


def index_of(sm: ScopeMatrix, spec: tuple) -> int:
    keys = sm.__dict__.get("_keys")
    if keys is None:
        keys = {spec_key(s): i for i, s in enumerate(sm.specs)}
        sm.__dict__["_keys"] = keys
    return keys[spec_key(spec)]


def has(sm: ScopeMatrix, spec: tuple) -> bool:
    index_of(sm, sm.specs[0])
    return spec_key(spec) in sm.__dict__["_keys"]


def trades_of(sm: ScopeMatrix, i: int) -> np.ndarray:
    """Row indices of spec i's trades (grouped once, then sliced)."""

    grp = sm.__dict__.get("_grp")
    if grp is None:
        order = np.argsort(sm.trade_spec, kind="stable")
        bounds = np.searchsorted(sm.trade_spec[order], np.arange(len(sm.specs) + 1))
        grp = (order, bounds)
        sm.__dict__["_grp"] = grp
    order, bounds = grp
    return order[bounds[i] : bounds[i + 1]]


def series(sm: ScopeMatrix, spec: tuple) -> pd.Series:
    return pd.Series(sm.mat[index_of(sm, spec)], index=sm.days)

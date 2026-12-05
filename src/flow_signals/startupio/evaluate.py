"""Out-of-sample evaluation for the frozen finalists (preregistration sections 8-9).

Everything here reads the discovery cache or re-simulates discovery bars, except `holdout_row`,
which is the one-shot holdout and is called only by the final step.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any

import numpy as np
import pandas as pd

from flow_signals import preregister_startupio as P
from flow_signals.startupio import engine, grid, search, select
from flow_signals.validation import deflated_sharpe, return_moments


@dataclass
class Row:
    name: str
    scope: str
    syms: tuple[str, ...]
    timeframe: str
    side: int
    spec: tuple | None
    picks: list[dict[str, Any]] = field(default_factory=list)
    out: dict[str, Any] = field(default_factory=dict)


def boot_ci(x: np.ndarray) -> tuple[float, float]:
    x = np.asarray(x, float)
    n, blk = len(x), P.BOOT["block_days"]
    if n < blk * 2:
        return float("nan"), float("nan")
    rng = np.random.default_rng(P.BOOT["seed"])
    k = math.ceil(n / blk)
    means = np.empty(P.BOOT["draws"])
    for i in range(P.BOOT["draws"]):
        starts = rng.integers(0, n, size=k)
        idx = (starts[:, None] + np.arange(blk)[None, :]) % n
        means[i] = x[idx.ravel()[:n]].mean()
    return float(np.percentile(means, 2.5)), float(np.percentile(means, 97.5))


def wf_key(scope_syms: tuple[str, ...], tf: str) -> str:
    return f"{grid.asset_of(scope_syms)}_{tf}"


def wf_range(syms: tuple[str, ...], tf: str) -> tuple[str, str]:
    key = wf_key(syms, tf)
    blocks = P.WALK_FORWARD.get(key)
    if not blocks:
        return "0000-00-00", str(P.SPLITS[key]["discovery_end"])
    return blocks[0][0], blocks[-1][1]


def trade_stats(
    sm: select.ScopeMatrix, spec: tuple, lo: str | None, hi: str | None, k: int
) -> tuple[int, float]:
    """(trades, mean net per trade) for `spec` with entries in [lo, hi]; pnl un-pooled by k syms."""

    rows = select.trades_of(sm, select.index_of(sm, spec))
    rows = rows[select.day_mask(sm.days, lo, hi)[sm.trade_day[rows]]]
    n = len(rows)
    return n, float(sm.trade_pnl[rows].sum() * k / n) if n else 0.0


def walk_forward_pick(scope: str, sa: select.ScopeMatrix, sb: select.ScopeMatrix) -> dict[str, Any]:
    tf, syms, _ = P.SCOPES[scope]
    ann = grid.ann_of(syms)
    segs, picks, n_tr, pnl = [], [], 0, 0.0
    for lo, hi in P.WALK_FORWARD[wf_key(syms, tf)]:
        train_hi = (pd.Timestamp(lo) - pd.Timedelta(days=1)).strftime("%Y-%m-%d")
        spec, tr_sr = select.pick(sa, sb, train_hi, ann)
        m = select.day_mask(sb.days, lo, hi)
        if spec is None:
            segs.append(np.zeros(int(m.sum())))
            picks.append({"block": [lo, hi], "pick": None, "train_sharpe": round(tr_sr, 3)})
            continue
        seg = select.series(sb, spec).to_numpy()[m]
        n, mean = trade_stats(sb, spec, lo, hi, len(syms))
        segs.append(seg)
        n_tr += n
        pnl += mean * n
        picks.append(
            {"block": [lo, hi], "pick": spec, "train_sharpe": round(tr_sr, 3), "trades": n}
        )
    return summarize(np.concatenate(segs), n_tr, pnl, ann) | {"picks": picks}


def fixed_oos(
    sm: select.ScopeMatrix, spec: tuple, syms: tuple[str, ...], tf: str
) -> dict[str, Any]:
    lo, hi = wf_range(syms, tf)
    x = select.series(sm, spec)
    seg = x[(x.index >= lo) & (x.index <= hi)].to_numpy()
    n, mean = trade_stats(sm, spec, lo, hi, len(syms))
    return summarize(seg, n, mean * n, grid.ann_of(syms))


def summarize(x: np.ndarray, n_trades: int, pnl_sum: float, ann: float) -> dict[str, Any]:
    ci = boot_ci(x)
    return {
        "sharpe": round(select.sharpe(x, ann), 3),
        "daily_mean_bp": round(float(np.mean(x)) * 1e4, 3) if len(x) else 0.0,
        "ci95_daily_bp": [round(ci[0] * 1e4, 3), round(ci[1] * 1e4, 3)],
        "trades": int(n_trades),
        "net_bp_per_trade": round(pnl_sum / n_trades * 1e4, 2) if n_trades else 0.0,
        "total": round(float(np.sum(x)), 4),
    }


def family_var(mats: list[np.ndarray]) -> float:
    m = np.vstack(mats)
    sd = m.std(axis=1, ddof=1)
    srs = np.where(sd > 0, m.mean(axis=1) / np.where(sd > 0, sd, 1.0), np.nan)
    return float(np.nanvar(srs, ddof=1))


def dsr(x: np.ndarray, n_trials: int, var: float) -> float:
    m = return_moments(x)
    if not np.isfinite(m["sr"]):
        return 0.0
    v = max(var, 1.0 / m["n"])
    return float(deflated_sharpe(m["sr"], n_trials, v, m["skew"], m["kurtosis"], int(m["n"])))


def best_of_n_null(
    mats: list[np.ndarray], counts: list[np.ndarray], real: float, ann: float
) -> dict[str, Any]:
    m = np.vstack([mm[c >= P.STAGE_A_MIN_TRADES] for mm, c in zip(mats, counts, strict=True)])
    rng = np.random.default_rng(17)
    best = np.empty(P.NULL_DRAWS)
    for i in range(P.NULL_DRAWS):
        s = rng.choice((-1.0, 1.0), size=m.shape[1])
        x = m * s
        sd = x.std(axis=1, ddof=1)
        sr = np.where(sd > 0, x.mean(axis=1) / np.where(sd > 0, sd, 1.0), 0.0) * np.sqrt(ann)
        best[i] = sr.max()
    p = (1 + int((best >= real).sum())) / (P.NULL_DRAWS + 1)
    return {
        "p": round(p, 4),
        "null_best_q50_q90_q99": [round(float(np.quantile(best, q)), 3) for q in (0.5, 0.9, 0.99)],
        "n_configs": int(m.shape[0]),
    }


def run_symbols(
    syms: tuple[str, ...], tf: str, side: int, spec: tuple, window: str = "disc", **kw: Any
) -> tuple[pd.Series, list[tuple[str, engine.Trade]]]:
    parts, trades = [], []
    for s in syms:
        w = search.discovery(s, tf) if window == "disc" else search.holdout(s, tf)
        d, tr = search.run_spec(w, side, spec, **kw)
        parts.append(pd.Series(d, index=w.days))
        trades += [(s, t) for t in tr]
    pooled = pd.concat(parts, axis=1).fillna(0.0).mean(axis=1).sort_index()
    return pooled, trades


def lag_test(row: Row) -> dict[str, Any]:
    lo, hi = wf_range(row.syms, row.timeframe)
    out = {}
    for k in P.LAG_K:
        x, trades = run_symbols(row.syms, row.timeframe, row.side, row.spec, delay=k)
        bars = {s: search.bars_for(s, row.timeframe) for s in row.syms}
        tr = [t for s, t in trades if lo <= bars[s].day[t.entry] <= hi]
        out[str(k)] = round(float(np.mean([t.pnl for t in tr])) * 1e4, 2) if tr else 0.0
    return out


def random_baseline(row: Row) -> dict[str, Any]:
    """Exposure-matched random entries and an SMA200 trend filter over the walk-forward period,
    using the finalist's own trades there (count and holding lengths per symbol)."""

    lo, hi = wf_range(row.syms, row.timeframe)
    _, trades = run_symbols(row.syms, row.timeframe, row.side, row.spec)
    rng = np.random.default_rng(23)
    real_total, totals, trend = 0.0, np.zeros(P.RANDOM_BASELINE_DRAWS), []
    for s in row.syms:
        b = search.bars_for(s, row.timeframe)
        mine = [t for sym, t in trades if sym == s and lo <= b.day[t.entry] <= hi]
        if not mine:
            continue
        real_total += sum(t.pnl for t in mine)
        lens = [max(1, t.exit - t.entry) for t in mine]
        i0 = int(np.searchsorted(b.day, lo))
        i1 = int(np.searchsorted(b.day, hi, side="right")) - 1
        cost = engine.costs_for(b, row.side)
        o = b.o
        for d in range(P.RANDOM_BASELINE_DRAWS):
            totals[d] += _random_total(rng, o, i0, i1, lens, row.side, cost)
        trend += _trend_trades(b, i0, i1, lens, row.side, cost)
    k = len(row.syms)
    return {
        "real_total": round(real_total / k, 4),
        "random_p90": round(float(np.quantile(totals / k, P.KEEP["random_baseline_pct"])), 4),
        "random_median": round(float(np.median(totals / k)), 4),
        "trend_bp_per_trade": round(float(np.mean(trend)) * 1e4, 2) if trend else 0.0,
    }


def _random_total(
    rng: np.random.Generator,
    o: np.ndarray,
    i0: int,
    i1: int,
    lens: list[int],
    side: int,
    cost: engine.Costs,
) -> float:
    total, taken = 0.0, np.zeros(len(o), dtype=bool)
    for L in rng.permutation(lens):
        for _ in range(50):
            j = int(rng.integers(i0, max(i0 + 1, i1 - L)))
            if not taken[j : j + L + 1].any() and j + L < len(o):
                taken[j : j + L + 1] = True
                total += (
                    side * (o[j + L] / o[j] - 1.0) - 2 * cost.per_side - L * cost.borrow_per_bar
                )
                break
    return total


def _trend_trades(
    b: Any, i0: int, i1: int, lens: list[int], side: int, cost: engine.Costs
) -> list[float]:
    sma = pd.Series(b.c).rolling(200).mean().to_numpy()
    ok = (b.c > sma) if side == 1 else (b.c < sma)
    out, j, k = [], i0, 0
    while j < i1:
        if ok[j] and j + 1 + lens[k % len(lens)] < len(b.o):
            L = lens[k % len(lens)]
            out.append(
                side * (b.o[j + 1 + L] / b.o[j + 1] - 1.0)
                - 2 * cost.per_side
                - L * cost.borrow_per_bar
            )
            j += L + 1
            k += 1
        else:
            j += 1
    return out


def shuffled_null(row: Row, real: float) -> float:
    """Per-config null: the same number of signals moved to random bars of the same realised-vol
    tercile, same exits; p of the pooled discovery Sharpe."""

    rng = np.random.default_rng(31)
    ann = grid.ann_of(row.syms)
    sims = np.zeros(P.NULL_DRAWS)
    per = []
    for s in row.syms:
        w = search.discovery(s, row.timeframe)
        b = w.bars
        sig = search.signal_for(b, row.spec)
        idx = np.flatnonzero(sig[w.start : w.end - 1]) + w.start
        rv = pd.Series(np.log(b.c)).diff().rolling(20).std().to_numpy()
        terc = np.digitize(rv, np.nanquantile(rv[w.start : w.end], [1 / 3, 2 / 3]))
        per.append((s, w, idx, terc))
    for d in range(P.NULL_DRAWS):
        parts = []
        for s, w, idx, terc in per:
            b = w.bars
            fake = np.zeros(b.n, dtype=bool)
            for i in idx:
                pool = np.flatnonzero(terc[w.start : w.end - 1] == terc[i]) + w.start
                fake[rng.choice(pool)] = True
            ex, mg = search.exit_for(row.spec)
            tr, pnl = engine.simulate(
                b, fake, row.side, ex, mg, engine.costs_for(b, row.side), 0, w.end
            )
            dd = pd.Series(pnl[w.start : w.end]).groupby(b.day[w.start : w.end]).sum()
            parts.append(dd.reindex(w.days).fillna(0.0))
        x = pd.concat(parts, axis=1).fillna(0.0).mean(axis=1).to_numpy()
        sims[d] = select.sharpe(x, ann)
    return round((1 + int((sims >= real).sum())) / (P.NULL_DRAWS + 1), 4)


def plateau(sb: select.ScopeMatrix, spec: tuple, k: int) -> float | None:
    v = spec[2]
    if v[0] != "exit" or v[1][0] != "bracket":
        return None
    m, r = float(v[1][1]), float(v[1][2])
    mi, ri = P.BRACKET_STOPS.index(m), P.BRACKET_R.index(r)
    vals = []
    for a in range(max(0, mi - 1), min(len(P.BRACKET_STOPS), mi + 2)):
        for c in range(max(0, ri - 1), min(len(P.BRACKET_R), ri + 2)):
            nb = (
                spec[0],
                spec[1],
                ("exit", ("bracket", P.BRACKET_STOPS[a], P.BRACKET_R[c], P.MAX_HOLD)),
            )
            vals.append(trade_stats(sb, nb, None, None, k)[1])
    _, chosen = trade_stats(sb, spec, None, None, k)
    return round(float(np.median(vals)) / chosen, 3) if chosen > 0 else 0.0


def regimes(x: pd.Series, syms: tuple[str, ...], tf: str) -> dict[str, Any]:
    years = x.groupby(x.index.str[:4]).sum().round(4).to_dict()
    b = search.bars_for(syms[0], tf)
    close = pd.Series(b.c, index=b.day).groupby(level=0).last()
    rv = np.log(close).diff().rolling(20).std().reindex(x.index)
    terc = pd.qcut(rv, 3, labels=("low", "mid", "high"))
    by_rv = x.groupby(terc, observed=True).mean().mul(1e4).round(3).to_dict()
    bear = {
        k: round(float(x[(x.index >= a) & (x.index <= z)].sum()), 4)
        for k, (a, z) in {
            "2000-02": ("2000-01-01", "2002-12-31"),
            "2008": ("2008-01-01", "2008-12-31"),
            "2020": ("2020-01-01", "2020-12-31"),
            "2022": ("2022-01-01", "2022-12-31"),
        }.items()
    }
    return {"by_year": years, "daily_bp_by_rv_tercile": by_rv, "bear_years": bear}


def holdout_row(row: Row) -> dict[str, Any]:
    """THE ONE-SHOT HOLDOUT. Call once per finalist, after every other number is written."""

    out = {}
    for label, kw in (("1x", {}), ("2x", {"cost_mult": 2.0}), ("us_retail", {"retail": True})):
        if label == "us_retail" and grid.asset_of(row.syms) != "cr":
            continue
        x, trades = run_symbols(row.syms, row.timeframe, row.side, row.spec, window="hold", **kw)
        pn = [t.pnl for _, t in trades]
        out[label] = {
            "trades": len(pn),
            "net_bp_per_trade": round(float(np.mean(pn)) * 1e4, 2) if pn else 0.0,
            "sharpe": round(select.sharpe(x.to_numpy(), grid.ann_of(row.syms)), 3),
            "win_rate": round(float(np.mean([p > 0 for p in pn])), 3) if pn else 0.0,
        }
    return out

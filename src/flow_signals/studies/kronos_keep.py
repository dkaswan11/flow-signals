"""Kronos keep-or-drop verdict (preregister.KRONOS_KEEP), decided out of sample.

The forecast span is cut into consecutive folds. On fold k the baseline with the best net
Sharpe on fold k-1 is the opponent, so the comparison never picks a baseline with
hindsight. Kronos is kept only if its pooled test-fold Sharpe edge clears min_edge and the
block-bootstrap lower bound (Bonferroni over symbols) is above zero.
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from flow_signals.costs import kraken_pro, us_equity
from flow_signals.preregister import KRONOS_KEEP, STARTING_EQUITY
from flow_signals.studies.kronos import CRYPTO, DATA, simulate_rule, symbol_frames

BASELINES = ("buy_hold", "ma20_sign", "last_return_sign")


def sharpe(x: np.ndarray, ann: float) -> float:
    sd = float(np.std(x, ddof=1)) if len(x) > 1 else 0.0
    return float(np.mean(x) / sd * math.sqrt(ann)) if sd > 0 else 0.0


def paired_edge(a: np.ndarray, b: np.ndarray, ann: float, rule: dict[str, Any]) -> dict:
    """Circular block bootstrap of Sharpe(a) - Sharpe(b) over the same days."""
    n, block = len(a), int(rule["block"])
    rng = np.random.default_rng(38)
    draws = []
    for _ in range(int(rule["reps"])):
        starts = rng.integers(0, n, size=math.ceil(n / block))
        idx = (starts[:, None] + np.arange(block)[None, :]).ravel()[:n] % n
        draws.append(sharpe(a[idx], ann) - sharpe(b[idx], ann))
    tail = (1.0 - float(rule["ci_level"])) / 2.0
    return {
        "point": sharpe(a, ann) - sharpe(b, ann),
        "ci_low": float(np.quantile(draws, tail)),
        "ci_high": float(np.quantile(draws, 1.0 - tail)),
    }


def _returns(frame: Any, name: str, cost: Any) -> pd.Series:
    """Daily net return by date. simulate() books only days with activity."""
    sim = simulate_rule(frame, name, cost)
    return pd.Series(sim.daily_net, index=sim.daily_dates, dtype=float) / float(STARTING_EQUITY)


def aligned(raw: dict[str, pd.Series]) -> dict[str, np.ndarray]:
    """Put every rule on one calendar (union of dates, 0 where a rule booked nothing)."""
    days = sorted(set().union(*(s.index for s in raw.values())))
    return {
        k: s.groupby(level=0).sum().reindex(days, fill_value=0.0).to_numpy() for k, s in raw.items()
    }


def symbol_verdict(frame: Any, symbol: str, rule: dict[str, Any]) -> dict[str, Any]:
    cost = (kraken_pro() if symbol in CRYPTO else us_equity(symbol)).at(rule["slippage"])
    ann = 365.0 if symbol in CRYPTO else 252.0
    series = aligned({name: _returns(frame, name, cost) for name in ("kronos", *BASELINES)})
    folds = np.array_split(np.arange(len(series["kronos"])), int(rule["n_folds"]))
    kron, opp, picks = [], [], []
    for prev, test in zip(folds[:-1], folds[1:], strict=True):
        best = max(BASELINES, key=lambda b: sharpe(series[b][prev], ann))
        picks.append(best)
        kron.append(series["kronos"][test])
        opp.append(series[best][test])
    a, b = np.concatenate(kron), np.concatenate(opp)
    edge = paired_edge(a, b, ann, rule)
    keep = edge["point"] >= float(rule["min_edge"]) and edge["ci_low"] > 0
    return {
        "symbol": symbol,
        "venue": cost.venue,
        "test_days": len(a),
        "opponents": picks,
        "kronos_sharpe": sharpe(a, ann),
        "opponent_sharpe": sharpe(b, ann),
        "edge": edge,
        "full_span_sharpe": {k: sharpe(v, ann) for k, v in series.items()},
        "keep": bool(keep),
    }


def run(root: Path | None = None) -> dict[str, Any]:
    rule = dict(KRONOS_KEEP)
    rows = [symbol_verdict(f, s, rule) for s, f in symbol_frames(root or DATA).items()]
    if not rows:
        return {"verdict": "NOT RUN", "reason": "no forecasts", "symbols": []}
    keep = any(r["keep"] for r in rows)
    return {"verdict": "KEEP" if keep else "DROP", "rule": rule, "symbols": rows}


def main() -> None:
    out = run()
    Path("reports").mkdir(exist_ok=True)
    Path("reports/kronos_keep.json").write_text(json.dumps(out, indent=2), encoding="utf-8")
    print(json.dumps({"verdict": out["verdict"]}))


if __name__ == "__main__":
    main()

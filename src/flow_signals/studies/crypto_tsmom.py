"""Weekly BTC/ETH time-series momentum vs 50/50 buy-and-hold (preregister_crypto_tsmom).

python -m flow_signals.studies.crypto_tsmom   ->  reports/crypto_tsmom.json
"""

from __future__ import annotations

import json
import math
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from flow_signals.preregister_crypto_tsmom import ASSETS, COSTS, GO, N_TRIALS, RULE, SPLITS
from flow_signals.studies.kronos_keep import paired_edge
from flow_signals.validation import deflated_sharpe, return_moments

DATA = Path("data/processed")
ANN = float(GO["ann"])
Target = Callable[[np.ndarray, int], np.ndarray]


def load(root: Path = DATA) -> tuple[pd.DataFrame, pd.Series]:
    raw = pd.read_parquet(root / "crypto_tsmom_1d.parquet")
    px = raw.pivot(index="date", columns="symbol", values="close")[list(ASSETS)].dropna()
    bills = pd.read_parquet(root / "tbill_13w.parquet").set_index("date")["rate"]
    rate = bills.reindex(px.index.union(bills.index)).ffill().reindex(px.index)
    return px, (rate.shift(1) / ANN).fillna(0.0)


def tsmom_target(px: np.ndarray, k: int) -> np.ndarray:
    lb = int(RULE["lookback_days"])
    return float(RULE["sleeve_weight"]) * (px[k] / px[k - lb] - 1.0 > 0)


def hold_target(px: np.ndarray, k: int) -> np.ndarray:
    return np.full(px.shape[1], float(RULE["sleeve_weight"]))


def sundays(index: pd.Index) -> list[int]:
    wd = pd.to_datetime(pd.Series(index)).dt.day_of_week.to_numpy()
    return [i for i in range(len(index) - 1) if wd[i] == 6]


def simulate(
    px_frame: pd.DataFrame, target: Target, cost: Mapping[str, float], start: str, end: str
) -> pd.Series:
    """Daily net returns; decide at Sunday's close, trade at Monday's close; cash earns 0."""

    px = px_frame.to_numpy(dtype=float)
    rets = np.vstack([np.zeros(px.shape[1]), px[1:] / px[:-1] - 1.0])
    dates = px_frame.index
    side = float(cost["fee"]) + float(cost["half_spread"]) + float(cost["slippage"])
    drag = float(cost["expense_per_year"]) / ANN
    lb = int(RULE["lookback_days"])
    exec_days = {k + 1: k for k in sundays(dates) if k >= lb and dates[k + 1] >= start}
    first = min(exec_days)
    last = int(np.searchsorted(np.asarray(dates), end, side="right")) - 1
    h = np.zeros(px.shape[1])
    out_r: list[float] = []
    out_d: list[str] = []
    for t in range(first, last + 1):
        if t > first:
            gross = float(h @ rets[t]) - drag * float(h.sum())
            h = h * (1.0 + rets[t]) / (1.0 + gross) if gross > -1 else h
            out_r.append(gross)
            out_d.append(dates[t])
        if t in exec_days:
            w = target(px, exec_days[t])
            fee = float(np.abs(w - h).sum()) * side
            h = w.astype(float).copy()
            if out_r:
                out_r[-1] -= fee
            else:
                out_r.append(-fee)
                out_d.append(dates[t])
    return pd.Series(out_r, index=out_d, dtype=float)


def window(r: pd.Series, lo: str, hi: str) -> pd.Series:
    return r[(r.index >= lo) & (r.index <= hi)]


def stats(r: pd.Series, cash: pd.Series) -> dict[str, Any]:
    if len(r) < 2:
        return {"days": len(r)}
    ex = r - cash.reindex(r.index).fillna(0.0)
    eq = (1 + r).cumprod()
    sd = float(ex.std(ddof=1))
    return {
        "days": len(r),
        "cagr": round(float(eq.iloc[-1] ** (ANN / len(r)) - 1), 4),
        "vol": round(float(r.std(ddof=1) * math.sqrt(ANN)), 4),
        "sharpe_excess": round(float(ex.mean() / sd * math.sqrt(ANN)), 3) if sd > 0 else None,
        "max_dd": round(float((1 - eq / eq.cummax()).max()), 4),
    }


def edge(a: pd.Series, b: pd.Series, cash: pd.Series, lo: str, hi: str) -> dict[str, float]:
    x, y = window(a, lo, hi), window(b, lo, hi)
    idx = x.index.intersection(y.index)
    c = cash.reindex(idx).fillna(0.0)
    rule = {"block": GO["block"], "reps": GO["reps"], "ci_level": 0.95}
    res = paired_edge((x.reindex(idx) - c).to_numpy(), (y.reindex(idx) - c).to_numpy(), ANN, rule)
    return {k: round(float(v), 3) for k, v in res.items()}


def dsr(ex: np.ndarray) -> float:
    m = return_moments(ex)
    return round(
        float(
            deflated_sharpe(m["sr"], N_TRIALS, 1.0 / m["n"], m["skew"], m["kurtosis"], int(m["n"]))
        ),
        4,
    )


def run(root: Path = DATA) -> dict[str, Any]:
    px, cash = load(root)
    lo, hi = SPLITS["context"][0], SPLITS["oos"][1]
    books = {
        f"{name}_{c}": simulate(px, f, COSTS[c], lo, hi)
        for name, f in (("tsmom", tsmom_target), ("hold", hold_target))
        for c in COSTS
    }
    out: dict[str, Any] = {"study": "crypto_tsmom", "n_trials": N_TRIALS, "books": {}}
    for name, r in books.items():
        out["books"][name] = {s: stats(window(r, a, b), cash) for s, (a, b) in SPLITS.items()}
        out["books"][name]["by_year"] = {
            str(y): stats(window(r, f"{y}-01-01", f"{y}-12-31"), cash)
            for y in range(2018, int(hi[:4]) + 1)
        }
    o_lo, o_hi = SPLITS["oos"]
    main = edge(books["tsmom_etf"], books["hold_etf"], cash, o_lo, o_hi)
    stress = edge(books["tsmom_coinbase"], books["hold_coinbase"], cash, o_lo, o_hi)
    halves = {
        h: edge(books["tsmom_etf"], books["hold_etf"], cash, *SPLITS[h])
        for h in ("half_1", "half_2")
    }
    t = window(books["tsmom_etf"], o_lo, o_hi)
    d = dsr((t - cash.reindex(t.index).fillna(0.0)).to_numpy())
    flips = int(
        (
            np.diff(
                [
                    tsmom_target(px.to_numpy(), k).sum()
                    for k in sundays(px.index)
                    if k >= int(RULE["lookback_days"])
                ]
            )
            != 0
        ).sum()
    )
    checks = {
        "edge": main["point"] >= GO["min_edge"],
        "ci_low_above_zero": main["ci_low"] > 0,
        "dsr": d >= GO["min_dsr"],
        "edge_positive_at_coinbase": stress["point"] > 0,
        "both_halves_positive": all(h["point"] > 0 for h in halves.values()),
    }
    out["go"] = {
        "edge": main,
        "edge_coinbase": stress,
        "halves": halves,
        "dsr": d,
        "weeks_with_position_change": flips,
        "checks": checks,
        "verdict": "GO" if all(checks.values()) else "NO-GO",
    }
    return out


def main() -> None:
    report = run()
    Path("reports").mkdir(exist_ok=True)
    Path("reports/crypto_tsmom.json").write_text(json.dumps(report, indent=1), encoding="utf-8")
    print(json.dumps(report["go"], indent=1))


if __name__ == "__main__":
    main()

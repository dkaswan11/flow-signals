"""Monthly multi-asset trend following (preregister_trend, docs/TREND.md).

    python -m flow_signals.studies.trend   ->  reports/trend.json

Daily simulation with drifting holdings. Targets are decided at each month-end close and
traded at the next day's close; costs are charged on the traded weight.
"""

from __future__ import annotations

import json
import math
from collections.abc import Callable
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from flow_signals.preregister_trend import COSTS, GO, N_TRIALS, SPLITS, TREND, UNIVERSE
from flow_signals.studies.kronos_keep import paired_edge
from flow_signals.validation import deflated_sharpe, return_moments

DATA = Path("data/processed")
ANN = 252.0
CRISES = {
    "gfc_2008_09_to_2009_03": ("2008-09-01", "2009-03-31"),
    "covid_2020_02_19_to_03_23": ("2020-02-19", "2020-03-23"),
    "rates_2022": ("2022-01-01", "2022-12-31"),
}


def load(root: Path = DATA) -> tuple[pd.DataFrame, pd.Series]:
    prices = pd.read_parquet(root / "trend_prices.parquet").set_index("date")[list(UNIVERSE)]
    prices = prices.dropna()  # common calendar once every ETF trades
    bills = pd.read_parquet(root / "tbill_13w.parquet").set_index("date")["rate"]
    rate = bills.reindex(prices.index.union(bills.index)).ffill().reindex(prices.index)
    cash = rate.shift(1) / ANN  # accrue yesterday's quoted rate over today
    return prices, cash.fillna(0.0)


def month_ends(index: pd.Index) -> list[int]:
    months = pd.Index([d[:7] for d in index])
    return [i for i in range(len(index) - 1) if months[i] != months[i + 1]]


def cost_rates(mult: float) -> np.ndarray:
    hs = COSTS["half_spread"]
    return np.array(
        [hs.get(s, hs["default"]) + COSTS["slippage"] * mult for s in UNIVERSE], dtype=float
    )


def trend_target(px: np.ndarray, rets: np.ndarray, cash: np.ndarray, k: int) -> np.ndarray:
    """Weights decided with data up to and including row k."""

    lb, vd = int(TREND["lookback_days"]), int(TREND["vol_days"])
    mom = px[k] / px[k - lb] - 1.0
    bill = float(np.prod(1.0 + cash[k - lb + 1 : k + 1]) - 1.0)
    vol = rets[k - vd + 1 : k + 1].std(axis=0, ddof=1)
    inv = 1.0 / vol
    return (inv / inv.sum()) * (mom > bill)


def invvol_target(px: np.ndarray, rets: np.ndarray, cash: np.ndarray, k: int) -> np.ndarray:
    vd = int(TREND["vol_days"])
    inv = 1.0 / rets[k - vd + 1 : k + 1].std(axis=0, ddof=1)
    return inv / inv.sum()


def fixed_target(weights: dict[str, float]) -> Callable[..., np.ndarray]:
    w = np.array([weights.get(s, 0.0) for s in UNIVERSE], dtype=float)

    def target(px: np.ndarray, rets: np.ndarray, cash: np.ndarray, k: int) -> np.ndarray:
        return w

    return target


def simulate(
    prices: pd.DataFrame,
    cash: pd.Series,
    target: Callable[..., np.ndarray],
    start: str,
    end: str,
    mult: float = 1.0,
    rebalance: bool = True,
) -> dict[str, Any]:
    """Daily net returns from the first execution on or after `start` through `end`."""

    px = prices.to_numpy(dtype=float)
    rets = np.vstack([np.full(px.shape[1], np.nan), px[1:] / px[:-1] - 1.0])
    cr = cash.to_numpy(dtype=float)
    dates = prices.index
    rates = cost_rates(mult)
    lb = int(TREND["lookback_days"])
    decisions = [k for k in month_ends(dates) if k >= lb and dates[k + 1] >= start]
    exec_days = {k + 1: k for k in decisions}
    first = decisions[0] + 1
    last = int(np.searchsorted(np.asarray(dates), end, side="right")) - 1
    h = np.zeros(px.shape[1])
    out_r, out_d, turnover, n_long = [], [], 0.0, []
    for t in range(first, last + 1):
        if t > first:  # returns accrue from the day after the first execution
            gross = float(h @ rets[t]) + (1.0 - h.sum()) * cr[t]
            h = h * (1.0 + rets[t]) / (1.0 + gross)
            out_r.append(gross)
            out_d.append(dates[t])
        if t in exec_days and (rebalance or t == first):
            w = target(px, rets, cr, exec_days[t])
            traded = np.abs(w - h)
            fee = float(traded @ rates)
            turnover += float(traded.sum())
            n_long.append(int((w > 0).sum()))
            h = w.copy()
            if out_r:
                out_r[-1] -= fee
            else:
                out_r.append(-fee)
                out_d.append(dates[t])
    r = pd.Series(out_r, index=out_d, dtype=float)
    years = max(len(r) / ANN, 1e-9)
    return {
        "returns": r,
        "turnover_per_year": turnover / years,
        "avg_assets_long": float(np.mean(n_long)) if n_long else 0.0,
    }


def stats(r: pd.Series, cash: pd.Series) -> dict[str, Any]:
    ex = r - cash.reindex(r.index).fillna(0.0)
    eq = (1.0 + r).cumprod()
    dd = float((1.0 - eq / eq.cummax()).max()) if len(eq) else 0.0
    years = len(r) / ANN
    sd = float(ex.std(ddof=1))
    return {
        "days": len(r),
        "cagr": round(float(eq.iloc[-1] ** (1 / years) - 1.0), 4) if len(r) else None,
        "vol": round(float(r.std(ddof=1) * math.sqrt(ANN)), 4),
        "sharpe_excess": round(float(ex.mean() / sd * math.sqrt(ANN)), 3) if sd > 0 else None,
        "max_dd": round(dd, 4),
    }


def window(r: pd.Series, lo: str, hi: str) -> pd.Series:
    return r[(r.index >= lo) & (r.index <= hi)]


def excess(r: pd.Series, cash: pd.Series) -> np.ndarray:
    return (r - cash.reindex(r.index).fillna(0.0)).to_numpy()


def dsr(ex: np.ndarray) -> float:
    m = return_moments(ex)
    var = 1.0 / m["n"]
    return round(
        float(deflated_sharpe(m["sr"], N_TRIALS, var, m["skew"], m["kurtosis"], int(m["n"]))), 4
    )


def run(root: Path = DATA) -> dict[str, Any]:
    prices, cash = load(root)
    lo_ctx = SPLITS["context"][0]
    hi = SPLITS["oos"][1]
    books = {
        "trend": trend_target,
        "static_ew": fixed_target({s: 1.0 / len(UNIVERSE) for s in UNIVERSE}),
        "static_invvol": invvol_target,
        "sixty_forty": fixed_target({"SPY": 0.6, "IEF": 0.4}),
    }
    sims = {k: simulate(prices, cash, f, lo_ctx, hi) for k, f in books.items()}
    sims["spy"] = simulate(prices, cash, fixed_target({"SPY": 1.0}), lo_ctx, hi, rebalance=False)
    sims["trend_2x"] = simulate(prices, cash, trend_target, lo_ctx, hi, mult=2.0)
    sims["static_ew_2x"] = simulate(prices, cash, books["static_ew"], lo_ctx, hi, mult=2.0)
    out: dict[str, Any] = {"study": "trend_monthly", "n_trials": N_TRIALS, "books": {}}
    for name, sim in sims.items():
        r = sim["returns"]
        out["books"][name] = {
            "turnover_per_year": round(sim["turnover_per_year"], 3),
            "avg_assets_long": round(sim["avg_assets_long"], 2),
            **{s: stats(window(r, a, b), cash) for s, (a, b) in SPLITS.items()},
            "by_year_oos": {
                str(y): stats(window(r, f"{y}-01-01", f"{y}-12-31"), cash)
                for y in range(2010, int(hi[:4]) + 1)
            },
            "crises": {
                c: round(float((1 + window(r, a, b)).prod() - 1), 4) for c, (a, b) in CRISES.items()
            },
        }
    out["go"] = verdict(sims, cash)
    return out


def edge(a: pd.Series, b: pd.Series, cash: pd.Series, lo: str, hi: str) -> dict[str, float]:
    x, y = window(a, lo, hi), window(b, lo, hi)
    idx = x.index.intersection(y.index)
    rule = {"block": GO["block"], "reps": GO["reps"], "ci_level": 0.95}
    res = paired_edge(excess(x.reindex(idx), cash), excess(y.reindex(idx), cash), ANN, rule)
    return {k: round(float(v), 3) for k, v in res.items()}


def verdict(sims: dict[str, Any], cash: pd.Series) -> dict[str, Any]:
    lo, hi = SPLITS["oos"]
    t, b = sims["trend"]["returns"], sims["static_ew"]["returns"]
    main = edge(t, b, cash, lo, hi)
    stress = edge(sims["trend_2x"]["returns"], sims["static_ew_2x"]["returns"], cash, lo, hi)
    halves = {h: edge(t, b, cash, *SPLITS[h]) for h in ("half_1", "half_2")}
    vs_spy = edge(t, sims["spy"]["returns"], cash, lo, hi)
    vs_6040 = edge(t, sims["sixty_forty"]["returns"], cash, lo, hi)
    d = dsr(excess(window(t, lo, hi), cash))
    checks = {
        "edge_vs_static_ew": main["point"] >= GO["min_edge"],
        "ci_low_above_zero": main["ci_low"] > 0,
        "dsr": d >= GO["min_dsr"],
        "edge_at_2x": stress["point"] >= GO["edge_at_2x"],
        "both_halves_positive": all(h["point"] > 0 for h in halves.values()),
    }
    return {
        "edge_vs_static_ew": main,
        "edge_at_2x": stress,
        "halves": halves,
        "edge_vs_spy": vs_spy,
        "edge_vs_sixty_forty": vs_6040,
        "dsr": d,
        "checks": checks,
        "verdict": "GO" if all(checks.values()) else "NO-GO",
    }


def main() -> None:
    report = run()
    Path("reports").mkdir(exist_ok=True)
    Path("reports/trend.json").write_text(json.dumps(report, indent=1), encoding="utf-8")
    print(json.dumps(report["go"], indent=1))


if __name__ == "__main__":
    main()

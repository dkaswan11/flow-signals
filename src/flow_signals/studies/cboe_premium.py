"""CBOE PutWrite / BuyWrite vs SPY (preregister_cboe, docs/CBOE_PREMIUM.md).

python -m flow_signals.studies.cboe_premium   ->  reports/cboe_premium.json
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from flow_signals.preregister_cboe import GO, INDICES, N_TRIALS, OVERLAY, SPLITS
from flow_signals.studies.kronos_keep import paired_edge
from flow_signals.validation import deflated_sharpe, return_moments

DATA = Path("data/processed")
ANN = float(OVERLAY["days_per_year"])
CRISES = {
    "gfc_2008_09_to_2009_03": ("2008-09-01", "2009-03-31"),
    "covid_2020_02_19_to_03_23": ("2020-02-19", "2020-03-23"),
    "rates_2022": ("2022-01-01", "2022-12-31"),
    "vol_spike_2018_02": ("2018-01-26", "2018-02-08"),
}


def bills(root: Path) -> pd.Series:
    """Treasury 13-week (2005+) where available, FRED DTB3 before that (context only)."""

    tsy = pd.read_parquet(root / "tbill_13w.parquet").set_index("date")["rate"]
    path = root / "tbill_dtb3.parquet"
    if path.exists():
        dtb3 = pd.read_parquet(path).set_index("date")["rate"]
        tsy = pd.concat([dtb3[dtb3.index < tsy.index[0]], tsy])
    return tsy.sort_index()


def panel(root: Path = DATA) -> pd.DataFrame:
    idx = pd.read_parquet(root / "cboe_premium.parquet").set_index("date")
    spy = pd.read_parquet(root / "trend_prices.parquet").set_index("date")["SPY"]
    frame = pd.concat([idx, spy.rename("SPY")], axis=1).sort_index()
    rate = bills(root)
    frame["rate"] = rate.reindex(frame.index.union(rate.index)).ffill().reindex(frame.index)
    return frame


def daily(frame: pd.DataFrame, col: str, drag: float) -> pd.DataFrame:
    """Returns over consecutive dates where both `col` and SPY exist."""

    part = frame[[col, "SPY", "rate"]].dropna(subset=[col, "SPY"])
    # The public PUT file has a few scattered pre-2007 rows; start at the first year that is
    # daily (>= 200 rows) so no multi-year gap is booked as one day's return.
    years = pd.Series([d[:4] for d in part.index], index=part.index)
    counts = years.map(years.value_counts())
    part = part[part.index >= counts[counts >= 200].index[0]]
    out = pd.DataFrame(index=part.index[1:])
    out["r"] = part[col].pct_change().iloc[1:] - drag / ANN
    out["spy"] = part["SPY"].pct_change().iloc[1:]
    out["cash"] = (part["rate"].shift(1) / ANN).iloc[1:].fillna(0.0)
    return out


def window(d: pd.DataFrame, lo: str, hi: str) -> pd.DataFrame:
    return d[(d.index >= lo) & (d.index <= hi)]


def stats(r: pd.Series, cash: pd.Series) -> dict[str, Any]:
    if len(r) < 2:
        return {"days": len(r)}
    ex = r - cash
    eq = (1 + r).cumprod()
    sd = float(ex.std(ddof=1))
    return {
        "days": len(r),
        "cagr": round(float(eq.iloc[-1] ** (ANN / len(r)) - 1), 4),
        "vol": round(float(r.std(ddof=1) * math.sqrt(ANN)), 4),
        "sharpe_excess": round(float(ex.mean() / sd * math.sqrt(ANN)), 3) if sd > 0 else None,
        "max_dd": round(float((1 - eq / eq.cummax()).max()), 4),
    }


def edge(d: pd.DataFrame, lo: str, hi: str) -> dict[str, float]:
    w = window(d, lo, hi)
    rule = {"block": GO["block"], "reps": GO["reps"], "ci_level": 0.95}
    res = paired_edge((w["r"] - w["cash"]).to_numpy(), (w["spy"] - w["cash"]).to_numpy(), ANN, rule)
    return {k: round(float(v), 3) for k, v in res.items()}


def dsr(ex: np.ndarray, family: list[float]) -> float:
    m = return_moments(ex)
    var = max(float(np.var(family, ddof=1)) if len(family) > 1 else 0.0, 1.0 / m["n"])
    return round(
        float(deflated_sharpe(m["sr"], N_TRIALS, var, m["skew"], m["kurtosis"], int(m["n"]))), 4
    )


def index_report(frame: pd.DataFrame, col: str) -> dict[str, Any]:
    base = daily(frame, col, float(OVERLAY["drag_per_year"]))
    stress = daily(frame, col, float(OVERLAY["stress_drag_per_year"]))
    gross = daily(frame, col, 0.0)
    out: dict[str, Any] = {"first": base.index[0], "last": base.index[-1]}
    for name, d in (("net_1pct", base), ("net_2pct", stress), ("gross", gross)):
        out[name] = {
            s: stats(window(d, a, b)["r"], window(d, a, b)["cash"]) for s, (a, b) in SPLITS.items()
        }
    out["spy"] = {
        s: stats(window(base, a, b)["spy"], window(base, a, b)["cash"])
        for s, (a, b) in SPLITS.items()
    }
    hi = SPLITS["oos"][1]
    out["by_year_oos"] = {
        str(y): {
            "index": stats(
                window(base, f"{y}-01-01", f"{y}-12-31")["r"],
                window(base, f"{y}-01-01", f"{y}-12-31")["cash"],
            ).get("cagr"),
            "spy": stats(
                window(base, f"{y}-01-01", f"{y}-12-31")["spy"],
                window(base, f"{y}-01-01", f"{y}-12-31")["cash"],
            ).get("cagr"),
        }
        for y in range(2008, int(hi[:4]) + 1)
    }
    out["crises"] = {
        c: {
            "index": round(float((1 + window(base, a, b)["r"]).prod() - 1), 4),
            "spy": round(float((1 + window(base, a, b)["spy"]).prod() - 1), 4),
        }
        for c, (a, b) in CRISES.items()
    }
    out["_base"], out["_stress"] = base, stress
    return out


def run(root: Path = DATA) -> dict[str, Any]:
    frame = panel(root)
    reports = {col: index_report(frame, col) for col in INDICES}
    lo, hi = SPLITS["oos"]
    family = []
    for rep in reports.values():
        w = window(rep["_base"], lo, hi)
        ex = (w["r"] - w["cash"]).to_numpy()
        family.append(float(ex.mean() / ex.std(ddof=1)))
    for col, rep in reports.items():
        base, stress = rep.pop("_base"), rep.pop("_stress")
        w = window(base, lo, hi)
        main = edge(base, lo, hi)
        st = edge(stress, lo, hi)
        halves = {h: edge(base, *SPLITS[h]) for h in ("half_1", "half_2")}
        d = dsr((w["r"] - w["cash"]).to_numpy(), family)
        checks = {
            "edge_vs_spy": main["point"] >= GO["min_edge"],
            "ci_low_above_zero": main["ci_low"] > 0,
            "dsr": d >= GO["min_dsr"],
            "edge_at_2pct_drag": st["point"] >= GO["edge_at_stress"],
            "both_halves_positive": all(h["point"] > 0 for h in halves.values()),
        }
        rep["go"] = {
            "edge_vs_spy": main,
            "edge_at_2pct_drag": st,
            "halves": halves,
            "dsr": d,
            "checks": checks,
            "verdict": "GO" if all(checks.values()) else "NO-GO",
        }
    return {"study": "cboe_premium", "n_trials": N_TRIALS, "indices": reports}


def main() -> None:
    report = run()
    Path("reports").mkdir(exist_ok=True)
    Path("reports/cboe_premium.json").write_text(
        json.dumps(report, indent=1, default=str), encoding="utf-8"
    )
    for col, rep in report["indices"].items():
        print(col, json.dumps(rep["go"], indent=1))


if __name__ == "__main__":
    main()

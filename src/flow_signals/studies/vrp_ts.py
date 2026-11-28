"""vrp_fly_ts: the frozen SPY iron-butterfly book with a VIX/VIX3M term-structure gate.

preregister.VRP_FLY_TS. Everything except the gate is studies/vrp.py unchanged: the same
entries, fills, settlement, holdout split, weekly series and costs. The gate trades when
the prior session's VIX close / VIX3M close < ts_max (contango).
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from flow_signals.metrics import block_bootstrap_ci
from flow_signals.preregister import VRP_FLY, VRP_FLY_TS, trial_count
from flow_signals.studies import vrp
from flow_signals.studies.kronos_keep import paired_edge
from flow_signals.validation import deflated_sharpe, return_moments

DATA = Path("data/processed")
RAW_VIX3M = Path("data/raw/cboe/VIX3M_History.csv")
GATES = ("all", "vix", "ts")
EDGE_RULE = {"block": 4, "reps": 2000, "ci_level": 0.95}  # as in studies/vrp.score
MAX_STALE_DAYS = 5


def vix3m_from_cboe(path: Path = RAW_VIX3M) -> pd.DataFrame:
    raw = pd.read_csv(path)
    dates = pd.to_datetime(raw["DATE"], format="%m/%d/%Y").dt.strftime("%Y-%m-%d")
    return pd.DataFrame({"date": dates, "vix3m": raw["CLOSE"].astype(float)})


def ts_ratio(vix: pd.DataFrame, vix3m: pd.DataFrame) -> pd.Series:
    """VIX / VIX3M close by date, only on dates both indexes printed."""
    both = vix.rename(columns={"close": "vix"})[["date", "vix"]].merge(vix3m, on="date")
    return (both.set_index("date")["vix"] / both.set_index("date")["vix3m"]).sort_index()


def prior_ratio(ratio: pd.Series, day: str) -> float:
    """The ratio at the last date strictly before `day`, NaN if older than 5 days."""
    before = ratio[ratio.index < day]
    if before.empty:
        return float("nan")
    gap = (pd.Timestamp(day) - pd.Timestamp(before.index[-1])).days
    return float(before.iloc[-1]) if gap <= MAX_STALE_DAYS else float("nan")


def add_ts_gate(book: pd.DataFrame, ratio: pd.Series, ts_max: float) -> pd.DataFrame:
    prior = book["entry"].map(lambda d: prior_ratio(ratio, str(d)))
    return book.assign(ts_prior=prior, gate_ts=np.isfinite(prior) & (prior < ts_max))


def _series(part: pd.DataFrame, weeks: pd.Index, m: int) -> dict[str, np.ndarray]:
    return {g: vrp.weekly(part[part[f"gate_{g}"]], f"pnl_{m}x", weeks) for g in GATES}


def score(part: pd.DataFrame) -> dict[str, Any]:
    weeks = vrp._weeks(part)
    cap = float(VRP_FLY["capital"])
    out: dict[str, Any] = {}
    for m in (1, 2):
        for g, pnl in _series(part, weeks, m).items():
            sel = part[part[f"gate_{g}"]]
            ci = block_bootstrap_ci(pnl, cap, vrp.WEEKS_PER_YEAR)
            out[f"{g}.{m}x"] = {
                "trades": len(sel),
                "net_pnl": round(float(pnl.sum()), 2),
                "sharpe": None if ci is None else round(ci["value"], 3),
                "ci": None if ci is None else [round(ci["ci_low"], 3), round(ci["ci_high"], 3)],
            }
    s = {g: v / cap for g, v in _series(part, weeks, 1).items()}
    out["ts_minus_all"] = paired_edge(s["ts"], s["all"], vrp.WEEKS_PER_YEAR, EDGE_RULE)
    out["ts_minus_vix"] = paired_edge(s["ts"], s["vix"], vrp.WEEKS_PER_YEAR, EDGE_RULE)
    out["_weekly"] = s
    out["_weeks"] = np.asarray(weeks)
    return out


def dsr_ts(hold: dict[str, Any], gex_weekly: np.ndarray) -> float:
    """DSR over all trials; var = max(variance of the VRP family's weekly Sharpes, 1/n)."""
    family = {**hold["_weekly"], "gex": gex_weekly}
    moments = {g: return_moments(v) for g, v in family.items()}
    n = moments["ts"]["n"]
    var = max(float(np.var([m["sr"] for m in moments.values()], ddof=1)), 1.0 / n)
    m = moments["ts"]
    return deflated_sharpe(m["sr"], trial_count(), var, m["skew"], m["kurtosis"], m["n"])


def halves(hold: dict[str, Any]) -> list[float]:
    s, n = hold["_weekly"], len(hold["_weeks"])
    cut = n // 2
    return [
        paired_edge(s["ts"][sl], s["all"][sl], vrp.WEEKS_PER_YEAR, EDGE_RULE)["point"]
        for sl in (slice(0, cut), slice(cut, n))
    ]


def verdict(hold: dict[str, Any], dsr: float, half_edges: list[float]) -> dict[str, Any]:
    cell = hold["ts.1x"]
    checks = {
        "sharpe>=0.5": cell["sharpe"] is not None and cell["sharpe"] >= VRP_FLY["min_sharpe"],
        "ci_low>0": cell["ci"] is not None and cell["ci"][0] > 0,
        "trades>=40": cell["trades"] >= VRP_FLY["min_trades"],
        "beats_all_by_0.3": hold["ts_minus_all"]["point"] >= VRP_FLY["min_gate_edge"],
        "dsr>=0.95": dsr >= VRP_FLY_TS["min_dsr"],
        "both_halves>0": all(h > 0 for h in half_edges),
    }
    return {"checks": checks, "verdict": "GO (candidate)" if all(checks.values()) else "NO-GO"}


def run(base: Path = DATA) -> dict[str, Any]:
    chains = vrp._load_chains(vrp.CHAINS)
    if chains is None:
        return {"status": "NOT RUN", "reason": "no VRP chains"}
    book = vrp.trades(base, chains, dict(VRP_FLY)).sort_values("entry").reset_index(drop=True)
    vix = pd.read_parquet(base / "vix_1d.parquet")
    ratio = ts_ratio(vix, pd.read_parquet(VRP_FLY_TS["vix3m_file"]))
    book = add_ts_gate(book, ratio, float(VRP_FLY_TS["ts_max"]))
    ins, hold_book = vrp.split(book, dict(VRP_FLY))
    hold = score(hold_book)
    gex = vrp.weekly(hold_book[hold_book["gate_gex"]], "pnl_1x", vrp._weeks(hold_book)) / float(
        VRP_FLY["capital"]
    )
    dsr = dsr_ts(hold, gex)
    half_edges = halves(hold)
    clean = {k: v for k, v in hold.items() if not k.startswith("_")}
    return {
        "status": "OK",
        "n_strategies_tried": trial_count(),
        "rule": dict(VRP_FLY_TS),
        "holdout_start": hold_book["entry"].iloc[0],
        "gate_on_share": {
            "holdout": round(float(hold_book["gate_ts"].mean()), 3),
            "in_sample": round(float(ins["gate_ts"].mean()), 3),
            "ts_and_vix_agree": round(float((book["gate_ts"] == book["gate_vix"]).mean()), 3),
        },
        "in_sample": {k: v for k, v in score(ins).items() if not k.startswith("_")},
        "holdout": clean,
        "dsr": round(dsr, 3),
        "edge_vs_all_by_half": [round(h, 3) for h in half_edges],
        **verdict(hold, dsr, half_edges),
    }


def main() -> None:
    out = run()
    Path("reports/vrp_ts.json").write_text(json.dumps(out, indent=2, default=float), "utf-8")
    print(json.dumps(out, indent=1, default=float))


if __name__ == "__main__":
    main()

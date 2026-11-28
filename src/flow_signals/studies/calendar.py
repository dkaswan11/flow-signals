"""Turn-of-the-month trial tom_1d (docs/CALENDAR.md, preregister.CALENDAR_TOM).

Long-flat, total-return close-to-close: the position earns the returns of trading days -1
(last of the month) and +1..+3 (first three of the next). Executed at closes (MOC) by
feeding total-return closes to backtest.simulate as the fill prices. Holdout = the
post-publication sample; earlier years are context only.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from flow_signals.backtest import simulate
from flow_signals.costs import us_equity
from flow_signals.metrics import block_bootstrap_ci
from flow_signals.preregister import CALENDAR_TOM, STARTING_EQUITY, trial_count
from flow_signals.risk import RiskLimits
from flow_signals.studies.kronos_keep import paired_edge, sharpe
from flow_signals.validation import deflated_sharpe, return_moments

DATA = Path("data/processed")
ANN = 252.0
HALF_SPLIT = "2018-01-01"


def tom_window(dates: pd.Series, before: int, after: int) -> np.ndarray:
    """True on the last `before` and first `after` trading days of each month.

    Only whole months count: the first month in the data may start mid-month and the last
    may be unfinished, so neither gets a fake month start or month-end.
    """
    d = pd.to_datetime(pd.Series(dates).reset_index(drop=True))
    month = d.dt.to_period("M")
    rank_from_start = d.groupby(month).cumcount() + 1
    rank_from_end = d[::-1].groupby(month[::-1]).cumcount()[::-1] + 1
    complete = month < month.iloc[-1]
    head = (rank_from_start <= after) & (month > month.iloc[0])
    tail = (rank_from_end <= before) & complete
    return (head | tail).to_numpy()


def target_for(window: np.ndarray) -> np.ndarray:
    """simulate() holds target[i-1] over px[i] -> px[i+1], i.e. day i+1's close-to-close
    return. To hold exactly the window days, target[j] = window[j + 2]."""
    out = np.zeros(len(window))
    out[:-2] = window[2:].astype(float)
    return out


def tr_closes(frame: pd.DataFrame) -> np.ndarray:
    """Total-return close: the close scaled by that day's dividend factor (tr_open/open)."""
    return (frame["close"] * frame["tr_open"] / frame["open"]).to_numpy(float)


def run_sim(px: np.ndarray, dates: np.ndarray, target: np.ndarray, cost: Any) -> Any:
    risk = RiskLimits(starting_equity=STARTING_EQUITY)
    return simulate(px, dates, target, cost, risk, long_flat=True)


def _sharpe(r: np.ndarray) -> float:
    return sharpe(np.asarray(r, float), ANN)


def _cell(sim: Any) -> dict[str, Any]:
    r = np.asarray(sim.daily_net, float) / STARTING_EQUITY
    ci = block_bootstrap_ci(np.asarray(sim.daily_net, float), STARTING_EQUITY, ANN)
    return {
        "trades": sim.n_trades,
        "net_pnl": round(sim.net_pnl, 2),
        "costs": round(sim.fees + sim.spread_cost + sim.slippage_cost, 2),
        "sharpe": round(_sharpe(r), 3),
        "ci": None if ci is None else [round(ci["ci_low"], 3), round(ci["ci_high"], 3)],
    }


def symbol_study(frame: pd.DataFrame, rule: dict[str, Any]) -> dict[str, Any]:
    """All cells for one symbol. Window and target are built on the full series first."""
    frame = frame.sort_values("date").reset_index(drop=True)
    dates = frame["date"].to_numpy()
    px = tr_closes(frame)
    window = tom_window(frame["date"], int(rule["days_before"]), int(rule["days_after"]))
    target = target_for(window)
    start = int(np.searchsorted(dates, rule["holdout_start"]))
    out: dict[str, Any] = {"holdout": [str(dates[start]), str(dates[-1])]}
    series: dict[str, np.ndarray] = {}
    for label, sl in (("context", slice(0, start)), ("holdout", slice(start, None))):
        for slip in ("1x", "2x"):
            cost = us_equity(str(frame["symbol"].iloc[0])).at(slip)
            tom = run_sim(px[sl], dates[sl], target[sl], cost)
            bh = run_sim(px[sl], dates[sl], np.ones(len(px[sl])), cost)
            out[f"{label}.{slip}"] = {"tom": _cell(tom), "buy_hold": _cell(bh)}
            if label == "holdout":
                # Same calendar for both (buy-and-hold books one extra day: its final exit).
                raw = {"tom": tom, "bh": bh}
                days = sorted(set(tom.daily_dates) | set(bh.daily_dates))
                for k, sim in raw.items():
                    r = pd.Series(sim.daily_net, index=sim.daily_dates, dtype=float)
                    r = r.reindex(days, fill_value=0.0) / STARTING_EQUITY
                    series[f"{k}.{slip}"] = r.to_numpy()
                series["days"] = np.asarray(days)
    # Diagnostic: mean daily return inside vs outside the window, holdout, no costs.
    ret = np.concatenate((px[1:] / px[:-1] - 1.0, [np.nan]))[start:]  # day i -> i+1
    inside = np.concatenate((window[1:], [False]))[start:]
    ok = np.isfinite(ret)
    out["diagnostic"] = {
        "exposure": round(float(np.mean(window[start:])), 3),
        "mean_bp_in_window": round(float(np.mean(ret[ok & inside])) * 1e4, 2),
        "mean_bp_outside": round(float(np.mean(ret[ok & ~inside])) * 1e4, 2),
    }
    out["_series"] = series
    return out


def verdict(study: dict[str, Any], dsr: float, rule: dict[str, Any]) -> dict[str, Any]:
    s = study["_series"]
    edge_rule = {k: rule[k] for k in ("block", "reps", "ci_level")}
    paired = paired_edge(s["tom.1x"], s["bh.1x"], ANN, edge_rule)
    h1 = s["days"] < HALF_SPLIT
    halves = [_sharpe(s["tom.1x"][m]) - _sharpe(s["bh.1x"][m]) for m in (h1, ~h1)]
    edge_2x = _sharpe(s["tom.2x"]) - _sharpe(s["bh.2x"])
    checks = {
        "edge_1x>=min": paired["point"] >= float(rule["min_edge_vs_bh"]),
        "paired_ci_low>0": paired["ci_low"] > 0,
        "dsr>=min": dsr >= float(rule["min_dsr"]),
        "beats_bh_at_2x": edge_2x >= 0,
        "both_halves>0": all(h > 0 for h in halves),
    }
    return {
        "edge_vs_bh_1x": {k: round(v, 3) for k, v in paired.items()},
        "edge_vs_bh_2x": round(edge_2x, 3),
        "edge_by_half": {"2009-2017": round(halves[0], 3), "2018-": round(halves[1], 3)},
        "dsr": round(dsr, 3),
        "checks": checks,
        "verdict": "GO (candidate)" if all(checks.values()) else "NO-GO",
    }


def family_dsr(studies: dict[str, dict[str, Any]]) -> dict[str, float]:
    """DSR over all trials; var = max(variance of the family's Sharpes, 1/n) per period."""
    moments = {k: return_moments(v["_series"]["tom.1x"]) for k, v in studies.items()}
    n = min(m["n"] for m in moments.values())
    var = max(float(np.var([m["sr"] for m in moments.values()], ddof=1)), 1.0 / n)
    return {
        k: deflated_sharpe(m["sr"], trial_count(), var, m["skew"], m["kurtosis"], m["n"])
        for k, m in moments.items()
    }


def run(base: Path = DATA) -> dict[str, Any]:
    bars = pd.read_parquet(base / "us_equity_1d.parquet")
    studies = {
        sym: symbol_study(bars[bars["symbol"] == sym], CALENDAR_TOM)
        for sym in CALENDAR_TOM["symbols"]
    }
    dsr = family_dsr(studies)
    out: dict[str, Any] = {"n_strategies_tried": trial_count(), "rule": dict(CALENDAR_TOM)}
    for sym, st in studies.items():
        out[f"tom_1d.{sym}"] = {
            **{k: v for k, v in st.items() if k != "_series"},
            **verdict(st, dsr[sym], CALENDAR_TOM),
        }
    return out


def main() -> None:
    out = run()
    path = Path("reports/calendar.json")
    path.write_text(json.dumps(out, indent=2, default=list), encoding="utf-8")
    print(json.dumps(out, indent=1, default=list))


if __name__ == "__main__":
    main()

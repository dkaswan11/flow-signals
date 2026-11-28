"""carry_1d: delta-neutral crypto funding carry (preregister.CARRY, docs/CARRY.md).

Long spot + short USD-M perp on fixed notional, or flat. The decision at the close of day
d uses funding settled through day d only; the position then earns day d+1's funding and
basis move. Costs are charged on both legs at every entry and exit.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from flow_signals.metrics import block_bootstrap_ci
from flow_signals.preregister import CARRY, trial_count
from flow_signals.studies.kronos_keep import sharpe
from flow_signals.validation import deflated_sharpe, return_moments

DATA = Path("data/processed/carry_1d.parquet")
ANN = 365.0


def signal(funding: np.ndarray, lookback: int) -> np.ndarray:
    """1 after the trailing mean turns > 0, 0 after it turns < 0 (holds on exactly 0).

    signal[d] is decided at the close of day d from funding[d - lookback + 1 .. d].
    """
    mean = pd.Series(funding).rolling(lookback, min_periods=lookback).mean().to_numpy()
    out = np.zeros(len(funding))
    state = 0.0
    for i, m in enumerate(mean):
        if np.isfinite(m):
            state = 1.0 if m > 0 else (0.0 if m < 0 else state)
        out[i] = state
    return out


def leg_cost(rule: dict[str, Any], slip_mult: float) -> float:
    """Cost of one entry or one exit of both legs, as a fraction of notional."""
    per_side = float(rule["half_spread"]) + float(rule["slippage_1x"]) * slip_mult
    return float(rule["spot_fee"]) + float(rule["perp_fee"]) + 2 * per_side


def daily_returns(frame: pd.DataFrame, held: np.ndarray, cost: float) -> np.ndarray:
    """Return on notional per day. held[d] is the position over day d."""
    spot = frame["spot_close"].to_numpy(float)
    perp = frame["perp_close"].to_numpy(float)
    r_spot = np.concatenate(([0.0], spot[1:] / spot[:-1] - 1.0))
    r_perp = np.concatenate(([0.0], perp[1:] / perp[:-1] - 1.0))
    carry = held * (frame["funding"].to_numpy(float) + r_spot - r_perp)
    switches = np.abs(np.diff(np.concatenate(([0.0], held, [0.0]))))
    costs = switches[:-1] * cost
    costs[-1] += switches[-1] * cost  # flatten after the last day
    return carry - costs


def held_from_signal(sig: np.ndarray) -> np.ndarray:
    """The decision at the close of d sets the position over d+1."""
    return np.concatenate(([0.0], sig[:-1]))


def _cell(r: np.ndarray, held: np.ndarray) -> dict[str, Any]:
    ci = block_bootstrap_ci(r, 1.0, ANN)
    return {
        "sharpe": round(sharpe(r, ANN), 3),
        "ci": None if ci is None else [round(ci["ci_low"], 3), round(ci["ci_high"], 3)],
        "ann_return": round(float(np.mean(r)) * ANN, 4),
        "exposure": round(float(np.mean(held)), 3),
        "entries": int(np.sum(np.diff(np.concatenate(([0.0], held))) > 0)),
    }


def symbol_study(frame: pd.DataFrame, rule: dict[str, Any]) -> dict[str, Any]:
    frame = frame.sort_values("date").reset_index(drop=True)
    dates = frame["date"].to_numpy()
    held = held_from_signal(signal(frame["funding"].to_numpy(float), int(rule["lookback_days"])))
    always = np.ones(len(frame))
    always[0] = 0.0
    start = int(np.searchsorted(dates, rule["holdout_start"]))
    out: dict[str, Any] = {"holdout": [str(dates[start]), str(dates[-1])]}
    series: dict[str, np.ndarray] = {}
    for label, sl in (("context", slice(0, start)), ("holdout", slice(start, None))):
        for slip, mult in (("1x", 1.0), ("2x", 2.0)):
            cost = leg_cost(rule, mult)
            # The holdout starts flat: a position carried in from context pays its entry.
            part = frame.iloc[sl].reset_index(drop=True)
            r = daily_returns(part, held[sl], cost)
            out[f"{label}.{slip}"] = {
                "carry": _cell(r, held[sl]),
                "always_on": _cell(daily_returns(part, always[sl], cost), always[sl]),
            }
            if label == "holdout":
                series[slip] = r
    series["days"] = dates[start:]
    out["funding_ann_holdout"] = round(float(frame["funding"].iloc[start:].mean()) * ANN, 4)
    out["_series"] = series
    return out


def verdict(study: dict[str, Any], dsr: float, rule: dict[str, Any]) -> dict[str, Any]:
    s = study["_series"]
    days = s["days"]
    lo, hi = pd.Timestamp(days[0]), pd.Timestamp(days[-1])
    cut = (lo + (hi - lo) / 2).strftime("%Y-%m-%d")
    first = days < cut
    halves = [sharpe(s["1x"][m], ANN) for m in (first, ~first)]
    cell = study["holdout.1x"]["carry"]
    checks = {
        "sharpe>=1.0": cell["sharpe"] >= float(rule["min_sharpe"]),
        "ci_low>0": cell["ci"] is not None and cell["ci"][0] > 0,
        "dsr>=0.95": dsr >= float(rule["min_dsr"]),
        "sharpe_2x>0": study["holdout.2x"]["carry"]["sharpe"] > 0,
        "both_halves>0": all(h > 0 for h in halves),
    }
    return {
        "sharpe_by_half": {f"<{cut}": round(halves[0], 3), f">={cut}": round(halves[1], 3)},
        "dsr": round(dsr, 3),
        "checks": checks,
        "verdict": "GO (candidate)" if all(checks.values()) else "NO-GO",
    }


def family_dsr(studies: dict[str, dict[str, Any]]) -> dict[str, float]:
    moments = {k: return_moments(v["_series"]["1x"]) for k, v in studies.items()}
    n = min(m["n"] for m in moments.values())
    var = max(float(np.var([m["sr"] for m in moments.values()], ddof=1)), 1.0 / n)
    return {
        k: deflated_sharpe(m["sr"], trial_count(), var, m["skew"], m["kurtosis"], m["n"])
        for k, m in moments.items()
    }


def run(path: Path = DATA) -> dict[str, Any]:
    data = pd.read_parquet(path)
    studies = {s: symbol_study(data[data["symbol"] == s], CARRY) for s in CARRY["symbols"]}
    dsr = family_dsr(studies)
    out: dict[str, Any] = {"n_strategies_tried": trial_count(), "rule": dict(CARRY)}
    for s, st in studies.items():
        out[f"carry_1d.{s}"] = {
            **{k: v for k, v in st.items() if k != "_series"},
            **verdict(st, dsr[s], CARRY),
        }
    return out


def main() -> None:
    out = run()
    Path("reports/carry.json").write_text(json.dumps(out, indent=2, default=list), "utf-8")
    print(json.dumps(out, indent=1, default=list))


if __name__ == "__main__":
    main()

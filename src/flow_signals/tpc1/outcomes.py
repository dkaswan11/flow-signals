"""Forward returns and simulated R for every setup (taken or not) under the exact TPC-1 exits.

Entry at the t+1 open. 1R = 2 x ATR14(t) per share; stop = entry - 1R; target = entry + 1.5R.
Each later session, in order: a gap through the stop or target fills at that open; otherwise an
intraday stop fills at the stop and a target at the target (stop first if both print the same
day, the conservative read). A close above SMA5 exits at the next open; the 7th session exits
at its close. Costs: cost_bp per side on entry and exit, expressed in R.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import pandas as pd

from flow_signals.tpc1.rules import RULES, cost_bp

FWD_DAYS = (1, 3, 5, 10)
OUTCOME_COLS = (
    "setup_id",
    "date",
    "symbol",
    "grade",
    "entry_date",
    "entry_px",
    "stop",
    "target",
    "fwd_ret_1d",
    "fwd_ret_3d",
    "fwd_ret_5d",
    "fwd_ret_10d",
    "sim_exit_date",
    "sim_exit_px",
    "sim_exit_reason",
    "sim_R",
    "sim_R_net",
    "MFE_R",
    "MAE_R",
)


@dataclass(frozen=True)
class SimExit:
    day_index: int
    price: float
    reason: str


def simulate_exit(path: pd.DataFrame, entry: float, risk: float) -> SimExit | None:
    """`path` rows are sessions t+1.. with open/high/low/close/sma5. None until resolved."""

    stop, target = entry - risk, entry + RULES["target_r"] * risk
    exit_next_open = False
    for i, (_, b) in enumerate(path.iterrows()):
        o, h, lo, c = (float(b[k]) for k in ("open", "high", "low", "close"))
        if i > 0:
            if exit_next_open:
                return SimExit(i, o, "sma5")
            if o <= stop:
                return SimExit(i, o, "stop_gap")
            if o >= target:
                return SimExit(i, o, "target_gap")
        if lo <= stop:
            return SimExit(i, stop, "stop")
        if h >= target:
            return SimExit(i, target, "target")
        sma5 = b.get("sma5")
        if sma5 is not None and pd.notna(sma5) and c > float(sma5):
            exit_next_open = True
        if i + 1 >= RULES["time_stop"]:
            return SimExit(i, c, "time")
    return None


def outcome(setup: dict[str, Any], feats: pd.DataFrame) -> dict[str, Any] | None:
    """The outcomes.csv row once the sim exit and the 10-day forward return both exist."""

    after = feats[feats["date"] > setup["date"]].reset_index(drop=True)
    atr = float(setup["atr14"] or 0.0)
    if after.empty or atr <= 0:
        return None
    entry = float(after["open"].iloc[0])
    risk = RULES["stop_atr"] * atr
    sim = simulate_exit(after, entry, risk)
    if sim is None or len(after) < max(FWD_DAYS):
        return None
    held = after.iloc[: sim.day_index + 1]
    r = (sim.price - entry) / risk
    cost = 2 * cost_bp(setup["symbol"]) / 1e4 * entry / risk
    row = {
        "setup_id": setup["setup_id"],
        "date": setup["date"],
        "symbol": setup["symbol"],
        "grade": setup["grade"],
        "entry_date": after["date"].iloc[0],
        "entry_px": round(entry, 4),
        "stop": round(entry - risk, 4),
        "target": round(entry + RULES["target_r"] * risk, 4),
        "sim_exit_date": after["date"].iloc[sim.day_index],
        "sim_exit_px": round(sim.price, 4),
        "sim_exit_reason": sim.reason,
        "sim_R": round(r, 4),
        "sim_R_net": round(r - cost, 4),
        "MFE_R": round((float(held["high"].max()) - entry) / risk, 4),
        "MAE_R": round((float(held["low"].min()) - entry) / risk, 4),
    }
    for k in FWD_DAYS:
        row[f"fwd_ret_{k}d"] = round(float(after["close"].iloc[k - 1]) / entry - 1.0, 6)
    return row

"""Forward paper ledger for vrp_fly_vix (preregister.VRP_PAPER). No broker, no orders.

Pure logic lives here so it can be tested offline; scripts/paper_vrp.py does the fetching.
Each ledger row is one weekly entry with its four legs (JSON), the prior-session VIX
percentile and gate, and, once expiry has passed, the settle price and P&L at 0x/1x/2x.
"""

from __future__ import annotations

import json
import math
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

import numpy as np
import pandas as pd

from flow_signals.calendar import is_trading_day
from flow_signals.preregister import VRP_FLY, VRP_PAPER
from flow_signals.signals.gex import trailing_percentile
from flow_signals.studies.vrp import Fly, Leg, build_fly, settle_price

COLUMNS = (
    "entry",
    "expiry",
    "spot",
    "vix_pct_prior",
    "gate_vix",
    "credit_1x",
    "legs",
    "settle",
    "pnl_0x",
    "pnl_1x",
    "pnl_2x",
)


def chain_rows(payload: dict[str, Any]) -> pd.DataFrame:
    """Yahoo options payload -> the DoltHub column layout used by vrp.build_fly."""
    rows = []
    for block in payload["optionChain"]["result"][0]["options"]:
        for side, label in (("calls", "Call"), ("puts", "Put")):
            for item in block.get(side, []):
                bid, ask = item.get("bid"), item.get("ask")
                if bid is None or ask is None:
                    continue
                expiry = datetime.fromtimestamp(int(item["expiration"]), UTC).strftime("%Y-%m-%d")
                rows.append(
                    {
                        "expiration": expiry,
                        "strike": float(item["strike"]),
                        "call_put": label,
                        "bid": float(bid),
                        "ask": float(ask),
                    }
                )
    return pd.DataFrame(rows, columns=["expiration", "strike", "call_put", "bid", "ask"])


def pick_fly(day: str, spot: float, chain: pd.DataFrame) -> Fly | None:
    """The frozen fly on the expiry nearest target_dte within dte_range."""
    lo, hi = VRP_PAPER["dte_range"]
    rule = {**VRP_FLY, "min_dte": lo, "max_dte": hi}
    target = int(VRP_PAPER["target_dte"])

    def dte(expiry: str) -> int:
        return (pd.Timestamp(expiry) - pd.Timestamp(day)).days

    candidates = [e for e in chain["expiration"].unique() if lo <= dte(e) <= hi]
    for expiry in sorted(candidates, key=lambda e: (abs(dte(e) - target), e)):
        fly = build_fly(day, spot, chain[chain["expiration"] == expiry], rule)
        if fly is not None:
            return fly
    return None


def prior_vix_pct(vix: pd.Series, day: str) -> float:
    """Trailing percentile of VIX at the last session strictly before `day`."""
    window = int(VRP_PAPER["vix_window"])
    pct = pd.Series(trailing_percentile(vix.to_numpy(dtype=float), window), index=vix.index)
    before = pct[pct.index < day]
    return float(before.iloc[-1]) if len(before) else float("nan")


def entry_row(day: str, spot: float, chain: pd.DataFrame, vix: pd.Series) -> dict[str, Any] | None:
    fly = pick_fly(day, spot, chain)
    if fly is None:
        return None
    pct = prior_vix_pct(vix, day)
    legs = [
        {"strike": g.strike, "cp": g.call_put, "side": g.side, "bid": g.bid, "ask": g.ask}
        for g in fly.legs
    ]
    return {
        "entry": day,
        "expiry": fly.expiry,
        "spot": spot,
        "vix_pct_prior": pct,
        "gate_vix": bool(np.isfinite(pct) and pct <= VRP_FLY["vix_pct_max"]),
        "credit_1x": fly.credit(1.0),
        "legs": json.dumps(legs),
        "settle": None,
        "pnl_0x": None,
        "pnl_1x": None,
        "pnl_2x": None,
    }


def settle(ledger: pd.DataFrame, closes: pd.Series) -> pd.DataFrame:
    """Fill settle and P&L for rows whose expiry has a close on record. Returns a copy."""
    out = ledger.copy()
    for i, row in out.iterrows():
        if pd.notna(row["settle"]):
            continue
        price = settle_price(closes, str(row["expiry"]))
        if price is None:
            continue
        legs = tuple(
            Leg(g["strike"], g["cp"], int(g["side"]), g["bid"], g["ask"])
            for g in json.loads(row["legs"])
        )
        fly = Fly(str(row["entry"]), str(row["expiry"]), float(row["spot"]), legs)
        out.at[i, "settle"] = price
        for m in (0, 1, 2):
            out.at[i, f"pnl_{m}x"] = fly.pnl(price, float(m), VRP_FLY)
    return out


def first_session_of_week(day: str) -> bool:
    """True if `day` is an NYSE session and no earlier day of its ISO week was one."""
    ts = pd.Timestamp(day)
    monday = ts - pd.Timedelta(days=ts.day_of_week)
    earlier = pd.date_range(monday, ts - pd.Timedelta(days=1), freq="D").strftime("%Y-%m-%d")
    return is_trading_day(day) and not any(is_trading_day(d) for d in earlier)


AFTER_CLOSE_MINUTES = 16 * 60 + 15


def due_reason(now: datetime, ledger: pd.DataFrame, spy_last_date: str) -> str | None:
    """None if an entry should be logged now; otherwise why not (for the log)."""
    today = now.strftime("%Y-%m-%d")
    if not first_session_of_week(today):
        return "not the first NYSE session of the week"
    if now.hour * 60 + now.minute < AFTER_CLOSE_MINUTES:
        return "before 16:15 ET"
    if today in set(ledger["entry"].astype(str)):
        return "already logged"
    if spy_last_date != today:
        return f"DUE BUT SKIPPED: SPY's last daily bar is {spy_last_date}, not {today}"
    return None


def run_once(
    now: datetime,
    ledger: pd.DataFrame,
    spy: pd.Series,
    get_vix: Callable[[], pd.Series],
    get_chain: Callable[[], pd.DataFrame],
) -> tuple[pd.DataFrame, list[str]]:
    """One scheduled run: maybe log this week's entry, then settle. Returns a new ledger."""
    today = now.strftime("%Y-%m-%d")
    notes: list[str] = []
    reason = due_reason(now, ledger, str(spy.index[-1]))
    out = ledger
    if reason is None:
        row = entry_row(today, float(spy.iloc[-1]), get_chain(), get_vix())
        if row is None:
            notes.append(
                f"DUE BUT SKIPPED: no valid fly for {today} (quotes missing or no expiry in range)"
            )
        else:
            notes.append(json.dumps({"logged": today, **row}, default=str))
            out = pd.concat([ledger, pd.DataFrame([row])], ignore_index=True)
    else:
        notes.append(f"no entry: {reason}")
    return settle(out, spy), notes


def verdict(ledger: pd.DataFrame) -> dict[str, Any]:
    """Frozen forward verdict on settled gated trades (one-sided 95% t lower bound).

    Caveat (code review, 2026-11-28): weekly entries with 14-day holds overlap, so trades
    are serially correlated and this iid t bound is optimistic, i.e. easier to pass than
    the backtest's block-bootstrap bar. The rule stays as frozen; read a KEEP with that
    in mind.
    """
    done = ledger[ledger["gate_vix"].astype(bool) & ledger["pnl_1x"].notna()]
    pnl = done["pnl_1x"].astype(float).to_numpy()
    n = len(pnl)
    if n < int(VRP_PAPER["min_trades"]):
        return {"status": "COLLECTING", "settled_gated_trades": n}
    mean, sd = float(pnl.mean()), float(pnl.std(ddof=1))
    lower = mean - 1.645 * sd / math.sqrt(n)
    return {
        "status": "KEEP" if mean > 0 and lower > 0 else "DROP",
        "settled_gated_trades": n,
        "mean_pnl_1x": mean,
        "lower_95": lower,
    }

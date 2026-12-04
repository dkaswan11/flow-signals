"""VPS-1 v1.1 early-close rules (first that applies) and daily greek P&L attribution.

Order: the 15:30 ET day-before-expiry close, then +50% of credit, 2x credit, short-put delta
<= -0.35, SPY prior close < short strike + 0.5 x ATR14, VIX/VIX3M >= 1.05 or VIX up 30% since
entry, GEX < 0 with the spread at a loss. Rules whose inputs are missing are not judged (an
unmarkable spread is only judged on the time exit).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime

from flow_signals.vps1.gates import V11, Market
from flow_signals.vps1.rules import exit_reason


@dataclass(frozen=True)
class OpenSpread:
    credit: float
    expiry: date
    short_strike: float
    entry_vix: float | None


def early_close(
    pos: OpenSpread,
    cost_mid: float | None,
    short_delta: float | None,
    market: Market | None,
    now: datetime,
) -> str | None:
    base = exit_reason(pos.credit, cost_mid, now, pos.expiry)
    if base is not None:
        return base
    if short_delta is not None and short_delta <= V11["close_short_delta"]:
        return "short_delta_le_-0.35"
    if market is None:
        return None
    if (
        market.prior_close is not None
        and market.atr14 is not None
        and market.prior_close < pos.short_strike + V11["close_atr_buffer"] * market.atr14
    ):
        return "spy_close_below_short_plus_half_atr"
    ratio = market.vix_ratio
    if ratio is not None and ratio >= V11["close_vix_ratio"]:
        return "vix_ratio_ge_1.05"
    if (
        market.vix is not None
        and pos.entry_vix
        and market.vix >= pos.entry_vix * (1.0 + V11["close_vix_jump"])
    ):
        return "vix_up_30pct_since_entry"
    if market.gex is not None and market.gex < 0 and cost_mid is not None and cost_mid > pos.credit:
        return "gex_negative_at_loss"
    return None


@dataclass(frozen=True)
class Snap:
    spot: float
    value: float  # spread value (cost to close) per share
    delta: float  # position delta in shares for the spread (short put + long put), per contract
    gamma: float  # shares per $1
    theta: float  # $ per day for the position
    vega: float  # $ per vol point for the position
    iv: float  # short-put IV (decimal)


def attribution(prev: Snap, cur: Snap, days: float, qty: int = 1) -> dict[str, float]:
    """Greek P&L of a short spread between two snapshots, in $; residual = actual - explained."""

    ds = cur.spot - prev.spot
    actual = -(cur.value - prev.value) * 100.0 * qty
    parts = {
        "delta": prev.delta * ds,
        "gamma": 0.5 * prev.gamma * ds * ds,
        "theta": prev.theta * days,
        "vega": prev.vega * (cur.iv - prev.iv) * 100.0,
    }
    parts = {k: round(v, 4) for k, v in parts.items()}
    parts["actual"] = round(actual, 4)
    parts["residual"] = round(actual - sum(v for k, v in parts.items() if k != "actual"), 4)
    return parts

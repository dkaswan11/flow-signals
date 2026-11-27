"""Retail fee schedules and the half-spread model.

Taker fees are the base (lowest volume) tier. Fills in the vector backtest are
marketable, so maker rates are recorded but not used. Citations are in docs/COSTS.md.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Literal

SlipLabel = Literal["0x", "1x", "2x"]

# Coinbase Advanced US spot entry tier, effective 2026-09-16.
# https://www.coinbase.com/blog/were-lowering-fees-for-many-active-traders-on-coinbase-advanced
COINBASE_US_TAKER = 0.0090
COINBASE_US_MAKER = 0.0050

# Kraken Pro spot tier 1 ($0+ 30-day volume), page retrieved 2026-11-27.
# https://www.kraken.com/pro/fees
KRAKEN_PRO_TAKER = 0.0080
KRAKEN_PRO_MAKER = 0.0040


@dataclass(frozen=True)
class CostSchedule:
    venue: str
    fee_rate: float
    half_spread_rate: float
    slippage_rate_1x: float
    commission: float = 0.0
    fee_role: str = "taker"
    notes: str = ""

    def at(self, slip: SlipLabel) -> CostSchedule:
        mult = _slip_multiplier(slip)
        return replace(self, slippage_rate_1x=self.slippage_rate_1x * mult)

    @property
    def slippage_rate(self) -> float:
        return self.slippage_rate_1x


def _slip_multiplier(slip: SlipLabel) -> float:
    if slip == "0x":
        return 0.0
    if slip == "1x":
        return 1.0
    if slip == "2x":
        return 2.0
    raise AssertionError(slip)


def coinbase_advanced_us(
    half_spread_rate: float = 0.0001, slippage_1x: float = 0.0001
) -> CostSchedule:
    return CostSchedule(
        venue="coinbase_advanced_us",
        fee_rate=COINBASE_US_TAKER,
        half_spread_rate=half_spread_rate,
        slippage_rate_1x=slippage_1x,
        fee_role="taker",
        notes="US spot entry tier taker 90 bps, maker 50 bps unused, effective 2026-09-16.",
    )


def kraken_pro(half_spread_rate: float = 0.0001, slippage_1x: float = 0.0001) -> CostSchedule:
    return CostSchedule(
        venue="kraken_pro",
        fee_rate=KRAKEN_PRO_TAKER,
        half_spread_rate=half_spread_rate,
        slippage_rate_1x=slippage_1x,
        fee_role="taker",
        notes="Kraken Pro spot tier 1 taker 80 bps, maker 40 bps unused, retrieved 2026-11-27.",
    )


def us_equity(symbol: str, slippage_1x: float = 0.0001) -> CostSchedule:
    liquid = symbol in {"SPY", "QQQ"}
    half_spread = 0.0001 if liquid else 0.0002
    return CostSchedule(
        venue="us_equity_retail",
        fee_rate=0.0,
        half_spread_rate=half_spread,
        slippage_rate_1x=slippage_1x,
        commission=0.0,
        fee_role="commission_free",
        notes=(
            "Zero commission. Half-spread assumption is 1 bp for SPY/QQQ and 2 bp "
            "for single names, charged versus the bar open treated as mid."
        ),
    )


def option_from_quote(bid: float, ask: float) -> float:
    """Half-spread as a fraction of mid. Full round trip equals the bid-ask width."""

    if bid <= 0 or ask <= 0 or ask < bid:
        return float("nan")
    mid = 0.5 * (bid + ask)
    if mid <= 0:
        return float("nan")
    return (ask - bid) / (2.0 * mid)

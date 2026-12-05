"""Combined paper book: one Alpaca paper account, two $5,000 sleeves (TPC-1 shares, VPS-1 spreads).

Caps checked before any new entry in either sleeve (v1.1 note, "Combined risk budget"):
open risk <= $500; beta-weighted delta <= $10,000 SPY-equivalent; a SPY -5% overnight gap
(single names at their beta, VPS-1 at full max loss) loses <= $600; combined day -2% ($200) ->
no new entries next session; drawdown -10% ($1,000) -> halt both. On a beta-delta breach new
TPC-1 entries are blocked first. TPC-1 index ETFs count toward VPS-1's +12-share delta cap.
Joint regime switch: iv_stress or gex_neg -> VPS-1 entries off and TPC-1 at 0.5x size.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from flow_signals.tpc1.rules import GROUPS
from flow_signals.vps1.gates import V11

BOOK = {
    "equity": 10_000.0,
    "open_risk_max": 500.0,
    "beta_delta_max": 10_000.0,
    "gap": 0.05,
    "gap_loss_max": 600.0,
    "day_loss_max": 200.0,
    "dd_halt": 1_000.0,
}


@dataclass(frozen=True)
class Position:
    sleeve: str
    symbol: str
    risk: float
    beta_delta: float
    gap_loss: float
    spy_dollars: float = 0.0


@dataclass(frozen=True)
class Book:
    positions: tuple[Position, ...] = field(default=())
    equity: float = BOOK["equity"]
    peak: float = BOOK["equity"]
    day_pnl: float = 0.0

    def totals(self) -> dict[str, float]:
        return {
            "open_risk": sum(p.risk for p in self.positions),
            "beta_delta": sum(p.beta_delta for p in self.positions),
            "gap_loss": sum(p.gap_loss for p in self.positions),
        }

    @property
    def drawdown(self) -> float:
        return max(0.0, self.peak - self.equity)


def tpc_position(
    symbol: str, shares: float, entry: float, stop: float, price: float, beta: float | None
) -> Position:
    b = 1.0 if beta is None else beta
    notional = shares * price
    index = symbol in GROUPS["index"]
    return Position(
        "TPC1",
        symbol,
        risk=max(0.0, shares * (entry - stop)),
        beta_delta=notional * b,
        gap_loss=max(0.0, notional * b * BOOK["gap"]),
        spy_dollars=0.0 if not index else notional * b,
    )


def vps_position(max_loss: float, delta_shares: float, spy: float) -> Position:
    return Position(
        "VPS1",
        "SPY",
        risk=max_loss,
        beta_delta=delta_shares * spy,
        gap_loss=max_loss,
        spy_dollars=delta_shares * spy,
    )


def regime_switch(iv_stress: bool | None, gex_neg: bool | None) -> tuple[bool, float]:
    """(VPS-1 entries allowed, TPC-1 size multiplier). Unknown inputs count as not calm."""

    stressed = iv_stress is not False or gex_neg is not False
    return (not stressed, 0.5 if stressed else 1.0)


def session_block(book: Book) -> str | None:
    if book.drawdown >= BOOK["dd_halt"]:
        return f"combined drawdown ${book.drawdown:,.0f} >= $1,000: halt both, review with David"
    if book.day_pnl <= -BOOK["day_loss_max"]:
        return f"combined day P&L ${book.day_pnl:,.0f} <= -$200: no new entries this session"
    return None


def breaches(book: Book, new: Position) -> list[str]:
    """Why `new` may not be added (empty = allowed)."""

    out = []
    block = session_block(book)
    if block:
        out.append(block)
    t = book.totals()
    if t["open_risk"] + new.risk > BOOK["open_risk_max"]:
        out.append(f"open risk ${t['open_risk'] + new.risk:,.0f} > $500")
    if t["beta_delta"] + new.beta_delta > BOOK["beta_delta_max"]:
        out.append(f"beta-delta ${t['beta_delta'] + new.beta_delta:,.0f} > $10,000")
    if t["gap_loss"] + new.gap_loss > BOOK["gap_loss_max"]:
        out.append(f"-5% gap stress -${t['gap_loss'] + new.gap_loss:,.0f} > $600")
    return out


def vps_delta_breach(book: Book, new: Position, spy: float) -> str | None:
    """VPS-1 net delta incl. TPC-1 index ETFs (SPY-equivalent shares) against the +12 cap."""

    shares = (sum(p.spy_dollars for p in book.positions) + new.spy_dollars) / spy
    cap = float(V11["net_delta_max_shares"])
    if shares > cap:
        return f"VPS-1 delta incl. TPC-1 index ETFs {shares:+.1f} SPY sh > +{cap:.0f}"
    return None

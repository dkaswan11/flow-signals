"""Paper execution. The default broker is local. Alpaca is a blocked adapter."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal, Protocol

from flow_signals.blocked import ALPACA_PAPER
from flow_signals.contracts import Quote
from flow_signals.costs import CostSchedule
from flow_signals.risk import RiskLimits

Side = Literal["buy", "sell"]


class BlockedBrokerError(RuntimeError):
    """Raised when an adapter needs an account this run will not open."""


@dataclass(frozen=True)
class Order:
    symbol: str
    side: Side
    qty: float
    decision_ts: str


@dataclass(frozen=True)
class Fill:
    symbol: str
    side: Side
    qty: float
    price: float
    fee: float
    spread_cost: float
    slippage_cost: float
    ts: str


class Broker(Protocol):
    def submit(self, order: Order) -> Fill: ...

    def position(self, symbol: str) -> float: ...


@dataclass
class _SymbolState:
    qty: float = 0.0
    day: str = ""
    day_pnl: float = 0.0


class LocalPaperBroker:
    """Fills at the far side of a supplied quote, then adds slippage and the fee.

    Quotes are injected by the caller. This object never opens a socket.
    """

    def __init__(
        self,
        quotes: dict[str, Quote],
        cost: CostSchedule,
        risk: RiskLimits,
    ) -> None:
        self.quotes = quotes
        self.cost = cost
        self.risk = risk
        self.cash = risk.starting_equity
        self._state: dict[str, _SymbolState] = {}
        self.killed = risk.kill_switch

    def position(self, symbol: str) -> float:
        return self._state.get(symbol, _SymbolState()).qty

    def kill(self) -> None:
        self.killed = True

    def submit(self, order: Order) -> Fill:
        if self.killed:
            raise BlockedBrokerError("kill switch is on")
        if order.qty <= 0:
            raise ValueError("qty must be positive")
        quote = self.quotes[order.symbol]
        if quote.ask < quote.bid or quote.bid <= 0:
            raise ValueError("quote is not a two-sided book")
        state = self._state.setdefault(order.symbol, _SymbolState())
        day = quote.ts[:10]
        if state.day != day:
            state.day = day
            state.day_pnl = 0.0
        if state.day_pnl <= -self.risk.daily_loss_dollars:
            raise BlockedBrokerError("daily loss limit")

        slip = self.cost.slippage_rate
        if order.side == "buy":
            raw = quote.ask
            price = raw * (1.0 + slip)
            next_qty = state.qty + order.qty
        elif order.side == "sell":
            raw = quote.bid
            price = raw * (1.0 - slip)
            next_qty = state.qty - order.qty
        else:
            raise AssertionError(order.side)

        mid = quote.mid
        notional = abs(next_qty) * mid
        if notional > self.risk.max_position * self.risk.starting_equity + 1e-6:
            raise BlockedBrokerError("max position")

        trade_notional = order.qty * price
        fee = trade_notional * self.cost.fee_rate + self.cost.commission
        spread_cost = abs(raw - mid) * order.qty
        slippage_cost = abs(price - raw) * order.qty
        if order.side == "buy":
            if trade_notional + fee > self.cash + 1e-6:
                raise BlockedBrokerError("insufficient cash")
            self.cash -= trade_notional + fee
            state.day_pnl -= fee + spread_cost + slippage_cost
        else:
            self.cash += trade_notional - fee
            state.day_pnl += (price - mid) * order.qty - fee
        state.qty = next_qty
        return Fill(
            symbol=order.symbol,
            side=order.side,
            qty=order.qty,
            price=price,
            fee=fee,
            spread_cost=spread_cost,
            slippage_cost=slippage_cost,
            ts=quote.ts,
        )


class AlpacaPaperBroker:
    """Placeholder. Constructing it is allowed; submitting is not."""

    def __init__(self) -> None:
        self._reason = ALPACA_PAPER

    def position(self, symbol: str) -> float:
        raise BlockedBrokerError(self._reason)

    def submit(self, order: Order) -> Fill:
        raise BlockedBrokerError(self._reason)

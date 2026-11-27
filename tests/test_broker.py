import re

import pytest

from flow_signals.blocked import ALPACA_PAPER
from flow_signals.broker import AlpacaPaperBroker, BlockedBrokerError, LocalPaperBroker, Order
from flow_signals.contracts import Quote
from flow_signals.costs import CostSchedule
from flow_signals.risk import RiskLimits


def _broker(**kwargs: float) -> LocalPaperBroker:
    quote = Quote(symbol="SPY", ts="2026-11-27T15:00:00+00:00", bid=99.0, ask=101.0)
    cost = CostSchedule(
        venue="local_paper", fee_rate=0.0, half_spread_rate=0.0, slippage_rate_1x=0.0
    )
    return LocalPaperBroker({"SPY": quote}, cost, RiskLimits(**kwargs))


def test_buy_lifts_the_ask_and_sell_hits_the_bid() -> None:
    broker = _broker()
    bought = broker.submit(Order("SPY", "buy", 10, "2026-11-27T14:59:00+00:00"))
    assert bought.price == 101.0
    assert bought.spread_cost == 10.0
    sold = broker.submit(Order("SPY", "sell", 10, "2026-11-27T14:59:00+00:00"))
    assert sold.price == 99.0
    assert broker.position("SPY") == 0


def test_max_position_and_kill_switch() -> None:
    broker = _broker()
    broker.submit(Order("SPY", "buy", 90, "2026-11-27T14:59:00+00:00"))
    with pytest.raises(BlockedBrokerError, match="max position"):
        broker.submit(Order("SPY", "buy", 20, "2026-11-27T14:59:00+00:00"))
    broker.kill()
    with pytest.raises(BlockedBrokerError, match="kill switch"):
        broker.submit(Order("SPY", "sell", 1, "2026-11-27T14:59:00+00:00"))


def test_alpaca_adapter_is_blocked() -> None:
    broker = AlpacaPaperBroker()
    with pytest.raises(BlockedBrokerError, match=re.escape(ALPACA_PAPER)):
        broker.submit(Order("SPY", "buy", 1, "2026-11-27T14:59:00+00:00"))

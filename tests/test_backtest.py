import numpy as np
import pytest

from flow_signals.backtest import forward_open_return, simulate
from flow_signals.costs import CostSchedule
from flow_signals.risk import RiskLimits


def _cost(fee: float = 0.0, spread: float = 0.0, slip: float = 0.0) -> CostSchedule:
    return CostSchedule(
        venue="test",
        fee_rate=fee,
        half_spread_rate=spread,
        slippage_rate_1x=slip,
    )


def test_fill_is_next_open_and_costs_identity() -> None:
    px = np.array([100.0, 100.0, 110.0, 110.0])
    dates = np.array(["d", "d", "d", "d"])
    target = np.array([1.0, 0.0, 0.0, 0.0])
    sim = simulate(px, dates, target, _cost(fee=0.01), RiskLimits(), long_flat=True)
    assert sim.gross_pnl == pytest.approx(1000)
    assert sim.fees == pytest.approx(200)
    assert sim.net_pnl == pytest.approx(800)
    assert sim.n_trades == 2
    assert abs(sum(sim.daily_net) - sim.net_pnl) < 1e-6
    assert sim.max_drawdown == 0.01


def test_daily_loss_flattens_before_the_rebound() -> None:
    px = np.array([100.0, 100.0, 80.0, 80.0, 100.0])
    dates = np.array(["d"] * 5)
    target = np.ones(5)
    stopped = simulate(
        px,
        dates,
        target,
        _cost(),
        RiskLimits(daily_loss_frac=0.10),
        long_flat=True,
    )
    held = simulate(
        px,
        dates,
        target,
        _cost(),
        RiskLimits(daily_loss_frac=1.0),
        long_flat=True,
    )
    assert stopped.net_pnl == pytest.approx(-2000)
    assert stopped.halted_days == 1
    assert held.net_pnl == pytest.approx(500)


def test_kill_switch_and_long_flat() -> None:
    px = np.array([100.0, 100.0, 110.0, 121.0])
    dates = np.array(["d"] * 4)
    killed = simulate(
        px,
        dates,
        np.ones(4),
        _cost(),
        RiskLimits(kill_switch=True),
        long_flat=True,
    )
    shorts = simulate(
        px,
        dates,
        -np.ones(4),
        _cost(),
        RiskLimits(),
        long_flat=True,
    )
    assert killed.n_trades == 0
    assert killed.net_pnl == 0
    assert shorts.n_trades == 0
    assert shorts.net_pnl == 0


def test_slippage_never_improves_pnl() -> None:
    px = np.array([100.0, 100.0, 110.0, 110.0, 100.0])
    dates = np.array(["d"] * 5)
    target = np.array([1.0, 1.0, 0.0, 0.0, 0.0])
    cheap = simulate(px, dates, target, _cost(slip=0.0), RiskLimits(), long_flat=True)
    costly = simulate(px, dates, target, _cost(slip=0.01), RiskLimits(), long_flat=True)
    assert costly.slippage_cost > cheap.slippage_cost
    assert costly.net_pnl < cheap.net_pnl


def test_forward_return_uses_the_next_open() -> None:
    px = np.array([100.0, 110.0, 121.0])
    out = forward_open_return(px, horizon=1)
    assert out[0] == pytest.approx(0.1)
    assert np.isnan(out[1])
    assert np.isnan(out[2])

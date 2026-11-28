import numpy as np
import pandas as pd
import pytest

from flow_signals.studies.carry import (
    daily_returns,
    held_from_signal,
    leg_cost,
    signal,
    symbol_study,
    verdict,
)

RULE = {
    "lookback_days": 3,
    "spot_fee": 0.008,
    "perp_fee": 0.0005,
    "half_spread": 0.0001,
    "slippage_1x": 0.0001,
    "holdout_start": "2021-01-01",
    "min_sharpe": 1.0,
    "min_dsr": 0.95,
}


def test_signal_uses_only_past_funding_and_has_hysteresis() -> None:
    f = np.array([1, 1, 1, 0, 0, 0, -1, -1, -1, 0, 0, 0], float)
    s = signal(f, 3)
    # day 5: window [0, 0, 0], mean exactly 0, holds 1; day 6: [0, 0, -1] < 0 exits.
    assert s.tolist() == [0, 0, 1, 1, 1, 1, 0, 0, 0, 0, 0, 0]
    g = f.copy()
    g[8:] = 5.0
    assert (signal(g, 3)[:8] == s[:8]).all()  # a later change never moves earlier decisions


def test_position_starts_the_day_after_the_decision() -> None:
    assert held_from_signal(np.array([1.0, 0.0, 1.0])).tolist() == [0.0, 1.0, 0.0]


def test_returns_are_funding_plus_basis_minus_both_legs_costs() -> None:
    frame = pd.DataFrame(
        {
            "spot_close": [100.0, 100.0, 101.0, 101.0],
            "perp_close": [100.0, 100.0, 101.0, 101.0],
            "funding": [0.001] * 4,
        }
    )
    cost = leg_cost(RULE, 1.0)
    assert cost == pytest.approx(0.008 + 0.0005 + 0.0004)
    r = daily_returns(frame, np.array([0.0, 1.0, 1.0, 0.0]), cost)
    assert r.tolist() == pytest.approx([0.0, 0.001 - cost, 0.001, -cost])  # basis nets to 0


def _frame(daily_funding: float, seed: int) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    dates = pd.date_range("2020-01-01", "2024-12-31").strftime("%Y-%m-%d")
    spot = 100 * np.cumprod(1 + rng.normal(0, 0.03, len(dates)))
    perp = spot * (1 + rng.normal(0, 0.0005, len(dates)))
    fund = daily_funding + rng.normal(0, 0.0002, len(dates))
    return pd.DataFrame({"date": dates, "spot_close": spot, "perp_close": perp, "funding": fund})


def test_steady_positive_funding_passes_and_zero_funding_fails() -> None:
    rich = symbol_study(_frame(0.0004, 0), RULE)  # ~15% a year
    assert verdict(rich, 0.99, RULE)["verdict"] == "GO (candidate)"
    flat = symbol_study(_frame(0.0, 1), RULE)
    assert verdict(flat, 0.99, RULE)["verdict"] == "NO-GO"

"""Monthly trend study: hand-built prices."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from flow_signals.preregister_trend import UNIVERSE
from flow_signals.studies import trend

N = len(UNIVERSE)


def _panel(days: int = 400, seed: int = 1) -> tuple[pd.DataFrame, pd.Series]:
    rng = np.random.default_rng(seed)
    idx = pd.bdate_range("2020-01-01", periods=days).strftime("%Y-%m-%d")
    drift = np.linspace(-0.001, 0.001, N)  # first assets fall, last assets rise
    rets = drift + rng.normal(0, 0.01, (days, N))
    px = pd.DataFrame(100 * np.cumprod(1 + rets, axis=0), index=idx, columns=list(UNIVERSE))
    cash = pd.Series(0.0001, index=idx)
    return px, cash


def test_month_ends_are_last_day_of_each_month() -> None:
    idx = pd.Index(["2024-01-30", "2024-01-31", "2024-02-01", "2024-02-29", "2024-03-01"])
    assert trend.month_ends(idx) == [1, 3]


def test_trend_target_uses_no_future_data_and_sums_to_at_most_one() -> None:
    px, cash = _panel()
    a = px.to_numpy()
    r = np.vstack([np.full(N, np.nan), a[1:] / a[:-1] - 1])
    k = 300
    w = trend.trend_target(a, r, cash.to_numpy(), k)
    b = a.copy()
    b[k + 1 :] *= 3.0
    rb = np.vstack([np.full(N, np.nan), b[1:] / b[:-1] - 1])
    assert np.allclose(w, trend.trend_target(b, rb, cash.to_numpy(), k))
    assert 0 <= w.sum() <= 1 + 1e-12 and (w >= 0).all()


def test_asset_below_bills_goes_to_cash() -> None:
    px, cash = _panel()
    a = px.to_numpy().copy()
    a[:, 0] = 100.0  # flat: 12-month return 0 < compounded bills
    r = np.vstack([np.full(N, np.nan), a[1:] / a[:-1] - 1])
    r[:, 0] += np.random.default_rng(2).normal(0, 1e-4, len(r))  # nonzero vol
    w = trend.trend_target(a, r, cash.to_numpy(), 300)
    assert w[0] == 0.0


def test_costs_equal_turnover_times_rate_on_first_trade() -> None:
    px, cash = _panel()
    target = trend.fixed_target({"SPY": 1.0})
    free = trend.simulate(px, cash, target, "2021-01-01", "2021-06-30", mult=0.0)
    paid = trend.simulate(px, cash, target, "2021-01-01", "2021-06-30", mult=1.0)
    # 0x still pays the half-spread (docs/COSTS.md); 1x adds 1 bp slippage.
    assert free["returns"].iloc[0] == pytest.approx(-0.0001)
    assert paid["returns"].iloc[0] == pytest.approx(-0.0002)


def test_static_spy_book_tracks_spy_after_entry() -> None:
    px, cash = _panel()
    sim = trend.simulate(
        px,
        cash,
        trend.fixed_target({"SPY": 1.0}),
        "2021-01-01",
        "2021-06-30",
        mult=0.0,
        rebalance=False,
    )
    r = sim["returns"]
    spy = px["SPY"].pct_change().reindex(r.index)
    assert np.allclose(r.iloc[1:], spy.iloc[1:])

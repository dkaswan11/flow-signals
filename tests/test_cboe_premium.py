"""CBOE premium study: return alignment and drag."""

from __future__ import annotations

import pandas as pd
import pytest

from flow_signals.studies import cboe_premium as cp


def _frame() -> pd.DataFrame:
    sparse = ["2004-06-01"]  # a stray old row, like the public PUT file
    daily = pd.bdate_range("2007-01-01", periods=260).strftime("%Y-%m-%d").tolist()
    idx = sparse + daily
    put = [50.0] + [100.0 * 1.001**i for i in range(len(daily))]
    spy = [80.0] + [200.0 * 1.0005**i for i in range(len(daily))]
    return pd.DataFrame({"PUT": put, "SPY": spy, "rate": 0.0252}, index=idx)


def test_stray_pre_daily_rows_are_dropped_not_booked_as_one_return() -> None:
    d = cp.daily(_frame(), "PUT", drag=0.0)
    assert d.index[0] > "2007-01-01"
    assert d["r"].max() == pytest.approx(0.001)


def test_drag_is_charged_per_day_and_cash_uses_prior_rate() -> None:
    d = cp.daily(_frame(), "PUT", drag=0.0252)
    assert d["r"].iloc[-1] == pytest.approx(0.001 - 0.0001)
    assert d["cash"].iloc[-1] == pytest.approx(0.0001)

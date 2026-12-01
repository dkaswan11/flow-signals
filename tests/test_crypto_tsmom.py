"""Crypto TSMOM study: hand-built prices."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from flow_signals.studies import crypto_tsmom as ct

FREE = {"fee": 0.0, "half_spread": 0.0, "slippage": 0.0, "expense_per_year": 0.0}


def _px(days: int = 120) -> pd.DataFrame:
    idx = pd.date_range("2020-01-01", periods=days, freq="D").strftime("%Y-%m-%d")
    up = 100 * 1.01 ** np.arange(days)
    down = 100 * 0.99 ** np.arange(days)
    return pd.DataFrame({"BTCUSDT": up, "ETHUSDT": down}, index=idx)


def test_sundays_are_utc_sundays() -> None:
    idx = pd.Index(["2024-06-01", "2024-06-02", "2024-06-03"])  # Sat, Sun, Mon
    assert ct.sundays(idx) == [1]


def test_target_longs_only_positive_4_week_return_and_ignores_future() -> None:
    px = _px().to_numpy().copy()
    w = ct.tsmom_target(px, 60)
    assert w.tolist() == [0.5, 0.0]
    px[61:] = 1.0
    assert ct.tsmom_target(px, 60).tolist() == [0.5, 0.0]


def test_simulation_earns_the_long_sleeve_and_charges_costs() -> None:
    px = _px()
    r = ct.simulate(px, ct.tsmom_target, FREE, "2020-02-01", "2020-04-20")
    assert r.iloc[1] == pytest.approx(0.5 * 0.01, rel=1e-6)  # day after entry, before drift
    assert (r.iloc[1:] > 0).all()
    paid = {**FREE, "fee": 0.001}
    r2 = ct.simulate(px, ct.tsmom_target, paid, "2020-02-01", "2020-04-20")
    assert r.iloc[0] - r2.iloc[0] == pytest.approx(0.5 * 0.001)  # entry trade


def test_expense_ratio_drags_held_weight_daily() -> None:
    px = _px()
    cost = {**FREE, "expense_per_year": 0.365}
    r = ct.simulate(px, ct.hold_target, cost, "2020-02-01", "2020-04-20")
    flat = ct.simulate(px, ct.hold_target, FREE, "2020-02-01", "2020-04-20")
    assert (flat - r).iloc[1] == pytest.approx(0.001, rel=1e-6)


def test_paper_ledger_last_sunday() -> None:
    import importlib.util
    from datetime import date
    from pathlib import Path

    spec = importlib.util.spec_from_file_location(
        "paper_crypto_tsmom", Path(__file__).parents[1] / "scripts" / "paper_crypto_tsmom.py"
    )
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert mod.last_sunday(date(2026, 11, 30)) == date(2026, 11, 29)  # Monday
    assert mod.last_sunday(date(2026, 11, 29)) == date(2026, 11, 22)  # a Sunday: the prior one
    assert mod.last_sunday(date(2026, 12, 5)) == date(2026, 11, 29)  # Saturday

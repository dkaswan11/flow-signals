"""Deterministic non-market path so `make backtest` runs with no network and no keys."""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from flow_signals.assemble import build_report
from flow_signals.backtest import forward_open_return, holdout_mask, simulate
from flow_signals.costs import CostSchedule
from flow_signals.preregister import HOLDOUT_FRACTION, STARTING_EQUITY
from flow_signals.risk import RiskLimits


def run() -> list[dict[str, Any]]:
    rng = np.random.default_rng(38)
    n = 80
    px = 100.0 * np.exp(np.cumsum(rng.normal(0.0, 0.01, size=n)))
    dates = pd.bdate_range("2024-01-02", periods=n).strftime("%Y-%m-%d").to_numpy()
    target = np.zeros(n)
    target[5:] = np.where(px[5:] > px[4:-1], 1.0, 0.0)
    mask = holdout_mask(n, HOLDOUT_FRACTION, embargo=1)
    # Score and trade only where the holdout says the decision is out of sample.
    oos_target = np.where(mask, target, 0.0)
    cost = CostSchedule(
        venue="local_paper",
        fee_rate=0.001,
        half_spread_rate=0.0001,
        slippage_rate_1x=0.0001,
        notes="Synthetic fixture. Not a market result.",
    )
    risk = RiskLimits(starting_equity=STARTING_EQUITY)
    sim = simulate(px, dates, oos_target, cost, risk, long_flat=True)
    forward = forward_open_return(px, horizon=1)
    scored = np.where(mask, target, np.nan)
    report = build_report(
        run_id="fixture-momentum-local-slip1x",
        strategy="fixture_momentum",
        cost=cost,
        risk=risk,
        sim=sim,
        data_window={"start": str(dates[mask][0]), "end": str(dates[-1]), "bar": "1d"},
        score=scored,
        forward=forward,
        ann_factor=252.0,
        assumptions={
            "research": False,
            "verdict": "fixture only; not evidence about markets",
            "family": "fixture",
            "symbol": "SYNTH",
            "long_flat": True,
            "slippage_multiplier": "1x",
            "n_strategies_tried": 0,
            "params_fit_on": "none; target is the sign of the last open-to-open move",
        },
    )
    return [report]

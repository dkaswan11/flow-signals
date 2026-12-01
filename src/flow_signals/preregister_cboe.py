"""Frozen pre-registration: CBOE PutWrite (PUT) and BuyWrite (BXM) vs SPY (docs/CBOE_PREMIUM.md).

Written 2026-11-30 23:25 ET and committed before either index history was downloaded
(only the URLs' existence was checked) and before any run. Also logged in DECISIONS.md.

Question: is the equity volatility risk premium, harvested the plain way (monthly
cash-secured ATM SPX puts, or SPX covered calls), better than holding SPY on a
risk-adjusted basis after the indices' launch, after a retail cost overlay?

Program-wide trials before: 73. This adds 2 (PUT, BXM) -> 75.
"""

from __future__ import annotations

INDICES = ("PUT", "BXM")
SOURCE = "https://cdn.cboe.com/api/global/us_indices/daily_prices/{sym}_History.csv"

# Retail implementation drag on the published index (no fees in an index). ETF expense
# ratios for PUTW/XYLD-style funds are about 0.4-0.6%, plus roll slippage on monthly options.
OVERLAY = {"drag_per_year": 0.010, "stress_drag_per_year": 0.020, "days_per_year": 252}

# Comparison: SPY total return (Yahoo adjusted close, includes SPY's 0.09% expense ratio).
# Excess returns are over 13-week T-bills (Treasury daily bill rates), as in the trend study.
SPLITS = {
    "context": ("1988-01-01", "2007-06-30"),  # back-filled index history before PUT launched
    "oos": ("2007-07-01", "2026-11-27"),  # after PUT's 2007 launch (BXM's paper was 2002)
    "half_1": ("2007-07-01", "2016-12-31"),
    "half_2": ("2017-01-01", "2026-11-27"),
}

# GO per index, all on OOS, Sharpe of daily excess over T-bills at 252, overlay 1%/yr:
GO = {
    "min_edge": 0.10,  # Sharpe(index - drag) - Sharpe(SPY)
    "ci_low_above_zero": True,  # paired circular block bootstrap, 95%
    "block": 21,
    "reps": 2000,
    "min_dsr": 0.95,  # over N_TRIALS, variance floor 1/n_obs
    "edge_at_stress": 0.10,  # same edge with a 2%/yr drag
    "both_halves_positive_edge": True,
}

PRIOR_PROGRAM_TRIALS = 73
N_TRIALS = PRIOR_PROGRAM_TRIALS + len(INDICES)  # 75

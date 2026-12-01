"""Frozen pre-registration for the Axum ADD port (docs/ADR.md, docs/PREREGISTER.md).

Committed before any ADD signal was computed or any ADD backtest run (2026-12-01 ET). The
1-minute Binance data is the ADR study's: it was already on disk, and ADR's result (DROP)
was known when this was written. Nothing here is fit to data. Every indicator parameter is
the author's published default in the latest public version, v4.0 "Axum ADD — 1D + 2D
Auction Sweep" (research/oncha1nd/ADD_SecondaryDelta_v4.0.pine, published 2026-12-01 04:28
UTC, fetched 10:40 ET).

The method is the ADR V7 test's, unchanged (preregister_adr): same data, sample, splits,
costs, trade engine, naive baseline, GO checks, DSR and confluence trial. Only the indicator
and its stop and target differ. Program-wide trials before ADD: 77 (72 through ADR, +1
trend, +2 CBOE, +1 Kalshi CPI, +1 crypto TSMOM). ADD adds `ADD_TRIALS` (8), so every ADD
deflated Sharpe deflates over 85.
"""

from __future__ import annotations

from flow_signals.preregister_adr import COSTS, DATA, GO, SLIPPAGE_STRESS, SPLITS, SYMBOLS

# Indicator parameters: ADD v4.0 input defaults, unchanged.
ADD = {
    "session": ("00:00", "16:00"),  # bar open time, America/Los_Angeles, end exclusive
    "session_tz": "America/Los_Angeles",
    "lookback": 50,
    "vol_pct": 95,
    "delta_pct": 90,
    "weakness": 0.90,
    "max_wait": 60,  # primary setup expiry, bars
    "use_cvd": False,
    "use_sd1": True,
    "use_sd2": True,
    "sweep_wait": 30,  # bars after the secondary bar to sweep its extreme
    "confirm_wait": 10,  # bars after the first sweep to confirm
    "min_sweep_ticks": 1,
    "require_separate_candle": True,
    "require_opposing_delta": False,
    "rr": 2.0,
    "stop_buffer_ticks": 1,
    "one_trade_only": True,  # the script's internal TP/SL tracking blocks detection
}

# Exchange tick sizes (Binance USD-M filters; SPY one cent). Used by the sweep distance,
# the stop buffer and round_to_mintick.
TICK = {"BTCUSDT": 0.1, "ETHUSDT": 0.01, "SPY": 0.01}

# Variants, as for ADR: "tv" = TradingView candle-signed volume (requestUpAndDownVolume("1")
# on a 1-minute chart), "taker" = 2 * taker_buy - volume.
VARIANTS = {
    "add_v4_tv": {"delta": "tv", "use_sd1": True, "use_sd2": True},  # primary: v4.0 as published
    "add_v4_taker": {"delta": "taker", "use_sd1": True, "use_sd2": True},
    "add_2sd_tv": {"delta": "tv", "use_sd1": False, "use_sd2": True},  # = v3.0 (2SD only)
}
PRIMARY_VARIANT = "add_v4_tv"

# Trade rule: ADR's engine (studies/adr_trades.simulate), with ADD's own levels.
TRADE = {
    "entry": "next bar open after the confirmation bar closes",
    "target": "the script's fixed take-profit: signal close + rr * (signal close - stop), "
    "rounded to the tick; touch fills at the target",
    "stop": "the script's stop: deepest sweep extreme -/+ 1 tick, fixed; touch fills at the "
    "stop; a gap through fills at the bar open",
    "same_bar": "stop first",
    "time_exit": "open of the first bar out of session or on a new UTC day",
    "one_position": True,
    "size": 1.0,
}

# Reused unchanged from the ADR pre-registration.
SAME_AS_ADR = {
    "DATA": DATA,
    "SYMBOLS": SYMBOLS,
    "SPLITS": SPLITS,
    "COSTS": COSTS,
    "SLIPPAGE_STRESS": SLIPPAGE_STRESS,
    "GO": GO,
}
# Verdict, as for ADR: KEEP = GO on both symbols AND net positive at us_retail;
# KEEP-AS-FILTER = standalone fails but the confluence trial passes; DROP otherwise.

# Confluence trial (SPY), as for ADR: PB-MR plus a 7th equal-weight item "add_long", an
# add_v4_tv long confirmed on a SPY 1-minute bar inside the 5-minute decision bar; nogate;
# k in {4, 5} per walk-forward train window; holdout 2025-12-01..2026-11-26 run once. Bar:
# holdout net Sharpe above PB-MR without the item, above 0, and walk-forward DSR >= 0.95.
CONFLUENCE_ADD = {"gate": "nogate", "k_grid": (4, 5), "item": "add_long"}

ADD_TRIALS = (
    *((v, s) for v in VARIANTS for s in SYMBOLS),  # 6
    ("conf_mr_add_k4", "SPY"),
    ("conf_mr_add_k5", "SPY"),
)
PRIOR_PROGRAM_TRIALS = 77
N_TRIALS = PRIOR_PROGRAM_TRIALS + len(ADD_TRIALS)  # 85

# Forward paper test (decided before any result, runs whatever the verdict): the primary
# variant on BTCUSDT and ETHUSDT, each UTC day from data.binance.vision daily 1m zips,
# lowcost costs, appended to data/paper/add_ledger.csv (scripts/paper_add.py).
FORWARD = {"variant": PRIMARY_VARIANT, "symbols": SYMBOLS, "cost": "lowcost"}

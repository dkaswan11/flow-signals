"""Frozen signal rules.

These constants were written before any market backtest in this repo was run.
Studies import them. Do not retune them on the test window.
"""

from __future__ import annotations

HOLDOUT_FRACTION = 0.30
STARTING_EQUITY = 10_000.0
MAX_POSITION = 1.0
DAILY_LOSS_FRAC = 0.02
BOOTSTRAP_REPS = 1000
BOOTSTRAP_BLOCK = 5
BOOTSTRAP_SEED = 38

# Crypto order flow. Continuation: positive imbalance predicts a positive forward return.
IMBALANCE_1M = {
    "lookback": 15,
    "threshold": 0.10,
    "horizon_bars": 15,
    "long_flat": True,
}
CVD_1H = {
    "lookback": 6,
    "z_window": 48,
    "z_entry": 1.0,
    "horizon_bars": 4,
    "long_flat": True,
}
# Absorption fades a high-volume, low-range bar. Long/flat only takes the long fade.
ABSORPTION_1M = {
    "vol_window": 60,
    "vol_z": 1.5,
    "ret_z_max": 0.5,
    "horizon_bars": 15,
    "long_flat": True,
}
# Large print: prior-day 99th percentile of trade size. Continuation.
LARGE_PRINT_1M = {
    "quantile": 0.99,
    "threshold": 0.05,
    "horizon_bars": 15,
    "long_flat": True,
}

# High equity put/call ratio (fear) -> long the underlying next session.
EQUITY_PC = {"median_window": 60, "horizon_bars": 1, "long_flat": True}

# 25-delta put IV minus 25-delta call IV. High skew -> long next session.
SKEW_25D = {
    "delta_lo": 0.20,
    "delta_hi": 0.30,
    "median_window": 20,
    "horizon_bars": 1,
    "long_flat": True,
}

# Dealer-gamma sign convention is documented in flow_signals.bs. Snapshot only
# unless a history of open interest is present.
GEX = {"rate": 0.04, "div_etf": 0.012, "div_single": 0.0, "multiplier": 100.0}

# Paper states pretraining through June 2024 and a July 2024 test start.
# Released-checkpoint identity with that cutoff is unconfirmed; see RESULTS.
KRONOS = {
    "model_id": "NeoQuasar/Kronos-small",
    "tokenizer_id": "NeoQuasar/Kronos-Tokenizer-base",
    "max_context": 512,
    "lookback": 400,
    "pred_len": 1,
    "temperature": 1.0,
    "top_p": 0.9,
    "sample_count": 1,
    "eval_start": "2024-07-01",
    "horizon_bars": 1,
    "long_flat": True,
    "ma_window": 20,
}

# Rules that are scored as alpha trials. GEX is attempted and counted, but a
# snapshot with no forward path is not a pnl trial. Baselines are comparisons.
SIGNAL_RULES = (
    "of_imbalance_1m",
    "of_cvd_1h",
    "of_absorption_1m",
    "of_large_print_1m",
    "opt_equity_pc",
    "opt_skew_25d",
    "opt_gex",
    "kronos_small_1d",
)

# Symbol applications declared before the run. Missing data drops a cell and
# is reported; it is not replaced with a different symbol after the fact.
PLANNED_TRIALS = (
    ("of_imbalance_1m", "BTCUSDT"),
    ("of_imbalance_1m", "ETHUSDT"),
    ("of_cvd_1h", "BTCUSDT"),
    ("of_cvd_1h", "ETHUSDT"),
    ("of_absorption_1m", "BTCUSDT"),
    ("of_absorption_1m", "ETHUSDT"),
    ("of_large_print_1m", "BTCUSDT"),
    ("of_large_print_1m", "ETHUSDT"),
    ("opt_equity_pc", "SPY"),
    ("opt_skew_25d", "SPY"),
    ("opt_skew_25d", "QQQ"),
    ("opt_skew_25d", "AAPL"),
    ("opt_gex", "SPY"),
    ("kronos_small_1d", "BTCUSDT"),
    ("kronos_small_1d", "ETHUSDT"),
    ("kronos_small_1d", "SPY"),
    ("kronos_small_1d", "QQQ"),
)


def trial_count() -> int:
    return len(PLANNED_TRIALS)

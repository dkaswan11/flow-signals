"""Frozen pre-registration for the Axum ADR V7 port (docs/ADR.md, docs/PREREGISTER.md).

Written and committed before any ADR data was fetched or any ADR backtest was run.
Nothing here is fit to data: every indicator parameter is the author's published default
(research/oncha1nd/ADR_V7.pine, v2.0) with his stated settings (1SD setups off, 2SD on).

Kept in its own module, not in `preregister.py`, so this branch (off main) does not conflict
with the stacked drafts #9-#12, which extend `preregister.PLANNED_TRIALS`. The program-wide
trial count before ADR is 64 (60 flow-signals trials on feat/calendar-anomalies + 4 in
kalshi-edge); ADR adds `ADR_TRIALS`, so every ADR deflated Sharpe deflates over 72.
"""

from __future__ import annotations

# Indicator parameters: the author's defaults (ADR_V7.pine inputs), 2SD only.
ADR = {
    "session": ("00:00", "16:00"),  # bar open time, America/Los_Angeles, end exclusive
    "session_tz": "America/Los_Angeles",
    "lookback": 50,
    "vol_pct": 95,
    "delta_pct": 90,
    "weakness": 0.90,
    "confirm_bars": 2,
    "confirm_window": 5,
    "max_wait": 60,
    "use_cvd": False,
    "use_sd1": False,
    "use_sd2": True,
}

# Variants. "tv" = TradingView's requestUpAndDownVolume("1") on a 1-minute chart: each bar's
# whole volume signed by candle direction: up if close > open, down if close < open, and if
# close == open, up when close >= the prior close, else down (TradingView "Up/Down Volume"
# help page, support/solutions/43000672561). That is what the author's chart shows when the
# chart and the intrabar timeframe are both 1 minute. "taker" = Binance taker flow:
# delta = 2 * taker_buy_volume - volume.
VARIANTS = {
    "adr_2sd_tv": {"delta": "tv", "use_sd1": False, "use_sd2": True},  # primary
    "adr_2sd_taker": {"delta": "taker", "use_sd1": False, "use_sd2": True},
    "adr_both_tv": {"delta": "tv", "use_sd1": True, "use_sd2": True},  # script's raw defaults
}
PRIMARY_VARIANT = "adr_2sd_tv"
SYMBOLS = ("BTCUSDT", "ETHUSDT")

# Data: Binance USD-M perpetual 1-minute klines, data.binance.vision monthly zips.
DATA = {
    "source": "https://data.binance.vision/data/futures/um/monthly/klines/{sym}/1m/",
    "first_month": "2020-01",
    "last_month": "2026-10",
}

# Trade rule (identical for every variant and the baseline).
TRADE = {
    "entry": "next bar open after the signal bar closes",
    "target": "the +/-1SD band value at the signal bar (fixed), touch fills at the target",
    "stop": "the auction extreme at the signal bar (fixed), touch fills at the stop; a gap "
    "through fills at the bar open",
    "same_bar": "stop first",
    "time_exit": "open of the first bar out of session or on a new UTC day",
    "one_position": True,  # signals while a trade is open are ignored
    "size": 1.0,  # notional = equity, no leverage, no compounding (fixed $10k)
}

# Costs, per side, as fractions of notional. Fee and half-spread are charged on every fill;
# slippage on stops and the time exit and the entry (not on the target, a resting limit).
COSTS = {
    # Reference venue for the GO bar: Binance USD-M regular-tier taker 0.05% (not available
    # to US persons). If the rule fails here, it fails at every retail venue we can use.
    "lowcost": {"fee": 0.0005, "half_spread": 0.0001, "slippage": 0.0001},
    # docs/COSTS.md headline for a US person: Coinbase Advanced spot taker 0.90%.
    "us_retail": {"fee": 0.0090, "half_spread": 0.0001, "slippage": 0.0001},
    "gross": {"fee": 0.0, "half_spread": 0.0, "slippage": 0.0},
}
SLIPPAGE_STRESS = 2.0

# Samples. Nothing is fit, so the whole span is out of sample for us. The last six months
# are the window the author most plausibly looked at while designing V7 (published
# 2026-11-29), so they are reported separately and are not part of the GO bar's halves.
SPLITS = {
    "full": ("2020-01-01", "2026-10-31"),
    "half_1": ("2020-01-01", "2023-05-31"),
    "half_2": ("2023-06-01", "2026-04-30"),
    "author_window": ("2026-05-01", "2026-10-31"),
}

# GO bar, per symbol, primary variant, lowcost venue, full sample. All must hold:
GO = {
    "min_trades": 200,
    "min_sharpe": 1.0,  # annualised on daily net returns, 365 days, no-trade days = 0
    "ci_excludes_zero": True,  # 95% circular block bootstrap of mean daily net return
    "both_halves_positive": True,
    "min_dsr": 0.95,  # over N_TRIALS
    "beats_baseline": True,  # net Sharpe above the naive fade's, same costs
    "positive_at_2x_slippage": True,
    "block": 5,
    "reps": 2000,
    "seed": 38,
    "ann": 365.0,
}
# KEEP: GO on both symbols AND net positive at us_retail. KEEP-AS-FILTER: standalone fails
# but the confluence trial passes its bar. DROP otherwise.

# Naive baseline (a comparison, not a trial): fade an in-session 1-minute close beyond
# +/-2SD; enter next open; target +/-1SD at the signal bar; stop at the signal bar's
# low (long) / high (short); same exits, costs and one-position rule.

# Confluence trial (SPY, docs/CONFLUENCE.md): PB-MR plus a 7th equal-weight item
# "adr_long": an adr_2sd_tv long confirmed on SPY 1-minute bars inside the 5-minute decision
# bar. SPY delta is candle-signed volume, the same "tv" definition (Alpaca SIP minute bars,
# regular hours only). Gate nogate; k from the frozen grid {4, 5} picked per anchored
# walk-forward train window exactly as PB-MR is; holdout 2025-12-01..2026-11-26 run once.
# Bar: holdout net Sharpe > PB-MR-without-the-item's holdout net Sharpe (same gate), > 0,
# and walk-forward OOS DSR >= 0.95 over N_TRIALS.
CONFLUENCE_ADR = {"gate": "nogate", "k_grid": (4, 5), "item": "adr_long"}

ADR_TRIALS = (
    *((v, s) for v in VARIANTS for s in SYMBOLS),  # 6
    ("conf_mr_adr_k4", "SPY"),
    ("conf_mr_adr_k5", "SPY"),
)
PRIOR_PROGRAM_TRIALS = 64
N_TRIALS = PRIOR_PROGRAM_TRIALS + len(ADR_TRIALS)  # 72

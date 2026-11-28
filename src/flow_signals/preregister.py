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

# Kronos keep-or-drop rule (David, 2026-11-27 22:26 ET), frozen before any forecast is
# scored. A decision rule, not an extra trial. The out-of-sample span is cut into
# consecutive folds; on each test fold Kronos is compared with the baseline that had the
# best net Sharpe on the previous fold (no hindsight choice). KEEP a symbol only if the
# pooled test-fold Sharpe edge over that baseline is >= min_edge AND its block-bootstrap
# lower bound (Bonferroni over the 4 symbols) is > 0. KEEP Kronos if any symbol passes,
# else DROP it and build around it.
KRONOS_KEEP = {
    "n_folds": 4,
    "slippage": "1x",
    "crypto_venue": "kraken_pro",
    "min_edge": 0.10,
    "ci_level": 1.0 - 0.05 / 4,
    "block": 5,
    "reps": 2000,
}

# GEX rules (docs/GEX.md). Sign: dealers long calls, short puts (SqueezeMetrics 2017).
# Phase A uses SqueezeMetrics daily SPX GEX as the prior-close regime; walls and the flip
# need archived strike-level OI (Phase C) and are not available historically.
GEX_RULES = {
    "sign_convention": "standard",
    "max_dte": 60,
    "profile_grid_pct": 0.08,
    "profile_step_pct": 0.001,
    "wall_band_pct": 0.05,
    "t_floor_minutes": 1.0,
    "pct_window": 252,
    "embargo_sessions": 5,
    # S1: GEX percentile -> size multiplier on buy-and-hold SPY.
    "s1_size_floor": 0.5,
    # S2: +gamma and a weak first 30 minutes -> long at the next bar open.
    "s2_entry_time": "10:00",
    "s2_sigma_mult": 0.5,
    "s2_sigma_window": 20,
    "s2_exit_time": "15:55",
    "s2_exit_time_half_day": "12:55",
    "s2_stop_range_mult": 1.0,
    "s2_hist_exit_hours": 2.0,
    # S3: -gamma and up from the prior close at 15:30 -> long to 15:59.
    "s3_entry_time": "15:30",
    "s3_exit_time": "15:59",
    # S4: 5-min close crosses above the flip on volume z > 1 (Phase C only).
    "s4_volume_z": 1.0,
    "s4_stop_atr_mult": 0.25,
    "max_entries_per_day": 3,
    "daily_loss_frac": 0.01,
}

# Confluence playbooks (docs/CONFLUENCE.md). Equal weights, count threshold, no fitting.
CONFLUENCE = {
    "bar_minutes": 5,
    "orb_minutes": 30,
    "mr_window": ("10:00", "15:00"),
    "tr_window": ("10:00", "14:30"),
    "mr_vwap_z": -1.0,
    "mr_level_atr": 0.25,
    "mr_rvol_max": 1.5,
    "tr_rvol_min": 1.5,
    "tr_cvd_z_min": 1.0,
    "rvol_sessions": 20,
    "cvd_minutes": 30,
    "structure_minutes": 15,
    "vwap_slope_bars": 6,
    "k_grid": (4, 5),
    "gates": ("gex", "nogate", "vix"),
    "vix_gate_level": 20.0,
    "mr_time_stop_minutes": 90,
    "flat_by": "15:55",
    "flat_by_half_day": "12:55",
    "tr_target_r": 2.0,
    "risk_per_trade_frac": 0.0025,
    "max_entries_per_day": 2,
    "daily_loss_frac": 0.01,
    "weekly_loss_frac": 0.03,
    "stop_extra_bp": 1.0,
    "walk_forward_train_start": "2016-01-04",
    "walk_forward_first_test": "2018-01-02",
    "walk_forward_step_months": 6,
    "walk_forward_end": "2025-11-28",
    "holdout": ("2025-12-01", "2026-11-26"),
}

# Short SPY iron butterfly (docs/VRP.md). GEX S1 showed +gamma predicts calmer next days;
# this asks whether selling premium only in +gamma regimes earns more than always selling.
# Entry: first DoltHub chain date of each ISO week, at that date's close quotes (sell at
# bid, buy at ask). Expiry: nearest listed with min_dte..max_dte calendar days. Short the
# call and put at the listed strike nearest spot; long wings at the listed strikes nearest
# ATM*(1 -/+ wing_pct), at least one strike away. Held to expiry, settled on SPY's raw
# close on or before expiry; each in-the-money leg pays exit_cost per share to close.
# Gates read the PRIOR session: gex_pct >= 0.5 (gex) or vix_pct <= 0.5 (vix); all = none.
VRP_FLY = {
    "min_dte": 7,
    "max_dte": 45,
    "wing_pct": 0.02,
    "strike_band_pct": 0.10,
    "commission_per_contract": 0.65,
    "exit_cost_per_share": 0.02,
    "multiplier": 100.0,
    "capital": 10_000.0,
    "gex_pct_min": 0.5,
    "vix_pct_max": 0.5,
    "holdout_fraction": 0.30,
    "embargo_days": 45,
    "first_day": "2019-02-09",
    # Bars (holdout, 1x costs): Sharpe >= 0.5, CI low > 0, >= 40 trades; the gex gate must
    # also beat vrp_fly_all by >= 0.3 Sharpe to count as GEX adding value.
    "min_sharpe": 0.5,
    "min_trades": 40,
    "min_gate_edge": 0.3,
}

# Forward paper test of vrp_fly_vix (docs/VRP.md), frozen 2026-11-27 before any forward
# quote was logged. Not a new trial: the same rule, run forward on fresh data. DoltHub only
# lists expiries 10-18 days out (median 14), so the backtest traded two-week flies; Yahoo
# lists every weekly, so the paper test picks the expiry nearest target_dte inside dte_range
# to trade the same tenor. Entry after the close on the first NYSE session of each ISO week;
# no broker, no orders: a local ledger. Verdict after min_trades gated entries: KEEP only if
# the gated mean P&L per trade at 1x is > 0 and its one-sided 95% t lower bound is > 0.
VRP_PAPER = {
    "target_dte": 14,
    "dte_range": (10, 18),
    "vix_window": 252,
    "min_trades": 26,
    "ledger": "data/paper/vrp_ledger.csv",
}

# EclipseCharts proxy (docs/ECLIPSE.md), frozen 2026-11-28 before any run. Eclipse's
# neural nets are closed and paywalled; its nHA card claims its colour "matched the trend
# more often than Heikin Ashi's". So the public baseline it claims to beat, Heikin-Ashi
# colour, is tested here. HA on each bar: ha_close = (o+h+l+c)/4, ha_open = mean of the
# prior bar's ha_open and ha_close (seeded with (o+c)/2); green when ha_close > ha_open.
# Everything is known at the bar's close.
# conf_tr_ha: PB-TR with no gate, plus a mandatory filter that the 5-min HA bar is green.
#   Same k grid, walk-forward k choice, holdout, costs and bars as CONFLUENCE; it must also
#   beat conf_tr (no gate, no HA) by >= 0.3 Sharpe.
# ha_color_1d: long the next daily bar when today's HA bar is green, else flat. Holdout =
#   last 30% of each series; must beat buy-and-hold Sharpe by >= 0.1 after costs.
# Variants (added 11:41 ET, before any run), closer to what a "neural Heikin Ashi" likely is:
#   ha: plain HA colour.
#   sha: smoothed HA: EMA(sha_ema) of open/high/low/close first, then HA, green if
#        ha_close > ha_open.
#   ha_trend: plain HA green AND close > SMA(trend_sma) of closes (a trend filter).
ECLIPSE_PROXY = {
    "variants": ("ha", "sha", "ha_trend"),
    "sha_ema": 10,
    "trend_sma": 50,
    "min_gate_edge": 0.3,
    "daily_holdout_fraction": 0.30,
    "daily_min_edge_vs_bh": 0.10,
    "trend_label_window": 20,  # diagnostic only: centered 20-bar MA slope (uses the future)
}

# AI decision layer, role (a) baseline: a meta-filter over existing signals
# (docs/AI_DECISION_LAYER.md), frozen 2026-11-28 11:41 ET before any run. Candidates: every
# PB-TR entry at k = min(k_grid), no gate, over the confluence walk-forward span. Features
# (known at the decision close): the six TR items, tr_score, mr_score, vwap_z, rvol,
# cvd30_z, atr5/close, minutes since open, ha_green, gex_pct and vix_pct (prior session).
# Label: the trade's net P&L at 1x costs > 0. For each CONFLUENCE walk-forward block, fit
# on every candidate whose session is in that block's train window and score the test
# block; take the trade if p_win >= take_threshold, else skip (sizes unchanged).
#   meta_logit_tr: L2 logistic regression on standardized features, C = logit_c.
#   meta_gbm_tr: sklearn HistGradientBoostingClassifier with the gbm_* settings.
# Bars (walk-forward OOS, 1x): Sharpe >= 0.7, beats the unfiltered candidates by >= 0.3,
# DSR >= 0.95 over all trials; the 2025-12 -> 2026-11 holdout is reported once. Any LLM
# meta-filter must beat the better of these two, and only on data after its training
# cutoff or as a forward paper test.
META_FILTER = {
    "take_threshold": 0.5,
    "logit_c": 0.1,
    "gbm_max_depth": 3,
    "gbm_max_iter": 100,
    "gbm_learning_rate": 0.05,
    "gbm_min_samples_leaf": 40,
    "min_train_trades": 100,
    "seed": 38,
    "min_sharpe": 0.7,
    "min_edge_vs_unfiltered": 0.3,
    "min_dsr": 0.95,
}

# Turn of the month (docs/CALENDAR.md), frozen 2026-11-28 14:10 ET before any run.
# Window from McConnell & Xu (2008, sample 1926-2005): the last trading day of a month
# through the third trading day of the next (days -1, +1, +2, +3). Long-flat, total-return
# close-to-close: buy at the close of day -2, sell at the close of day +3 (MOC). The
# calendar is known in advance, so the target needs no market data. Costs:
# costs.us_equity 1x, also 2x. Benchmark: buy-and-hold over the same days and engine.
# Holdout = post-publication, 2009-01-01 onward; 2000-2008 is context only.
# GO needs all of:
#   - Sharpe - buy-and-hold Sharpe >= 0.10 at 1x;
#   - the paired block-bootstrap CI low > 0 (block 5, 2000 reps, 95%);
#   - DSR >= 0.95 over trial_count(), var = max(family var, 1/n);
#   - Sharpe >= buy-and-hold at 2x;
#   - edge > 0 in both halves of the holdout.
CALENDAR_TOM = {
    "days_before": 1,
    "days_after": 3,
    "symbols": ("SPY", "QQQ"),
    "holdout_start": "2009-01-01",
    "min_edge_vs_bh": 0.10,
    "ci_level": 0.95,
    "block": 5,
    "reps": 2000,
    "min_dsr": 0.95,
}

# Pre-FOMC drift (docs/CALENDAR.md), frozen 2026-11-28 14:35 ET, before the FOMC dates
# were fetched and before any run. Lucca & Moench (2015, JF; sample 1994 - 2011-03): stocks
# rise in the 24h before scheduled FOMC announcements. The daily version holds the
# close-to-close total return of each scheduled announcement day (buy at the prior close,
# sell at the announcement-day close, MOC). Scheduled meetings only, from federalreserve.gov
# (scripts/fetch_fomc.py); conference calls, notation votes and unscheduled meetings are
# excluded. Same engine, costs, benchmark and five GO conditions as CALENDAR_TOM.
# Holdout = post-sample, 2011-04-01 onward; 2000 - 2011-03 is context only.
CALENDAR_FOMC = {
    "symbols": ("SPY", "QQQ"),
    "holdout_start": "2011-04-01",
    "dates_file": "data/processed/fomc_dates.csv",
    "min_edge_vs_bh": 0.10,
    "ci_level": 0.95,
    "block": 5,
    "reps": 2000,
    "min_dsr": 0.95,
}

# VRP fly, term-structure gate (docs/VRP.md, ../NEXT_RESEARCH.md #3), frozen 2026-11-28 15:05
# ET before VIX3M history was fetched or any run. Same book, split, weekly series and
# costs as VRP_FLY. Only the gate is new: trade when the PRIOR session's VIX close /
# VIX3M close < ts_max (contango, a calm regime). VIX3M is CBOE's public daily history.
# GO needs all of:
#   - the VRP_FLY bar on the holdout (Sharpe >= 0.5, CI low > 0, >= 40 trades);
#   - beats the ungated fly by >= 0.3 (paired, weekly);
#   - DSR >= 0.95 over trial_count();
#   - the paired edge vs ungated > 0 in both halves of the holdout.
# The VIX-level gate is reported alongside but is not the benchmark: it was chosen
# after its holdout was seen, so beating it is not required.
VRP_FLY_TS = {
    "ts_max": 1.0,
    "vix3m_file": "data/processed/vix3m_1d.parquet",
    "min_dsr": 0.95,
}

# Crypto funding carry (docs/CARRY.md, ../NEXT_RESEARCH.md #4), frozen 2026-11-28 15:35
# ET, before any funding, perp or spot data for this test was fetched.
# Position: long $10k spot + short $10k USD-M perp (delta-neutral) or flat. Decided at each
# 00:00 UTC daily close from funding already paid:
#   - enter when the trailing 30-day mean funding rate is > 0;
#   - exit when it is < 0.
# Daily P&L in position = funding the short receives in that day's settlements
# + spot return - perp return (basis), on fixed notional.
# Costs on every entry/exit, both legs:
#   - spot leg: costs.kraken_pro (80 bp taker + 1 bp half-spread + 1 bp slippage);
#   - perp leg: 5 bp taker (Kraken futures tier 1, as in perps-mm-sim) + 1 bp + 1 bp.
# Data: data.binance.vision (public), Binance's funding as the proxy for the market rate.
# Holdout 2023-01-01 -> last bar, chosen before data; earlier is context only.
# GO needs all of:
#   - Sharpe >= 1.0 at 1x (market-neutral, so judged against cash);
#   - bootstrap CI low > 0;
#   - DSR >= 0.95 over trial_count(), var = max(family var, 1/n);
#   - Sharpe > 0 at 2x slippage;
#   - Sharpe > 0 in both halves of the holdout.
CARRY = {
    "symbols": ("BTCUSDT", "ETHUSDT"),
    "lookback_days": 30,
    "notional": 10_000.0,
    "spot_fee": 0.0080,
    "perp_fee": 0.0005,
    "half_spread": 0.0001,
    "slippage_1x": 0.0001,
    "first_month": "2020-01",
    "holdout_start": "2023-01-01",
    "min_sharpe": 1.0,
    "min_dsr": 0.95,
    "block": 5,
    "reps": 2000,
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
    # GEX workstream (docs/GEX.md), frozen 2026-11-27 before any GEX data was fetched.
    ("gex_vol_filter", "SPY"),
    ("gex_open_reversal", "SPY"),
    ("gex_lasthalf_momentum", "SPY"),
    ("gex_flip_cross", "SPY"),
    # Confluence workstream (docs/CONFLUENCE.md): 2 playbooks x 2 thresholds x 3 gates.
    *(
        (f"conf_{pb}_k{k}_{gate}", "SPY")
        for pb in ("mr", "tr")
        for k in (4, 5)
        for gate in ("gex", "nogate", "vix")
    ),
    # Volatility-premium workstream (docs/VRP.md), frozen 2026-11-27 before fetching chains.
    ("vrp_fly_all", "SPY"),
    ("vrp_fly_gex", "SPY"),
    ("vrp_fly_vix", "SPY"),
    # EclipseCharts proxy (docs/ECLIPSE.md), frozen 2026-11-28 11:05 ET before any run;
    # smoothed and trend-filtered variants added 11:41 ET (Engineering Lead), still before
    # any run. 3 variants x (1 confluence filter + 4 daily symbols) = 15 trials.
    *((f"conf_tr_{v}", "SPY") for v in ("ha", "sha", "ha_trend")),
    *(
        (f"{v}_color_1d", s)
        for v in ("ha", "sha", "ha_trend")
        for s in ("BTCUSDT", "ETHUSDT", "SPY", "QQQ")
    ),
    # AI decision layer baseline (docs/AI_DECISION_LAYER.md), frozen 2026-11-28 11:41 ET.
    ("meta_logit_tr", "SPY"),
    ("meta_gbm_tr", "SPY"),
    # Calendar anomalies (docs/CALENDAR.md), frozen 2026-11-28 14:10 ET before any run.
    ("tom_1d", "SPY"),
    ("tom_1d", "QQQ"),
    # Pre-FOMC drift, frozen 2026-11-28 14:35 ET before the dates were fetched.
    ("fomc_1d", "SPY"),
    ("fomc_1d", "QQQ"),
    # VRP fly term-structure gate, frozen 2026-11-28 15:05 ET before VIX3M was fetched.
    ("vrp_fly_ts", "SPY"),
    # Crypto funding carry, frozen 2026-11-28 15:35 ET before its data was fetched.
    ("carry_1d", "BTCUSDT"),
    ("carry_1d", "ETHUSDT"),
)


def trial_count() -> int:
    return len(PLANNED_TRIALS)

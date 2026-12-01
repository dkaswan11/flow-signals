"""Frozen pre-registration: the exits round (BRIEF_2026-12-01 ADDENDUM 4).

Committed 2026-12-01 before any exit config was computed. David's idea: fixed stops and
take-profits, so that reward-to-risk rather than win rate carries the profit. One harness
(studies/exit_sweep.py) runs every config. Nothing is hand-picked.

Known when frozen: every base strategy's earlier result. ADD and ADR were DROP (gross about 0).
The 8 ADD variants were DROP. PB-TR + weekly trend was the closest call on SPY (holdout -0.15 vs
-0.77). Crypto TSMOM was the near miss (DSR 0.93). Those holdout periods have been seen at the
strategy level, so the holdout below is one-shot only for these exit configs; that is disclosed.
A fresh month, 2026-11 (never used by any study), is reported for the picked config only.

ENTRIES (the base strategies' own signals, frozen rules, unchanged):
- add:   ADD v4.0 labels (author defaults, candle-signed delta) on BTC/ETH perp bars of the TF.
- adr:   ADR V7 2SD labels (author settings) on the same bars.
- tsmom: weekly crypto TSMOM (28-day return > 0 at the Sunday UTC close -> long, else flat).
         Entry at the first TF bar after the decision; a weekly decision with the signal off
         also exits.
- spy_tr_htf: PB-TR (k=5, nogate) + weekly-trend-up entries on SPY from the confluence
         engine. Exits are re-simulated on SPY 5-minute bars, flat by the session close. k=5 is
         what the walk-forward picked in every block of #21; that is disclosed.
Entry is at the next bar's open (the maker tier differs, see COSTS). One position per symbol.

EXITS (25 configs, applied identically to every strategy; ATR = 14-bar mean true range of the
TF bars at the signal bar):
- bracket: stop k*ATR from entry, target R*k*ATR; k in {0.5, 1, 1.5, 2, 3}, R in {1, 2, 3, 4} (20)
- trail:   a chandelier stop k*ATR below the highest high since entry (mirror for shorts),
           no target; k in {1, 2, 3} (3)
- time:    exit at the close N bars after entry, with a 3*ATR protective stop; N in {8, 32} (2)
All configs also exit at MAX_HOLD bars. Stops fill at the stop, or at the open on a gap
through. Targets fill at the target. Stop first if both are touched in one bar.

TIMEFRAMES (crypto): 15m, 1h, 4h (UTC-aligned, from the 1m archive; delta = summed 1m deltas).
SPY uses its native 5m bars only.

COSTS (published fees only, no account):
- taker (C1): Binance USD-M regular tier taker 0.05% + 1 bp half-spread + 1 bp slippage per
  side. Slippage is not charged on target fills.
- maker_in (C2): a limit at the signal close for MAKER_LIVE_BARS bars that fills only on a trade
  through it (no fill, no trade), at maker 0.02%. Targets are maker limits (0.02%, trade-through
  fill). Stops and time exits are taker (C1).
- Lower published tiers (Binance VIP, e.g. a 0.017% taker) need tens of millions of dollars a
  month in volume, so they are not realistic for a $50-$100 pilot and are not tested.
- SPY: zero commission, 1 bp half-spread + 1 bp slippage per side.

TRIALS: crypto 3 strategies x 3 TF x 25 exits x 2 cost tiers = 450, plus SPY 25 = 475
configs. Program-wide 105 -> 580.

SAMPLES and SELECTION (the ADD-variant method, extended to the whole family):
- Each config's book is a daily calendar series: crypto 50/50 BTC + ETH at 1x notional, SPY 1x.
  The Sharpe is daily, 365.
- Pre-holdout 2020-01-01..2025-10-31; holdout 2025-11-01..2026-10-31 (one shot, for these
  configs).
- Walk-forward: anchored train from 2020-01-01, 6-month test blocks from 2022-01. Each block
  trades the config with the best train Sharpe, or stays flat if that is <= 0.
- Holdout pick: the best config on the whole pre-holdout period.
GO (all): walk-forward OOS Sharpe >= 1.0 with its 95% block-bootstrap CI of the mean > 0;
DSR >= 0.95 over 580 trials; >= 200 walk-forward trades; holdout pick's holdout Sharpe > 0
and holdout return > 0 at 2x slippage.

STRICTNESS STUDY (diagnostic, not a trial): every config's pre-holdout DSR over 580 is
reported at bars 0.80 / 0.90 / 0.95. The family false-positive rate at each bar is estimated
by NULL_SIMS sign-flip nulls: each day's returns across all configs are multiplied by the same
random +-1, which keeps the configs' correlation and makes every true mean zero. The FPR is
the share of nulls in which at least one config clears the bar.
"""

from __future__ import annotations

STRATEGIES = ("add", "adr", "tsmom")
TIMEFRAMES = {"15m": 15, "1h": 60, "4h": 240}
EXITS = (
    *(("bracket", k, r) for k in (0.5, 1.0, 1.5, 2.0, 3.0) for r in (1, 2, 3, 4)),
    *(("trail", k, 0) for k in (1.0, 2.0, 3.0)),
    ("time", 8, 0),
    ("time", 32, 0),
)
COST_TIERS = ("taker", "maker_in")
TAKER = {"fee": 0.0005, "half_spread": 0.0001, "slippage": 0.0001}
MAKER = {"fee": 0.0002}
SPY_COST = {"fee": 0.0, "half_spread": 0.0001, "slippage": 0.0001}
MAKER_LIVE_BARS = 3
ATR_BARS = 14
TIME_STOP_ATR = 3.0
MAX_HOLD = 200
TSMOM_LOOKBACK_DAYS = 28
SPY_PB_TR_K = 5
SPLITS = {"pre_holdout": ("2020-01-01", "2025-10-31"), "holdout": ("2025-11-01", "2026-10-31")}
FRESH_MONTH = ("2026-11-01", "2026-11-30")
WALK_FORWARD = {"train_start": "2020-01-01", "first_test": "2022-01-01", "step_months": 6}
GO = {"min_wf_sharpe": 1.0, "min_dsr": 0.95, "min_wf_trades": 200}
STRICTNESS_BARS = (0.80, 0.90, 0.95)
NULL_SIMS = 200
N_CONFIGS = len(STRATEGIES) * len(TIMEFRAMES) * len(EXITS) * len(COST_TIERS) + len(EXITS)
PRIOR_PROGRAM_TRIALS = 105
N_TRIALS = PRIOR_PROGRAM_TRIALS + N_CONFIGS  # 580

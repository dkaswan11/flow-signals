"""Frozen pre-registration: close-confirmed S/R and a higher-timeframe trend filter.

Committed 2026-12-01 before either feature was computed on any data or any of these trials
was run. docs/STARTUPIO_RULES.md explains where the ideas come from. They are two generic,
publicly known rules, written and named independently (from the plain-language advice in
a commercial indicator guide). They are not a reconstruction of any proprietary indicator:
no formula, code or output of that product is used.

Rules (definitions in features/srhtf.py):
- `htf_trend`: the last completed week's close vs the 10-week simple moving average of
  completed weekly closes (about 50 sessions). "up" if above, "down" if below, unknown
  (NaN) until 10 weeks exist. Known from the first bar after the week closes.
  SPY weeks are ISO weeks of NYSE sessions; crypto weeks are Monday 00:00 to Sunday 23:59
  UTC (Binance's weekly candle).
- `sr_close_confirm` (SPY, 5-minute bars): the bar tested a support level and closed
  holding it. Some level L in {PDL, prior VAL, prior POC, ORB low, prior-week low} has bar
  low <= L + 0.25 ATR5 (the buffer zone) and bar close >= L (a wick through is not a
  breach; the close decides).

Trials (11 program-wide; 85 before, so 96 after):
1-2. PB-MR with the htf filter: enter only if score >= k AND htf_trend == "up"; k in {4, 5}.
3-4. PB-TR with the htf filter, the same way; k in {4, 5}.
5-6. PB-MR with item 2 ("within 0.25 ATR5 of a support") replaced by `sr_close_confirm`;
     k in {4, 5}.
7.   Standalone S/R bounce on SPY: in the MR window, enter on a `sr_close_confirm` bar
     close (next 1-minute open), PB-MR exits (target sVWAP, MR stop, 90-minute stop).
8-9. ADR V7 (adr_2sd_tv) on BTCUSDT/ETHUSDT, taking only labels that agree with
     htf_trend (longs if "up", shorts if "down").
10-11. ADD v4.0 (add_v4_tv), the same way. The indicator runs as published (its
     internal trade state is unchanged); the filter only drops labels, as a trader would.

Everything else is reused unchanged: the confluence engine, costs (us_equity SPY 1x/2x),
nogate, the sizer, walk-forward (k picked per anchored train window) and holdout
(2025-12-01..2026-11-26, run once) from preregister.CONFLUENCE; the ADR/ADD data,
splits, costs and GO checks from preregister_adr / preregister_add.

GO bars (all must hold):
- SPY add-ons (1-6): holdout net Sharpe (1x) above the same playbook without the change
  (same k-selection and gate), above 0, and walk-forward OOS DSR >= 0.95 over N_TRIALS.
- Standalone S/R (7): >= 100 walk-forward OOS trades, holdout net Sharpe above 0 and above
  the VWAP-fade baseline's holdout Sharpe, and OOS DSR >= 0.95.
- Crypto filters (8-11): ADR's 7 GO checks on the filtered rule at lowcost, with "beats the
  baseline" meaning a net Sharpe above the unfiltered rule's. As a filter it must pass on
  both symbols.
Verdict per rule: KEEP (the standalone S/R passes), KEEP-AS-FILTER (an add-on or crypto
filter passes), DROP otherwise.

Not tested, and why:
- An oscillator "oversold" point: PB-MR already has VWAP z <= -1, so it adds nothing new.
- Fed balance-sheet regime gate: too slow for intraday playbooks. A note in
  NEXT_RESEARCH.md only.
- Scanner, themes, shapes and the other panes: there is no public rule to implement.
"""

from __future__ import annotations

HTF = {"weeks": 10}
SR = {"buffer_atr": 0.25, "levels": ("pdl", "prior_val", "prior_poc", "orb_low", "pwl")}
K_GRID = (4, 5)
GATE = "nogate"
CRYPTO_RULES = {"adr": "adr_2sd_tv", "add": "add_v4_tv"}

SRHTF_TRIALS = (
    ("mr_htf_k4", "SPY"),
    ("mr_htf_k5", "SPY"),
    ("tr_htf_k4", "SPY"),
    ("tr_htf_k5", "SPY"),
    ("mr_sr_k4", "SPY"),
    ("mr_sr_k5", "SPY"),
    ("sr_bounce", "SPY"),
    ("adr_htf", "BTCUSDT"),
    ("adr_htf", "ETHUSDT"),
    ("add_htf", "BTCUSDT"),
    ("add_htf", "ETHUSDT"),
)
PRIOR_PROGRAM_TRIALS = 85
N_TRIALS = PRIOR_PROGRAM_TRIALS + len(SRHTF_TRIALS)  # 96
GO = {"min_dsr": 0.95, "sr_min_trades": 100}

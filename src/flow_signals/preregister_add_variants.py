"""Frozen pre-registration: the ADD improvement round (BRIEF_2026-12-01 ADDENDUM + ADDENDUM 2).

Committed 2026-12-01 before any variant was computed or scored. Known when this was written:
plain ADD v4.0 (DROP: gross about 0, net -13 to -14 bp/trade, stops 17-23 bp vs a ~14 bp
round trip), ADR V7 (DROP), and the weekly-trend/S-R rules (DROP; PB-TR + weekly trend
was the closest call). Variant (d) is included *because* it was the closest call; that is
disclosed. Funding-rate files were checked for existence only, no values read.

The diagnosis is that costs swamp a near-zero gross edge on tight stops. Variants (a)-(c)
attack the cost-to-stop ratio directly; (d)-(h) are context gates. Each changes ONE thing
versus plain ADD v4.0 (add_v4_tv, author defaults, candle-signed delta, BTC + ETH perps),
so its effect can be attributed. 8 variants, counted as 8 trials (each is scored as one
pooled BTC/ETH 50/50 book): 96 -> 104 program-wide.

Variants:
(a) add_5m   ADD logic unchanged on 5-minute bars (UTC-aligned, aggregated from 1m; delta =
             sum of the 1m candle-signed deltas inside the bar, which is what
             requestUpAndDownVolume("1") gives on a 5m chart). All bar counts as published
             (50-bar percentiles, 60/30/10-bar waits). Trades simulated on 5m bars.
(b) add_15m  The same on 15-minute bars.
(c) add_minstop  1m ADD with the stop widened to at least 4x the lowcost round-trip cost
             (4 x 14 bp = 56 bp from the signal close) when the script's stop is closer;
             target stays 2R from the (widened) stop.
(d) add_maker  1m ADD with maker execution. Buy (sell) limit at the signal close, live for
             the next 5 bars; it fills only if a bar trades strictly through it (low < limit
             for a buy): the risk-averse queue model, no fill on a touch. Unfilled -> no
             trade. Stop and target are the script's levels. The target is a resting maker
             limit that fills only when traded strictly through; the stop and time exit are
             taker. The fill bar can be stopped out (stop checked first) but not take
             profit. Fees: maker 0.02% (Binance USD-M regular tier), no half-spread or
             slippage on maker fills; taker legs as lowcost.
(e) add_trend_breakout  1m ADD labels kept only with a higher-timeframe breakout gate: longs
             if the weekly trend is up (preregister_srhtf htf_trend) AND the last completed
             UTC day closed above the high of the day before it; shorts mirror (weekly down
             AND the last day closed below the prior day's low). The startup.io-style
             "breakout + weekly trend" context, applied as a gate on labels.
(f) add_sweep_pd  The author's discretionary "sweep context" made mechanical: keep a long
             only if its sweep extreme (the stop anchor) traded below the prior UTC day's
             low and the signal close is back above that low (a swept and reclaimed daily
             level); shorts mirror with the prior day's high.
(g) add_balance  Regime: trade only on days that open in balance, i.e. the UTC day's first
             1m open is inside the prior UTC day's high-low range (the author: "best
             utilized during balanced auction conditions").
(h) add_funding  Positioning gate from Binance's public funding rates: keep a long only if
             the last funding rate settled before the signal is <= the median of the
             previous 90 settlements (longs not crowded); shorts only if >= that median.

Not used: GEX (no free crypto GEX history; Deribit snapshots only go forward), open
interest (Binance metrics history starts late 2021, a shorter sample), session slices (the
13:00-16:00 PT block was found post hoc on ADR and ADD, so it is excluded).

Costs: lowcost (0.05% taker + 1 bp half-spread + 1 bp slippage per side) for all except
the taker legs and maker legs of (d) as above; 2x slippage stress; us_retail reported.

Samples:
- Pre-holdout 2020-01-01..2025-10-31; held-out final period 2025-11-01..2026-10-31, scored
  ONCE (all variants' holdout numbers are computed in the same single run; only the
  pre-chosen pick decides the verdict).
- Walk-forward over the pre-holdout period: anchored train from 2020-01-01; 6-month test
  blocks from 2022-01-01 (the last block ends 2025-10-31). In each train window pick the
  variant with the highest pooled net Sharpe (daily, 365); if that Sharpe <= 0, stay flat
  for the block. The concatenated test blocks are the walk-forward OOS series.
- Holdout pick: the same rule on the whole pre-holdout period.

GO (all must hold, else DROP):
1. walk-forward OOS pooled net Sharpe >= 1.0 and its 95% block-bootstrap CI of the mean
   daily return > 0;
2. DSR of the walk-forward OOS series >= 0.95 over N_TRIALS (family = the 8 variants'
   pre-holdout pooled per-day Sharpes, variance floored at 1/n);
3. >= 200 walk-forward OOS trades;
4. the holdout pick's holdout pooled net Sharpe > 0, and its holdout net return > 0 at 2x
   slippage.
Forward paper test whatever the verdict: the top 2 variants by pre-holdout pooled net
Sharpe are added to the ADD paper ledger next to plain add_v4_tv.
"""

from __future__ import annotations

VARIANTS = (
    "add_5m",
    "add_15m",
    "add_minstop",
    "add_maker",
    "add_trend_breakout",
    "add_sweep_pd",
    "add_balance",
    "add_funding",
)
BAR_MINUTES = {"add_5m": 5, "add_15m": 15}
MIN_STOP = {"round_trip_multiple": 4.0, "round_trip_cost": 0.0014}  # 56 bp
MAKER = {"fee": 0.0002, "live_bars": 5}
FUNDING = {"lookback_settlements": 90}
FUNDING_SOURCE = "https://data.binance.vision/data/futures/um/monthly/fundingRate/{sym}/"

SPLITS = {
    "pre_holdout": ("2020-01-01", "2025-10-31"),
    "holdout": ("2025-11-01", "2026-10-31"),
}
WALK_FORWARD = {"train_start": "2020-01-01", "first_test": "2022-01-01", "step_months": 6}
GO = {"min_wf_sharpe": 1.0, "min_dsr": 0.95, "min_wf_trades": 200}
FORWARD_TOP_N = 2

PRIOR_PROGRAM_TRIALS = 96
N_TRIALS = PRIOR_PROGRAM_TRIALS + len(VARIANTS)  # 104

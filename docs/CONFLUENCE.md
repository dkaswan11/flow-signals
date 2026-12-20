# Confluence playbooks — frozen rules

Frozen 2026-11-27 before any intraday data was fetched. Constants: `preregister.CONFLUENCE`.
Full spec: ai-memory `projects/flow-signals/confluence-framework-spec.md` (modeled on @IncomeSharks' public
description of his stack; his win rates are self-reported and posted after the move).

GEX is a **gate and sizer, never a trigger**. Equal-weight count of confluences with a fixed threshold k.
Decide at a 5-minute bar close and fill at the next bar open. Long/flat SPY.

## PB-MR (positive gamma, mean reversion), active 10:00–15:00, one point each
1. VWAP z ≤ −1.0
2. within 0.25 ATR5 of a support (PDL, prior VAL/POC, ORB low)
3. RVOL < 1.5
4. 15-min tick-rule CVD z ≥ 0
5. 15-min structure not down
6. VIXY return since the prior bar ≤ 0

Target sVWAP; stop entry − max(0.5 ATR5, distance to the level + 0.1 ATR5); time stop 90 min or 15:55.

## PB-TR (negative gamma, breakout), active 10:00–14:30, one point each (item 1 mandatory)
1. 5-min close above the 30-min ORB high
2. VWAP z > 0 and VWAP slope up
3. RVOL ≥ 1.5
4. CVD z ≥ 1
5. 15-min structure up
6. price above PDH or the prior POC

Stop: the nearer of the ORB midpoint and sVWAP, at least 0.5 ATR5. Exit: trail at sVWAP on a 5-min close, a 2R target, or 15:55.

## Grid (12 trials, all reported)
Playbook {MR, TR} × k {4, 5} × gate {gex: prior-close SqueezeMetrics GEX sign; nogate: both playbooks always on; vix: VIX < 20 → MR, ≥ 20 → TR}.

## Sizing and limits
Risk 0.25% of equity per trade, capped at 1× notional. Multipliers: GEX percentile (0.5 / 0.75 / 1), VIX > 30 ×0.5, OPEX ×0.5.
Max 1 position and 2 entries a day. Daily loss 1% → done for the day; weekly loss 3% → pause.
Kill switch. Flat by 15:55 (12:55 on half days). If a stop and a target hit in the same minute, the stop fills first, at the stop − 1 bp.

## Validation
Anchored walk-forward: train from 2016, test 6-month blocks 2018 → 2025-11. Only k is chosen in train.
One untouched holdout, 2025-12-01 → 2026-11-26, run once.
Guards: deflated Sharpe, PBO (CSCV), drop-one ablation, placebo gate shuffle (500×), a k ± 1 / ORB 15-30-60 neighborhood check, and by-year PnL.
Baselines: buy-and-hold, ORB-only, VWAP-fade-only, no-gate, VIX gate, random entries.
GO bars are in the spec §4.7. The forward paper test must be ≥ 60 sessions. Real money is David's decision only.

## Candidate item tested: ADR V7 (2026-11-30, DROP)
`adr_long`: an ADR V7 2SD long (Oncha1nd's script, author defaults, candle-signed delta) confirmed on SPY 1-minute bars inside the 5-minute decision bar. It is added as a 7th equal-weight PB-MR item, ungated, with k in {4, 5} picked by the same walk-forward. Code: `studies/adr_confluence.py`; frozen in `preregister_adr.CONFLUENCE_ADR`.

Result:
- Fires on 1,593 of 213,075 decision bars.
- Walk-forward Sharpe −7.01 vs −6.92 without the item.
- Holdout Sharpe −7.08 vs −7.30. It is still negative, so it fails the bar.

It is not added to the framework. Details: docs/ADR.md.

## Candidate item tested: ADD v4.0 (2026-12-01, DROP)
`add_long`: an Axum ADD v4.0 long (sweep and reclaim of the secondary-delta low; author defaults; candle-signed delta) confirmed on SPY 1-minute bars inside the 5-minute decision bar. It is added as a 7th equal-weight PB-MR item, ungated, with k in {4, 5}. Code: `studies/add_confluence.py`; frozen in `preregister_add.CONFLUENCE_ADD`.

Result:
- Fires on 3,229 of 213,075 decision bars.
- Walk-forward Sharpe −7.08 vs −6.92 without the item.
- Holdout Sharpe −7.53 vs −7.30. It fails the bar.

It is not added to the framework. Details: docs/ADR.md.

## Candidate add-ons tested: weekly trend filter and close-confirmed S/R (2026-12-01, DROP)
These are generic rules (`htf_trend`, `sr_close_confirm`), frozen in `preregister_srhtf` and implemented in `features/srhtf.py`. Ungated, k ∈ {4, 5}, picked by the same walk-forward.

Holdout net Sharpe, with the add-on vs without:
- PB-MR + weekly trend up: −6.31 vs −7.30.
- PB-TR + weekly trend up: −0.15 vs −0.77.
- PB-MR with item 2 replaced by the close-confirmed S/R test: −8.51 vs −7.30.

All three fail the bar (holdout above 0, DSR ≥ 0.95). The filter cuts trades without improving gross profit per trade. Nothing is added to the framework. Details: docs/STARTUPIO_RULES.md.

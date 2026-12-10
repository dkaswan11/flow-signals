# Round 2 PRE-HOLDOUT DECISION (written before the stock holdout is scored)

Written 2026-12-05 ~12:00 ET from the primary-24 discovery results (`results_r2\stocks_discovery_primary24_*`).
The holdout (daily 2025-06-01..2026-12-01, 60m 2026-06-01..2026-12-01) has not been run. The decision
rule below is fixed now; the holdout is scored once afterwards.

## Interpretation disclosed before the holdout

The KEEP bar "beats the universe/equal-weight baseline" did not name the metric. Trade-based rules are
out of the market most days, so their daily mean is naturally below an always-invested basket; the
exposure-matched random baseline already covers return per unit of exposure. I read the universe bar
as **risk-adjusted (walk-forward Sharpe above the equal-weight buy-and-hold Sharpe)** and report the
daily-mean comparison beside it. This reading was chosen after seeing discovery results, so the strict
reading (daily mean above equal-weight) is reported too; under the strict reading every trade-based
row fails.

## Status entering the holdout (primary 24)

| Row | Walk-forward bars | Status |
|---|---|---|
| H2 R5 X0.25% POS0.5 first pink | CI > 0, beats random p90 (353 vs 194 bp), Sharpe 1.54 > EW 0.99, lag-1 +209 (59%), 2x +336, DSR(N2) 0.929, plateau flat | **all walk-forward bars pass** -> KEEP if the holdout is > 0 at 1x and 2x with >= 30 trades |
| H10 theme-gated R5 | CI > 0, beats random p90, Sharpe 1.49 > 0.99, lag-1 +414, 2x +567, DSR(N2) 0.80 | all but DSR -> forward candidate if holdout > 0 (NEEDS_DECISION) |
| H10 hold while theme_hot | Sharpe 1.34 > 0.99, DD -20% vs -99%, DSR 0.81 | all but DSR (overlay) |
| H2 R1 / R1b, H10 R1 / R1b | Sharpe 0.77-0.93 < 0.99 (R1 CI > 0) | DROP |
| H1a-c, H1L, H1d (long and short) | CI spans 0 and/or below random p90 and EW Sharpe; alignment lowers bp/trade vs the 60m trigger alone | DROP |
| H3 ranking | loses to 60-day momentum ranking | DROP |
| H4 F1 / F2 / F3 | Sharpe 1.10 / 1.12 / 0.97 vs 0.99, far lower mean; DSR 0.30 / 1.0 / 0.99 | F2 passes Sharpe and DSR but trails EW on mean and the bar needs both overlays to beat EW risk-adjusted AND exposure-matched: reported, not forwarded |
| H5 magnitude | Mountain change -> larger moves (+0.28 ATR at 20 bars, CI > 0); squares -> slightly higher RV | weak options lead, no trade |
| H6 meta-label | logit 332 vs take-all 277 vs random-take p90 329 (marginal); tree fails | DROP (margin too thin) |
| H9 60m entry timing | per trade better (62-100 vs 31 bp) but misses winners | descriptive; no verdict change |

## Forward paper test rule (fixed now)

Forward-test at most two: (1) H2 R5 on the primary 24 if its holdout is > 0 at 1x and 2x with >= 30
trades; (2) H10 theme-gated R5 if its holdout is > 0 (all-but-DSR: recorded under NEEDS_DECISION).
Otherwise no forward ledger. No parameter changes after the holdout.

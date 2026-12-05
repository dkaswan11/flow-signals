# Startup.io confluence study (Bravo, Echo, Mountain): results

No live use without David. Paper only, offline analysis of David's own TradingView exports.
Preregistration: `docs/STARTUPIO_PREREGISTER.md` (commit 669e171, frozen before any return).
Context: `docs/STARTUPIO_CONTEXT.md`.

## Summary

RESULTS_SUMMARY

## Data notes (checked before the freeze; `scripts/startupio_structure.py`)

- 10 exports read by position (28 columns). Column 18 ("X Bar 2 Up" header) is X Bar 2 Down; the loader
  names columns by position and refuses any other width.
- Polarity: the author's inverted-label map holds on every file. Flow Value rises at 98.1-99.6% of
  Negative Cross events (Echo blue) and at 0-1.4% of Positive Cross events (Echo pink).
- Up Square sits at 0.77-0.91 of the 20-bar range (bearish, above the candle); Down Square at 0.17-0.25.
- **Pivot stamping: Continuation diamonds are NOT stamped on the pivot bar.** The diamond bar is the
  low of a centered 3-10 bar window 0-0.8% of the time (random bars: 6-7%), and the swing extreme sits
  2-5 bars before the diamond in about 70% of cases. The diamond prints on a confirming bar, so a
  next-open entry does not borrow the future from pivot confirmation. Triangles are past-only new
  highs/lows. Repainting across exports is a separate question (see the repaint check).
- Dynamic Support changes only on Continuation Up bars and sits 0.3-2.5% (median by file) below that
  bar's low: an offset level known at the signal bar.
- Flow Level is not a binning of Flow Value (level 0 spans Flow Value -20..+24 on SPY 1D); the
  Research Bot note's "binning" statement is wrong; the context file is right.
- Layer overlap (SPY 1D, state correlations): Bravo blue live vs Flow Value > 0 0.68, Bravo vs Echo Bull
  live 0.54, Mountain >= 3 vs Echo Bull live 0.08. A Continuation Up lands within 3 bars of an Echo blue
  78% of the time. "Double blue" is mostly one momentum signal seen twice; Mountain is the most
  independent layer.
- Down Circle sits mid-range (0.56 of the 20-bar range on SPY 1D), so its "bullish" label is weak;
  kept per the author map.
- Quirks handled as briefed: warm-up (250 bars), last 3 sessions never scored, crypto daily from
  2018-01-01, gaps not interpolated, BATS volume unused, crypto shorts excluded, crypto 1H exploratory.

## Method (as preregistered)

- Execution: signal at the close, entry at the next bar's open; stop-first; gaps at the open; costs on
  every fill (ETF 2 bp/side + 0.3%/yr borrow on shorts; crypto 7 bp/side primary, Coinbase US retail
  0.90%/side reported for the holdout).
- Stage A: 5,046 entry configs (444 long 1D / 432 long 1H / 255 short entries x instruments) with the
  2 ATR / 2R / 20-bar exit. Stage B: the union of each walk-forward fold's top-20 entries x 83 exits +
  57 management variants (long; 81 + 51 short). Author family R1-R5 (+ weekly filter) with their own
  exits, and the five central author entries x the Stage B grid.
- Selection per scope, the same inside every walk-forward train window: best train Sharpe among the
  top-K entries' Stage B variants (>= 30 trades), flat if <= 0.
- Trials: frozen 52,206 this round; evaluated 109,474 (fold unions widen Stage B); DSR uses the
  cumulative 110,054 (580 before).

RESULTS_BODY

## Repaint check (to run when David exports again)

    python scripts/startupio_repaint_check.py <older.csv> <newer.csv>

It compares closed bars only, lists per signal the bars that differ, flags that appeared late (the
repaint signature) or disappeared, the max numeric difference, and exits 1 if any flag changed.

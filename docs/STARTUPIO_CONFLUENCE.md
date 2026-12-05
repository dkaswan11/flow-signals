# Startup.io confluence study (Bravo, Echo, Mountain): results

No live use without David. Paper only, offline analysis of David's own TradingView exports.
Preregistration: `docs/STARTUPIO_PREREGISTER.md` (commit 669e171, frozen before any return).
Context: `docs/STARTUPIO_CONTEXT.md`.

## Summary

**Verdict: DROP. 0 of 38 finalists clears the frozen bars.** No Startup.io signal or combination
(Bravo, Echo, Mountain, the author's R1-R5, weekly filter, the exit grid and signal-driven management)
survives walk-forward + one-shot holdout + Deflated Sharpe at the program's cumulative trial count
(110,054) + the best-of-N null + the lag test + the exposure-matched baseline. The pre-holdout decision
was recorded (commit 8be050f) before the holdout was scored once.

- **ETFs (SPY/QQQ/IWM), daily and hourly, long and short:** the search winners do not beat chance.
  Best-of-N null p = 0.12 (1D long), 0.99 (1D short), 0.16 (1H long), 0.09 (1H short). Walk-forward
  OOS: 1D long -9.5 bp/trade, 1D short -42.8, 1H long +5.2 (CI spans 0), 1H short -5.3. The author's
  R1-R5 on ETFs sit near zero net in discovery; R1 double blue earns less than random entries with the
  same exposure.
- **Crypto daily (BTC/ETH) is the one interesting near miss.** The R-family pick (best author config in discovery:
  (R5 strong breakout above Dynamic Resistance, X = 0.25%, close in the top half, exit at the first pink)
  ) made +204 bp/trade over the WF blocks (119 trades, Sharpe 1.16, CI > 0; re-picked per fold +201 bp), null p = 0.005,
  survives a 1-bar delay (+195 bp), beats exposure-matched random entries, and the holdout (BTC -38%,
  ETH -55% buy-and-hold) was still +74 bp/trade (52 trades; +60 at 2x costs). It fails the one bar
  that guards against a 110k-trial search: DSR 0.008 (needs 0.90). At Coinbase US retail fees (0.90%
  a side) the holdout is -92 bp/trade. Treat it as a hypothesis for a NEW preregistered round, not a
  result.
- **Lag / look-ahead:** no sign of borrowed future information in the honest test: results at a 1-bar
  delay keep most of the k = 0 edge where there is one, and the Continuation diamonds print 2-5 bars
  after the swing (not on it). Entering at the signal bar's OPEN (k = -1, impossible live) is always
  much better: the signals fire on the bar that already made the move.
- **Exits and management:** on OOS data the stop families tied to structure (Dynamic-level stop, level
  ratchet, swing stop) helped crypto longs most (+76..+126 bp/trade vs a plain 2 ATR / 2R); fixed
  holds and fixed % stops hurt. Exiting on the author's counter-signals (any pink, square, circle,
  Mountain drop) HURT longs (-56..-80 bp/trade vs plain) but helped ETF shorts; adding/holding through
  TP on a fresh same-side diamond helped longs. None of this rescues an entry.
- **The layers overlap:** "double blue" (Bravo + Echo) is largely the same momentum signal twice
  (state correlation 0.54-0.68); Mountain is the most independent layer, and it did not add a robust
  edge either.
- **TPC-1:** nothing is KEEP, so there is no proposal to plug into TPC-1. No live use without David.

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

## Ranked table (all finalists; sorted by walk-forward OOS Sharpe; costs net; holdout scored once)

IS = full discovery; WF = anchored walk-forward OOS (scope picks: the pick re-chosen in every train
window; named author rows: fixed config over the same blocks); lag = mean net bp/trade over the WF period
with entry delayed by k bars (k = -1 is a look-ahead diagnostic). Verdict lists every failed bar.
Crypto US-retail holdout results are in `reports/startupio_finalists.csv`.

Cumulative trials used for DSR: 110,054

| # | row | spec | IS trades | IS win | IS net bp | IS R | IS PF | IS Sharpe | IS maxDD | WF trades | WF net bp | WF Sharpe | WF CI daily bp | holdout trades | holdout net bp 1x / 2x | DSR | null p | lag bp k=-1/0/1/2 | plateau | verdict |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | eq_1H R-family pick | ((R2, 2, 2), (author_r1b_first)) | 427 | 0.487 | 14.2 | 0.124 | 1.52 | 0.96 | -0.0279 | 314 | 16.68 | 1.169 | [0.255, 4.021] | 29 | -43.13 / -47.13 | 0.0103 | 0.1045 | 35.66/16.68/20.82/17.21 | None | DROP (dsr, null, baseline, holdout) |
| 2 | cr_1D R-family pick | ((R5, 0.0025, 0.5), (author_r1b_first)) | 214 | 0.43 | 315.59 | 0.405 | 2.224 | 1.226 | -0.4382 | 119 | 204.13 | 1.157 | [0.605, 23.56] | 52 | 73.87 / 59.87 | 0.008 | 0.005 | 633.56/204.13/195.13/89.22 | None | DROP (dsr) |
| 3 | eq_1H R1b W3 (exit first pink) | ((R1, 3), (author_r1b_first)) | 1001 | 0.447 | 9.17 | 0.077 | 1.211 | 0.659 | -0.1226 | 654 | 14.05 | 1.119 | [0.281, 6.958] | 98 | -18.2 / -22.2 | 0.0019 | 0.3134 | 31.13/14.05/17.98/17.98 | None | DROP (dsr, null, holdout) |
| 4 | cr_1D_long pick | ((pair, white_bull, dr_break, 3), ((bracket, 1.0, 5.0, 60))) | 75 | 0.427 | 784.57 | 1.483 | 3.889 | 1.714 | -0.2064 | 50 | 253.29 | 0.973 | [-0.234, 15.208] | 17 | 88.18 / 74.18 | 0.5413 | 0.005 | 793.08/488.1/458.33/251.49 | 0.874 | DROP (wf, dsr, baseline, holdout) |
| 5 | cr_1D R1b W3 (exit first pink) | ((R1, 3), (author_r1b_first)) | 187 | 0.385 | 211.32 | 0.288 | 1.6 | 0.729 | -0.7474 | 104 | 200.09 | 0.967 | [-0.308, 19.962] | 45 | 11.83 / -2.17 | 0.0001 | 0.1493 | 395.92/200.09/201.96/197.22 | None | DROP (wf, dsr, null, holdout) |
| 6 | cr_1D R1 W3 (exit both pinks) | ((R1, 3), (author_r1_both)) | 187 | 0.39 | 278.52 | 0.406 | 1.663 | 0.766 | -0.9626 | 104 | 226.28 | 0.937 | [-1.451, 24.689] | 45 | -31.82 / -45.82 | 0.0002 | 0.1741 | 421.32/226.28/235.08/301.91 | None | DROP (wf, dsr, null, baseline, holdout) |
| 7 | eq_1H R2 W3 T3 | ((R2, 3, 3), (author_r1_both)) | 259 | 0.479 | 11.94 | 0.122 | 1.361 | 0.581 | -0.0295 | 200 | 16.83 | 0.862 | [-0.266, 2.897] | 11 | -45.95 / -49.95 | 0.0008 | 0.3085 | 32.33/16.83/22.79/16.55 | None | DROP (wf, dsr, null, baseline, holdout) |
| 8 | cr_1D R5 X0.5% top third | ((R5, 0.005, 0.6666666666666666), (author_r1_both)) | 138 | 0.5 | 450.87 | 0.611 | 2.173 | 1.032 | -0.6609 | 83 | 225.21 | 0.852 | [-2.89, 21.765] | 41 | -76.93 / -90.93 | 0.0019 | 0.0299 | 804.26/225.21/222.78/174.85 | None | DROP (wf, dsr, baseline, holdout) |
| 9 | eq_1H R1 W3 his exit order | ((R1, 3), (author_author_order)) | 1001 | 0.449 | 5.39 | 0.041 | 1.133 | 0.44 | -0.1334 | 654 | 8.59 | 0.785 | [-0.672, 5.031] | 98 | -21.75 / -25.75 | 0.0003 | 0.1692 | 25.09/8.59/13.17/12.87 | None | DROP (wf, dsr, null, baseline, holdout) |
| 10 | cr_1D R1 W3 his exit order | ((R1, 3), (author_author_order)) | 187 | 0.417 | 92.26 | 0.122 | 1.289 | 0.421 | -0.7103 | 104 | 133.59 | 0.689 | [-2.358, 12.146] | 45 | -16.9 / -30.9 | 0.0 | 0.2388 | 326.44/133.59/159.25/142.55 | None | DROP (wf, dsr, null, baseline, holdout) |
| 11 | eq_1H R5 X0.5% top third | ((R5, 0.005, 0.6666666666666666), (author_r1_both)) | 571 | 0.483 | 4.58 | 0.046 | 1.092 | 0.215 | -0.1198 | 363 | 10.51 | 0.537 | [-1.137, 4.13] | 38 | 9.56 / 5.56 | 0.0 | 0.9204 | 58.86/10.51/9.77/16.19 | None | DROP (wf, dsr, null, baseline, holdout) |
| 12 | cr_1D R2 W3 T3 | ((R2, 3, 3), (author_r1_both)) | 51 | 0.314 | 382.55 | 0.358 | 1.759 | 0.488 | -0.4849 | 29 | 109.06 | 0.52 | [-4.852, 13.907] | 13 | -218.83 / -232.83 | 0.0 | 0.3134 | 472.9/109.06/88.77/366.13 | None | DROP (wf, dsr, null, baseline, holdout) |
| 13 | eq_1D R-family pick | ((R5, 0.0025, 0.5), (author_r1_both)) | 654 | 0.515 | 45.38 | 0.157 | 1.429 | 0.376 | -0.2609 | 421 | 56.69 | 0.51 | [0.197, 3.538] | 57 | 2.56 / -1.44 | 0.0046 | 0.0697 | 153.93/56.69/53.9/48.73 | None | DROP (dsr, null, baseline, holdout) |
| 14 | eq_1H_long pick | ((triple, dr_break, mtn_rising5, echo_bull_live), ((bracket, 1.0, 2.0, 60))) | 412 | 0.478 | 19.79 | 0.369 | 1.611 | 1.562 | -0.043 | 285 | 5.22 | 0.497 | [-0.646, 1.88] | 27 | -1.4 / -5.4 | 0.1944 | 0.1642 | 45.58/16.38/13.24/11.3 | 0.849 | DROP (wf, dsr, null, holdout) |
| 15 | eq_1H R1 W3 (exit both pinks) | ((R1, 3), (author_r1_both)) | 1001 | 0.428 | 6.36 | 0.047 | 1.117 | 0.376 | -0.1731 | 654 | 7.24 | 0.487 | [-1.946, 5.64] | 98 | -18.9 / -22.9 | 0.0002 | 0.6716 | 24.31/7.24/10.83/11.12 | None | DROP (wf, dsr, null, baseline, holdout) |
| 16 | eq_1D R3 B10 D10 ER0.3 | ((R3, 10, 10, 0.3), (author_r1_both)) | 7 | 0.286 | -57.67 | 0.089 | 0.843 | -0.049 | -0.0893 | 3 | 627.59 | 0.457 | [0.024, 0.285] | 2 | -213.27 / -217.27 | 0.0 | 0.6418 | 521.46/627.59/669.62/629.16 | None | DROP (train_trades, wf, dsr, null, holdout) |
| 17 | cr_1D R4 square invalidation | ((R4), (author_r1_both)) | 84 | 0.476 | 390.33 | 0.564 | 2.352 | 0.769 | -0.4283 | 50 | 180.34 | 0.45 | [-4.55, 11.207] | 16 | -104.93 / -118.93 | 0.0002 | 0.1343 | 356.57/180.34/88.85/22.24 | None | DROP (wf, dsr, null, lag, baseline, holdout) |
| 18 | eq_1D R5 X0.5% top third | ((R5, 0.005, 0.6666666666666666), (author_r1_both)) | 616 | 0.498 | 37.75 | 0.128 | 1.359 | 0.308 | -0.3053 | 397 | 47.71 | 0.421 | [-0.119, 3.11] | 54 | -21.44 / -25.44 | 0.0014 | 0.2687 | 151.85/47.71/47.11/29.74 | None | DROP (wf, dsr, null, baseline, holdout) |
| 19 | eq_1D R1w W3 (weekly filter) | ((R1w, 3), (author_r1_both)) | 17 | 0.529 | 20.61 | -0.044 | 1.233 | 0.051 | -0.0353 | 9 | 130.73 | 0.329 | [-0.032, 0.223] | 1 | 155.71 / 151.71 | 0.0 | 0.4677 | 118.47/130.73/134.5/113.6 | None | DROP (train_trades, wf, dsr, null, baseline, holdout) |
| 20 | eq_1D R1 W3 (exit both pinks) | ((R1, 3), (author_r1_both)) | 723 | 0.44 | -6.07 | 0.029 | 0.958 | -0.054 | -0.8498 | 456 | 24.27 | 0.219 | [-0.979, 2.62] | 56 | 16.91 / 12.91 | 0.0 | 0.9851 | 67.74/24.27/25.8/34.57 | None | DROP (wf, dsr, null, baseline) |
| 21 | eq_1D R1 W3 his exit order | ((R1, 3), (author_author_order)) | 723 | 0.444 | -11.42 | 0.003 | 0.901 | -0.137 | -0.651 | 456 | 11.67 | 0.138 | [-0.92, 1.721] | 56 | 37.96 / 33.96 | 0.0 | 0.9353 | 54.96/11.67/5.24/15.33 | None | DROP (wf, dsr, null, lag, baseline) |
| 22 | eq_1D R2 W3 T3 | ((R2, 3, 3), (author_r1_both)) | 216 | 0.44 | -13.68 | -0.004 | 0.871 | -0.107 | -0.2077 | 148 | 13.97 | 0.129 | [-0.459, 0.813] | 22 | -91.17 / -95.17 | 0.0 | 0.99 | 64.84/13.97/7.9/25.05 | None | DROP (wf, dsr, null, baseline, holdout) |
| 23 | eq_1D R1b W3 (exit first pink) | ((R1, 3), (author_r1b_first)) | 723 | 0.411 | -13.6 | -0.004 | 0.892 | -0.144 | -0.7166 | 456 | 8.85 | 0.094 | [-1.237, 1.824] | 56 | 42.28 / 38.28 | 0.0 | 0.9751 | 52.33/8.85/4.99/21.02 | None | DROP (wf, dsr, null, baseline) |
| 24 | eq_1D R4 square invalidation | ((R4), (author_r1_both)) | 317 | 0.448 | -10.63 | 0.004 | 0.903 | -0.076 | -0.4697 | 202 | 12.65 | 0.094 | [-0.754, 1.144] | 23 | -16.7 / -20.7 | 0.0 | 0.9851 | 37.55/12.65/23.69/33.48 | None | DROP (wf, dsr, null, baseline, holdout) |
| 25 | eq_1D_long pick | ((filter, oversold, mtn_gt0), ((bracket, 1.5, 2.0, 60))) | 78 | 0.59 | 161.88 | 0.735 | 2.854 | 0.657 | -0.0505 | 111 | -9.46 | 0.028 | [-0.598, 0.705] | 11 | 85.86 / 81.86 | 0.2208 | 0.1194 | 205.45/145.9/124.0/157.13 | 0.788 | DROP (wf, dsr, null, baseline, holdout) |
| 26 | cr_1H R1 W3 (exit both pinks) | ((R1, 3), (author_r1_both)) | 456 | 0.314 | -24.04 | -0.184 | 0.672 | -2.538 | -0.5713 | 0 | 0.0 | 0.0 | [0.0, 0.0] | 305 | -15.57 / -29.57 | 0.0 | 0.8259 | 0.31/-24.04/-24.14/-24.64 | None | DROP (wf, dsr, null, lag, baseline, exploratory (crypto 1H never KEEP), holdout) |
| 27 | cr_1H R1b W3 (exit first pink) | ((R1, 3), (author_r1b_first)) | 456 | 0.32 | -11.36 | -0.098 | 0.813 | -1.393 | -0.3516 | 0 | 0.0 | 0.0 | [0.0, 0.0] | 305 | -17.69 / -31.69 | 0.0 | 0.3333 | 13.06/-11.36/-13.33/-8.28 | None | DROP (wf, dsr, null, lag, exploratory (crypto 1H never KEEP), holdout) |
| 28 | cr_1H R1 W3 his exit order | ((R1, 3), (author_author_order)) | 456 | 0.327 | -14.61 | -0.115 | 0.75 | -2.04 | -0.3458 | 0 | 0.0 | 0.0 | [0.0, 0.0] | 305 | -21.59 / -35.59 | 0.0 | 0.2189 | 9.61/-14.61/-13.23/-7.69 | None | DROP (wf, dsr, null, lag, baseline, exploratory (crypto 1H never KEEP), holdout) |
| 29 | cr_1H R2 W3 T3 | ((R2, 3, 3), (author_r1_both)) | 57 | 0.333 | -40.71 | -0.22 | 0.425 | -2.308 | -0.1311 | 0 | 0.0 | 0.0 | [0.0, 0.0] | 36 | -16.57 / -30.57 | 0.0 | 0.9254 | 12.48/-40.71/-39.67/-36.14 | None | DROP (wf, dsr, null, lag, baseline, exploratory (crypto 1H never KEEP), holdout) |
| 30 | cr_1H R3 B10 D10 ER0.3 | ((R3, 10, 10, 0.3), (author_r1_both)) | 26 | 0.231 | -49.64 | -0.311 | 0.552 | -1.059 | -0.0726 | 0 | 0.0 | 0.0 | [0.0, 0.0] | 21 | -14.84 / -28.84 | 0.0 | 0.5572 | -48.01/-49.64/-29.6/-16.17 | None | DROP (train_trades, wf, dsr, null, lag, baseline, exploratory (crypto 1H never KEEP), holdout) |
| 31 | cr_1H R4 square invalidation | ((R4), (author_r1_both)) | 186 | 0.29 | -19.18 | -0.151 | 0.657 | -1.805 | -0.181 | 0 | 0.0 | 0.0 | [0.0, 0.0] | 130 | -17.75 / -31.75 | 0.0 | 0.6169 | 6.96/-19.18/-15.9/-23.62 | None | DROP (wf, dsr, null, lag, baseline, exploratory (crypto 1H never KEEP), holdout) |
| 32 | cr_1H R5 X0.5% top third | ((R5, 0.005, 0.6666666666666666), (author_r1_both)) | 252 | 0.329 | -15.25 | -0.118 | 0.798 | -1.087 | -0.3089 | 0 | 0.0 | 0.0 | [0.0, 0.0] | 167 | 1.38 / -12.62 | 0.0 | 0.1045 | 72.23/-15.25/-16.42/-21.09 | None | DROP (wf, dsr, null, lag, baseline, exploratory (crypto 1H never KEEP), holdout) |
| 33 | cr_1H R-family pick | ((R5, 0.01, 0.6666666666666666), (author_r1b_first)) | 218 | 0.372 | 0.68 | -0.005 | 1.013 | 0.056 | -0.1566 | 0 | 0.0 | 0.0 | [0.0, 0.0] | 149 | -3.06 / -17.06 | 0.0 | 0.0149 | 95.93/0.68/-17.21/-19.56 | None | DROP (wf, dsr, lag, exploratory (crypto 1H never KEEP), holdout) |
| 34 | eq_1H_short pick | ((pair, white_bear, up_circle, 1), ((level, 2.0))) | 81 | 0.506 | 92.22 | 0.474 | 2.664 | 1.541 | -0.0411 | 43 | -5.34 | -0.122 | [-0.809, 0.695] | 11 | 14.76 / 10.37 | 0.1481 | 0.0945 | -9.08/-5.34/-16.01/-27.96 | None | DROP (wf, dsr, null, lag, baseline, holdout) |
| 35 | cr_1D R1w W3 (weekly filter) | ((R1w, 3), (author_r1_both)) | 10 | 0.4 | 127.98 | 0.576 | 1.315 | 0.073 | -0.3282 | 3 | -201.11 | -0.163 | [-1.396, 0.878] | 1 | -1260.92 / -1274.92 | 0.0 | 0.5572 | -156.96/-201.11/73.53/-382.9 | None | DROP (train_trades, wf, dsr, null, baseline, holdout) |
| 36 | eq_1H R3 B10 D10 ER0.3 | ((R3, 10, 10, 0.3), (author_r1_both)) | 49 | 0.327 | -49.74 | -0.35 | 0.454 | -0.793 | -0.0872 | 31 | -21.35 | -0.312 | [-1.18, 0.58] | 7 | -31.77 / -35.77 | 0.0 | 0.99 | -31.0/-21.35/-16.62/-40.41 | None | DROP (wf, dsr, null, lag, baseline, holdout) |
| 37 | eq_1D_short pick | ((pair, ds_break, pos_cross, 0), ((bracket, 1.0, 1.0, 60))) | 169 | 0.568 | 35.5 | 0.152 | 1.453 | 0.344 | -0.0606 | 101 | -42.78 | -0.388 | [-0.825, 0.113] | 16 | 16.73 / 12.56 | 0.0049 | 0.99 | 127.71/5.07/-12.97/-14.8 | 0.255 | DROP (wf, dsr, null, lag, baseline, plateau, holdout) |
| 38 | cr_1D R3 B10 D10 ER0.3 | ((R3, 10, 10, 0.3), (author_r1_both)) | 8 | 0.25 | -618.97 | -0.366 | 0.111 | -0.408 | -0.348 | 5 | -445.83 | -0.424 | [-2.726, 0.965] | 2 | -592.89 / -606.89 | 0.0 | 0.8706 | -383.91/-445.83/-371.12/-204.47 | None | DROP (train_trades, wf, dsr, null, lag, baseline, holdout) |
| 39 | eq_1H R4 square invalidation | ((R4), (author_r1_both)) | 401 | 0.406 | -11.58 | -0.088 | 0.765 | -0.582 | -0.2096 | 262 | -7.66 | -0.47 | [-2.399, 0.907] | 32 | 0.43 / -3.57 | 0.0 | 1.0 | 5.62/-7.66/-6.46/-7.23 | None | DROP (wf, dsr, null, lag, baseline, holdout) |

## Scopes

- **eq_1D_long**: full pick ((filter, oversold, mtn_gt0), ((bracket, 1.5, 2.0, 60))) (train Sharpe 0.657); WF OOS Sharpe 0.028, 111 trades, -9.46 bp/trade, CI [-0.598, 0.705]; best-of-N null p 0.1194 (null best q50/q90/q99 [0.551, 0.657, 0.762], 9084 configs); PBO 0.392; decay {'pos_before_wf': 0.423, 'pos_in_wf': 0.77, 'pos_in_wf_given_pos_before': 0.878}
- **eq_1D_short**: full pick ((pair, ds_break, pos_cross, 0), ((bracket, 1.0, 1.0, 60))) (train Sharpe 0.344); WF OOS Sharpe -0.388, 101 trades, -42.78 bp/trade, CI [-0.825, 0.113]; best-of-N null p 0.99 (null best q50/q90/q99 [0.553, 0.66, 0.767], 7386 configs); PBO 0.808; decay {'pos_before_wf': 0.176, 'pos_in_wf': 0.173, 'pos_in_wf_given_pos_before': 0.133}
- **cr_1D_long**: full pick ((pair, white_bull, dr_break, 3), ((bracket, 1.0, 5.0, 60))) (train Sharpe 1.714); WF OOS Sharpe 0.973, 50 trades, 253.29 bp/trade, CI [-0.234, 15.208]; best-of-N null p 0.005 (null best q50/q90/q99 [1.014, 1.31, 1.643], 4771 configs); PBO 0.333; decay {'pos_before_wf': 0.529, 'pos_in_wf': 0.628, 'pos_in_wf_given_pos_before': 0.813}
- **eq_1H_long**: full pick ((triple, dr_break, mtn_rising5, echo_bull_live), ((bracket, 1.0, 2.0, 60))) (train Sharpe 1.562); WF OOS Sharpe 0.497, 285 trades, 5.22 bp/trade, CI [-0.646, 1.88]; best-of-N null p 0.1642 (null best q50/q90/q99 [1.281, 1.642, 1.945], 7336 configs); PBO 0.402; decay {'pos_before_wf': 0.523, 'pos_in_wf': 0.782, 'pos_in_wf_given_pos_before': 0.823}
- **eq_1H_short**: full pick ((pair, white_bear, up_circle, 1), ((level, 2.0))) (train Sharpe 1.541); WF OOS Sharpe -0.122, 43 trades, -5.34 bp/trade, CI [-0.809, 0.695]; best-of-N null p 0.0945 (null best q50/q90/q99 [1.239, 1.531, 1.809], 5881 configs); PBO 0.345; decay {'pos_before_wf': 0.549, 'pos_in_wf': 0.133, 'pos_in_wf_given_pos_before': 0.164}
- **R-family eq_1D**: full pick ((R5, 0.0025, 0.5), (author_r1_both)); WF Sharpe 0.453, 387 trades, 49.27 bp/trade
- **R-family cr_1D**: full pick ((R5, 0.0025, 0.5), (author_r1b_first)); WF Sharpe 1.146, 119 trades, 201.33 bp/trade
- **R-family eq_1H**: full pick ((R2, 2, 2), (author_r1b_first)); WF Sharpe 0.381, 230 trades, 6.97 bp/trade
- **R-family cr_1H**: full pick ((R5, 0.01, 0.6666666666666666), (author_r1b_first)); WF Sharpe None, None trades, None bp/trade

## Exit and management families (WF period, first-fold top-K entries)

- **eq_1D_long** (median bp/trade vs plain 2ATR/2R): best mgmt:confirm:add_hold_tp +40.56, swing +31.85, mgmt:confirm:hold_tp +28.71, mgmt:confirm:add +7.79, level +3.8; worst hold -52.35, mgmt:pos_cross:exit_full -55.58, mgmt:any_author:stop_be -56.67, mgmt:mtn_drop1:exit_full -63.36, mgmt:any_author:exit_full -74.83
- **eq_1D_short** (median bp/trade vs plain 2ATR/2R): best mgmt:any_author:exit_full +60.66, mgmt:any_author:stop_be +57.16, pct +47.98, mgmt:down_circle:stop_be +47.45, mgmt:down_square:exit_full +47.19; worst mgmt:oversold:stop_be +1.78, mgmt:confirm:add -9.46, swing -20.43, mgmt:confirm:hold_tp -23.8, mgmt:confirm:add_hold_tp -47.13
- **cr_1D_long** (median bp/trade vs plain 2ATR/2R): best level +125.94, trail_level +112.61, mgmt:confirm:add_hold_tp +109.03, signal +77.92, swing +76.09; worst mgmt:any_author:exit_half -47.93, mgmt:any_author:tp_near -56.04, hold -59.13, pct -76.15, mgmt:any_author:exit_full -80.29
- **eq_1H_long** (median bp/trade vs plain 2ATR/2R): best pct +21.67, signal +7.85, swing +6.22, level +5.25, mgmt:confirm:add_hold_tp +5.25; worst mgmt:up_circle:exit_full -8.09, scaled -8.9, mgmt:any_author:stop_be -9.49, hold -10.56, mgmt:any_author:exit_full -14.79
- **eq_1H_short** (median bp/trade vs plain 2ATR/2R): best scaled +5.7, mgmt:any_author:stop_be +4.81, mgmt:oversold:exit_full +4.57, mgmt:cont_up:exit_full +4.41, mgmt:cont_up:stop_be +4.22; worst signal -4.99, swing -8.69, level -13.27, trail_level -14.15, pct -20.79


## Baselines

Buy-and-hold over the WF period / holdout (total return, Sharpe): SPY 1D +312% (0.52) / +23% (0.67);
QQQ 1D +895% (0.72) / +31% (0.70); IWM 1D +219% (0.40) / +14% (0.41); BTC 1D +233% (0.80) / -38%
(-0.34); ETH 1D +402% (0.91) / -55% (-0.25); SPY 1H +98% (1.43) / -2% (-0.19); QQQ 1H +177% (1.63) /
-9% (-0.55); IWM 1H +67% (0.82) / -5% (-0.47). Exposure-matched random entries and the SMA200 trend
filter are per row in the "baseline" bar; most rows lose to the random entries with the same exposure.

## Multiple testing

- Frozen trial count 52,206; evaluated 109,474 (walk-forward fold unions widened Stage B to 63/55/33/50/43
  entries); DSR at the cumulative 110,054. No row reaches DSR 0.80 (max 0.54, the crypto scope pick).
- PBO (Stage A, CSCV 16): 0.39 (1D long), 0.81 (1D short), 0.33 (crypto 1D), 0.40 (1H long), 0.35 (1H short).
- Selection decay: share of Stage A configs positive before vs inside the WF period was 42% -> 77% (1D
  long, the bull market lifts everything long), 18% -> 17% (1D short), 55% -> 13% (1H short).

## Deviations and notes

- The evaluation needed two fixes after it started, neither touching rules or data: crypto 1H has no WF
  blocks (exploratory rows now use the discovery range for the lag/baseline diagnostics), and numpy
  booleans had been written as strings in the checks (the report treats anything not True as a fail).
- The holdout was also scored for the named author rows R1b and "his exit order" (Addendum 2 asks for
  them as rows); they were not in the frozen finalist list and change no verdict.
- The lag test for scope picks uses the full-discovery pick over the WF period (in-sample for that
  config); for named rows it is genuinely out of sample.
- Crypto 1H (15 months) is exploratory only: all author rules lose there, holdout included.

## Repaint check (to run when David exports again)

    python scripts/startupio_repaint_check.py <older.csv> <newer.csv>

It compares closed bars only, lists per signal the bars that differ, flags that appeared late (the
repaint signature) or disappeared, the max numeric difference, and exits 1 if any flag changed.

# Startup.io confluence round: PRE-REGISTRATION

Frozen before any forward return was computed (only the signal-structure checks in
`scripts/startupio_structure.py` had been run: timing, location and indicator values, no returns).
Code twin: `src/flow_signals/preregister_startupio.py` (grid, constants, trial count). Context:
`docs/STARTUPIO_CONTEXT.md`. Data: David's own exports in `C:\Users\kaswa\dev\trading\data\startupio\`
(never committed). Paper only, offline. Base rate for this program is DROP.

## 1. Why these hypotheses

**What each layer measures (from the official text, the author's posts and the structure checks).**
- *Bravo Momentum Pivots* (Continuation Up/Down, white diamonds, Dynamic S/R) mark momentum turning
  points. The structure check shows the diamond prints on a CONFIRMING bar, 2-5 bars after the swing
  extreme (share of diamond bars that are the low of a centered 3-10 bar window: 0-0.8% vs a 6-7% base
  rate on all 10 files). So it is a *lagging confirmation of a turn*, not a pivot oracle, and a next-open
  entry on it is honest with respect to pivots (repainting is a separate question, see 9).
  Dynamic Support is set on exactly the Continuation Up bars, about 0.3-2.5% below that bar's low: a
  known-at-signal level that can serve as a stop.
- *Bravo Mean Reversion* (squares, X confirmations), *Exhaustion* (triangles) and circles flag
  stretched moves: Up Square sits at 0.77-0.91 of the 20-bar range (bearish), Down Square at 0.17-0.25
  (bullish), triangles are past-only new highs/lows. They are counter-trend warnings.
- *Echo* is a price-velocity oscillator with Bull/Bear mode starts. Flow Value rises at 98-99.6% of
  Negative Cross events (blue = Bull Mode start) and at <=1.4% of Positive Cross events, on all files:
  the author's inverted-label mapping is confirmed and used as-is (no polarity chosen from results).
- *Mountain* is a buy-pressure share (0-100) thresholded into levels 0-4, upward flow only. It is NOT a
  binning of Echo's Flow Value (level 0 spans Flow Value -20..+24 on SPY 1D), so it is a separate input.

**How they should interact (the author's method: bias -> agreement -> levels -> exhaustion).**
Bravo and Echo are both momentum-turn detectors built from price; they agree a lot (Bravo blue live vs
Flow Value > 0: correlation 0.68; Bravo live vs Echo Bull live 0.54; a Continuation Up lands within 3
bars of an Echo blue 78% of the time on SPY 1D). "Double blue" is therefore mostly one signal seen
twice, and its value over a single diamond must be shown, not assumed. Mountain is nearly independent
of Echo mode (0.08) and moderately of Bravo (0.26-0.28): if any layer adds information as a filter, it
is the most likely one. Squares/triangles/circles are opposite-direction tells: as entries they are
mean-reversion bets; as counter-signals inside a trend trade they are exits/tighteners.

**Mechanically sensible combinations (what the grid is built around).**
1. Trend-turn confirmation: a Bravo or Echo bullish event, filtered by a strength state (Mountain >= 2/3,
   rising Mountain, Flow Value > 0, Echo Bull live, close above Dynamic Support or Resistance).
2. Two-source agreement within a short window (pairs with windows 0/1/3 bars; R1 double blue).
3. Pullback-in-trend: a bullish exhaustion/mean-reversion event (Down Square, X down, Up Triangle,
   Oversold) while the trend state is bullish (Bravo blue live, Echo Bull live, Mountain > 0).
4. Breakouts through Dynamic Resistance (R5) and square invalidation as continuation (R4).
5. Mirror shorts for the ETFs (Mountain cannot confirm shorts; level 0 is used only as "no buy flow").

**What would falsify them.** No edge net of costs over exposure-matched random entries; edges that do
not survive walk-forward or the one-shot holdout; the best-of-N null finding the grid's best by chance;
gains that vanish with a one-bar entry delay (look-ahead/repaint); filters that add nothing over the bare
event; author rules no better than their single diamonds. Expect DROP: the earlier startup-style S/R +
weekly trend test and the exits round (best in-sample Sharpe 1.21 -> holdout -0.46) were DROP, and the
Research Bot found no single-signal 10-day edge (SPY Continuation Up +0.19% vs +0.38% baseline).

## 2. Instruments, timeframes, sides, samples

| scope | timeframe | instruments | side | discovery | WF test blocks | one-shot holdout |
|---|---|---|---|---|---|---|
| eq_1D_long / eq_1D_short | 1D | SPY QQQ IWM | long / short | file start+250 bars .. 2024-11-29 | calendar years 2008..2023, 2024-01-01..11-29 | 2024-12-02..2026-12-01 |
| cr_1D_long | 1D | BTC ETH | long (spot) | 2018-01-01 (and +250 bars) .. 2024-11-30 | 2021..2023, 2024-01-01..11-30 | 2024-12-01..2026-12-01 |
| eq_1H_long / eq_1H_short | 1H (RTH, 7 bars/day) | SPY QQQ IWM | long / short | start+250 bars .. 2026-05-29 | half-years 2023H1..2025H2, 2026-01-01..05-29 | 2026-06-01..2026-12-01 |
| cr_1H_long (exploratory) | 1H | BTC ETH | long | start+250 bars .. 2026-05-31 | none | 2026-06-01..2026-12-01 |

- The last 3 sessions of every file (12-02..12-04) are never scored (partial/possibly repainting bars).
- Crypto daily starts 2018-01-01: 2014-2017 Coinbase books were thin (O=L / H=C bars, gaps), not
  tradable at our cost model.
- Crypto shorts: excluded (spot is long-only; no perp funding history in these files).
- Crypto 1H (about 15 months): author-rule family only, reported as exploratory, never KEEP.
- Gaps (2001-09-11..16; crypto 1H 2025-10-25, 2026-05-07/08) are left as is: no interpolation; a
  position simply carries across the gap and gap fills use the next real open.

## 3. Signal atoms (author's polarity map; all known at the close of bar t)

Long events (12): cont_up, white_bull, down_square, xbar_down (X Bar 1 or 2 Down), up_triangle,
down_circle, oversold, dr_break (close crosses above Dynamic Resistance), neg_cross (Echo blue),
fv_up0 (Flow Value crosses above 0), mtn_step_up (level rises), mtn_to_strong (level reaches >= 3 from < 3).
Short events (10): cont_down, white_bear, up_square, xbar_up, down_triangle, up_circle, overbought,
ds_break (close crosses below Dynamic Support), pos_cross (Echo pink), fv_dn0.
Long states (16, +1 on 1D): bravo_blue_live (last Bravo diamond was Continuation Up), echo_bull_live
(last Echo event was neg_cross), fv_pos, fv_hi / fv_lo (Flow Value >= 80th / <= 20th percentile of the
trailing 500 bars), above_ds, above_dr, mtn_gt0, mtn_ge2, mtn_ge3, mtn_eq1..mtn_eq4, mtn_rising5 /
mtn_falling5 (level vs 5 bars earlier); 1D only: weekly_r1_live (section 5).
Short states (9): bravo_pink_live, echo_bear_live, fv_neg, fv_hi, fv_lo, below_ds, below_dr, mtn_zero,
mtn_falling5.

## 4. Entry combinations (Stage A grid)

- single event; pair of events both fired within the last w bars (w in 0, 1, 3; fires on the bar the
  second one prints); event AND state; frozen triples: {cont_up, white_bull, xbar_down, dr_break} x
  {mtn_ge2, mtn_ge3, mtn_rising5} x {echo_bull_live, fv_pos} and neg_cross x {mtn_ge2, mtn_ge3,
  mtn_rising5} x {bravo_blue_live, above_ds}; shorts {cont_down, white_bear, xbar_up, ds_break} x
  {echo_bear_live, fv_neg} x {mtn_zero, mtn_falling5} and pos_cross x {mtn_zero, mtn_falling5} x
  {bravo_pink_live, below_dr}.
- Counts: long 444 (1D) / 432 (1H), short 255.

## 5. Author-rule family (named hypotheses; Addendum 2; always reported out of sample)

- R1 double blue: cont_up and neg_cross both within W bars (W in 0,1,2,3,5), no cont_down/pos_cross since.
- R2: R1 + Mountain level >= T at entry (T in 2,3,4).
- R3 pristine: R1 (W=3) + the prior completed blue run (cont_up to next cont_down) lasted >= B bars,
  the current cont_up is >= D bars after the last cont_down, and Kaufman efficiency ratio over 20 bars
  >= ER (low chop). B, D in 5,10,15; ER in 0.2,0.3,0.4.
- R4 square invalidation: up_square at s and close[s+1] >= low[s] while Bravo blue is live -> signal at
  s+1; position held while blue is live.
- R5 strong breakout: close > Dynamic Resistance x (1+X) with (close-low)/(high-low) >= POS, first bar
  of such a run; X in 0.25%, 0.5%, 1.0%; POS in 2/3, 1/2.
- Each with three author exits: r1_both (both pinks fired since entry), r1b_first (first pink of either
  type), author_order (first of up_square, cont_down/pos_cross, close below Dynamic Support).
- R1w / R2w (1D only): R1/R2 allowed only while the WEEKLY R1 state is live. Weekly bars are resampled
  from daily flags (W-FRI, completed weeks only, usable from the next week's first bar); a true weekly
  chart may differ (approximation, disclosed). weekly_r1_live = weekly cont_up and neg_cross within
  1 weekly bar, no weekly pink since; expires when both weekly pinks have fired.
- Central configs (the note's guesses) also go through the full Stage B grid: R1 W3, R2 W3 T3, R3 B10
  D10 ER0.3, R4, R5 X0.5% POS 2/3.
- Sensitivity only (not a trial): R1 W3 entered at the signal bar's close instead of the next open.
- Not testable here: the third (Tango-type) diamond (only 2-of-2), gold/silver River bands (fills, not in
  the CSV), the theme/news layer (single stocks; our instruments are indexes and crypto).

## 6. Execution, exits, management

- Signal at bar t's close -> enter at bar t+1's open (1H: next bar, including the next day's 09:30).
  One position per config and instrument; signals while in a position are ignored (no pyramiding
  except the frozen management adds). Sizing: 1 unit of notional per instrument; scopes pool the
  instruments' daily returns equally.
- Stops are active from the entry bar; targets from the bar after entry. If a stop and any target can
  both fill in one bar, the stop fills first (a full stop-out even with partial TPs). A gap through a
  level fills at that bar's open. Signal, time and management reactions fill at the next bar's open.
  ATR = Wilder ATR14 at the signal bar. Max hold 60 bars for every exit except fixed holds.
- Stage A baseline exit (frozen): 2 x ATR stop, 2R target, 20-bar time stop.
- Stage B exit grid (83 long / 81 short): holds 1,2,3,5,10,20 bars; signal exits opp_bravo, echo_cross,
  mtn_drop1, mtn_zero (longs only), author_order, r1_both, r1b_first, close_below_level (his stop: close
  below Dynamic Support / above Dynamic Resistance); ATR bracket stops 0.5..3 x ATR x targets 1,1.5,2,3,4,5R;
  level stop (Dynamic Support - 0.25 ATR; shorts Dynamic Resistance + 0.25 ATR; no trade if the level is
  on the wrong side) x 1,2,3R or the opposite Dynamic level; swing stop (lowest low of the last 3/5/10/20
  bars incl. t) x 1,2,3R; fixed % stop (ETF 1/2/3%, crypto 3/5/8%) x 1,2,3R; scaled TP1/2/3 at 1/2/3R
  with splits 1/3-1/3-1/3 or 50-25-25 and the stop to breakeven after TP1, stop 1.5 or 2 ATR; chandelier
  trail 1/2/3 ATR; Dynamic-level ratchet trail (stop = max(2 ATR stop, latest Dynamic Support - 0.25 ATR),
  never loosens).
- Management grid (57 long / 51 short) on the base 2 ATR / 2R / 60-bar trade: counter-signals NEW
  after entry (long: cont_down, pos_cross, up_square, up_circle, mtn_drop1, white_bear, overbought, X Bar
  Up, any of the first five; short mirror without Mountain) x reactions on the FIRST one (exit full, exit
  1/3, exit 1/2, stop to breakeven, stop to the Dynamic level if tighter, take profit at the next whole R
  above the close (min 1R)); same-side confirmations (new cont_up or neg_cross): add 0.5 unit once
  (its own stop = max(original stop, add price - 2 ATR), same target), hold through TP (target 2R -> 3R),
  or both. Each fill costs; adds are separate fills.

## 7. Costs

- ETFs: 1 bp half-spread + 1 bp slippage per side (docs/COSTS.md, exit sweep), $0 commission; shorts
  pay 0.3%/yr borrow per bar held.
- Crypto (primary): the exit sweep's taker tier, 0.05% + 1 bp + 1 bp = 7 bp per side. Reported beside it:
  Coinbase Advanced US entry-tier taker 0.90% per side (docs/COSTS.md), labelled "US retail".
- Stress: all costs x2. Every fill, partial and add is charged.

## 8. Selection, out of sample, multiple testing

- Returns are marked to market every bar and summed per day; Sharpe annualised x sqrt(252) (ETFs) or
  sqrt(365) (crypto) on the scope's equal-weight daily series.
- Selection rule (per scope; the same rule inside every train window and on the full discovery):
  Stage A ranks entries by train Sharpe among those with >= 30 pooled train trades; Stage B evaluates
  the top K = 20 entries x every exit and management variant in train; the pick is the best train
  Sharpe; flat if it is <= 0.
- Walk-forward: anchored; train = discovery start .. the day before each test block; picks are applied to
  the block; the OOS series is the concatenation.
- Named author rows: their own returns in the same blocks (no selection), plus "best R-family config in
  train" through the same anchored walk-forward.
- Finalists for the holdout (frozen now): each scope's full-discovery pick, the five central author
  configs and R1w W3 (each scope where defined), all with their own author exit r1_both, and the R-family
  walk-forward pick of the last train window. The holdout is scored ONCE, after every other number.
- Trial count (frozen): Stage A 5,046 + Stage B 38,240 + author family 1,920 + central author x Stage B
  7,000 = **52,206** this round; cumulative **52,786** (580 before, DECISIONS.md 2026-12-01 17:18).
  Extra configs evaluated only inside walk-forward train windows are counted too; DSR uses the larger
  of the frozen and the evaluated count.
- Deflated Sharpe at the cumulative N with the family variance of per-day Sharpes (floored at 1/n);
  reported at 0.80 / 0.90 / 0.95. PBO by CSCV (16 splits) on each scope's Stage A matrix.
- Best-of-N null: 200 sign-flip draws (one random sign per day shared by every config in the scope),
  the null best = the maximum flipped discovery Sharpe over every evaluated Stage A and Stage B config
  (a superset of what the selection rule could reach: conservative). p = (1 + #null >= real) / 201.
  Per-config shuffled-signal null for finalists: 200 draws moving entry bars at random within the same
  realised-vol tercile, same count, same exit rule.
- Selection decay: share of configs with positive net expectancy in discovery vs in walk-forward OOS.
- Lag test on finalists: entries delayed by k = -1, 0, 1, 2, 3, 5 extra bars (k = -1 enters at the signal
  bar's own open, a look-ahead diagnostic).
- Baselines per instrument/timeframe: buy-and-hold; exposure-matched random entries (200 draws, same
  trade count and holding lengths, non-overlapping, same window); SMA200 trend filter (close > SMA200
  entries with the same holding lengths).
- Regimes on finalists: by year, realised-vol tercile (20-bar), and the bear years 2000-02, 2008, 2020, 2022.

## 9. KEEP / DROP (all required, else DROP)

1. >= 30 train trades; walk-forward OOS: net mean per trade > 0, 95% block-bootstrap CI (5-day blocks,
   2,000 draws) of the daily mean > 0, >= 30 OOS trades.
2. Holdout: net expectancy > 0, still > 0 at 2x costs, >= 30 trades (1D) / >= 60 (1H).
3. DSR >= 0.90 at the cumulative N.
4. Best-of-N null p <= 0.05 (scope picks); shuffled-signal p <= 0.05 (named rows).
5. Lag: k = 1 walk-forward net mean > 0 and >= 50% of k = 0.
6. Walk-forward daily mean above the 90th percentile of the exposure-matched random baseline and
   above the SMA200 trend-filter baseline.
7. Plateau (bracket exits): median train expectancy of the 3 x 3 ATR x R neighbourhood >= 0.5 x the
   chosen point.
Crypto rows also report the US-retail-cost result; crypto 1H is never KEEP. No live use without David.

## 10. Repaint check (later)

`python scripts/startupio_repaint_check.py <older.csv> <newer.csv>` compares two exports of the same
symbol/timeframe on closed bars; late-appearing flags are the repaint signature (non-zero exit code).

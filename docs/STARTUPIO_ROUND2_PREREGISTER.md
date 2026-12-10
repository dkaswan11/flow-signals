# Startup.io ROUND 2: PRE-REGISTRATION

Frozen before any outcome on the new stock exports and before any scoring of these hypotheses.
Code twin: `src/flow_signals/preregister_startupio_r2.py`. Round 1: `docs/STARTUPIO_CONFLUENCE.md`
(DROP, 0/38, PR #26). Ideas ledger: `docs/DAVID_IDEAS.md`. Paper only; no real money without David.

## 1. Why round 1 failed, and why these hypotheses

**What round 1 showed.** (1) The Bravo/Echo diamonds are *late confirmations*: they print 2-5 bars
after the swing, on the bar that already made the move (entering at that bar's own open was always far
better than the honest next open). As pure entry timers on broad ETFs they add nothing: the search
winners did not beat the best-of-N null, and the author's R1-R5 earned less than random entries with
the same exposure. (2) Bravo and Echo largely measure the same momentum (state correlation 0.54-0.68),
so "double blue" is one signal seen twice; Mountain (buy-pressure share) is the most independent layer.
(3) The one near miss was crypto daily, a high-drift, high-volatility market, using a *breakout /
continuation* rule (R5) with a pink-diamond exit; it beat exposure-matched random entries and a falling
holdout, and failed only the Deflated Sharpe bar of a 110k-trial search. (4) Counter-signal exits hurt
longs; structure stops and same-side "add / hold through TP" helped. (5) A 110k-config grid made the
DSR bar unreachable for anything short of an enormous effect.

**What that implies.** The tools describe *trend state* well and *turning points* poorly. So: use them
where trends are persistent and large relative to costs (single high-beta theme stocks, crypto), as
STATE (regime, gate, filter, ranking, sizing) rather than as precise entry timers; check agreement
ACROSS timeframes rather than across two near-duplicate panes on one timeframe (a weekly or daily
state is a slower, more independent read than Echo vs Bravo on the same bars); time the entry on a
lower timeframe (D7a) because the daily diamond is late; test whether events predict SIZE of moves
rather than direction (options use); let a small regularised model choose among proposals; keep the
search SMALL (88 configs) so a real effect can clear DSR.

**What would falsify it.** Alignment that only cuts trades without improving expectancy or drawdown;
results that vanish with a one-bar (or one-HTF-bar) delay; no excess over the equal-weight universe of
the same 24 names (which shares their survivorship bias) or over exposure-matched random entries;
ranking that adds nothing beyond plain 60-day momentum; filters that only work by being out of the
market; the stock holdout negative; theme gate that adds nothing over the universe.

## 2. Biases designed around

- **Survivorship / selection:** the 24 names were chosen today as current theme winners. Absolute
  returns are inflated. Every result is reported as excess over (a) the equal-weight buy-and-hold of
  the same names (same bias) and (b) exposure-matched random entries. Absolute returns are never edge.
- **Burned holdout:** SPY/QQQ/IWM/BTC/ETH round-1 holdouts were scored. Hypotheses on them (H1e, H4 and
  H5 ETF/crypto parts, H7, H9 ETF part) are IN-SAMPLE-INFORMED; at best they become CANDIDATE FOR
  FORWARD, never KEEP; the forward paper period from 2026-12-05 is their out of sample.
- **Cross-sectional dependence:** the names co-move (MSTR/COIN/MARA/IREN track BTC). Statistics use the
  pooled equal-weight DAILY series (date-level), 5-day block bootstrap on dates, and report effective
  independent trades = distinct entry dates.
- **Theme feed:** today's member lists (survivorship); SPAC shells masked before merger dates (in our
  24: QBTS before 2022-08, RGTI before 2022-03, IONQ before 2021-10, OKLO before 2024-05; the exports
  start after these, which the structure check confirms); single-member themes use the H3 fallback;
  pre-inception ETF rows are not live history.

## 3. Data, costs, samples (frozen rules; exact dates in an addendum after the structure check)

- Files read BY POSITION (28 columns; position 18 is X Bar 2 Down); stock files only after
  `stocks\READY.txt` exists. Structure checks (columns, dates, stamps, sessions, polarity, pivot
  stamping) are allowed before scoring; no returns are looked at before this file is committed.
- Warm-up: 250 bars for 60m/4H/1D, 60 bars for 1W. The last 3 sessions are never scored; partial last
  bars dropped; gaps not interpolated; BATS volume unused.
- Costs per side: large-cap stocks 5 bp, small tier (QUBT QBTS RGTI ABCL RXRX IREN MARA VKTX CRSP) 15 bp;
  borrow 0.3%/yr (3%/yr small tier) on shorts; ETFs 2 bp + 0.3%/yr; crypto 7 bp, US retail 0.90% line.
  All results also at 2x costs.
- Stock samples: one-shot HOLDOUT = daily-decision hypotheses from 2025-06-01, 60m-trigger hypotheses
  from 2026-06-01, to the last scored session. Walk-forward: anchored, 6-month test blocks starting at
  the first half-year boundary on/after 2021-01-01 at which >= 8 tickers are past warm-up, ending the
  day before the holdout. The exact block dates, per-ticker usable ranges and effective sample sizes
  are written into an addendum commit after the structure check, before any scoring. If a ticker's
  usable history starts inside the holdout it contributes to the holdout only.
- No-lookahead MTF join: every bar gets a conservative CLOSE time (`mtf.close_times`); a lower-TF
  decision at its bar close sees the latest HTF bar with close <= decision time (`mtf.as_of`); fills
  at the next lower-TF bar's open. Unit tests prove an open HTF bar is never visible.

## 4. States, triggers, exits (frozen)

- S (primary) = Bravo blue live (last Bravo diamond is Continuation Up) AND Echo Bull live (last Echo
  event is Negative Cross) AND Mountain level >= 3. S_light = without Mountain (used only by H1L).
  S_bear = Bravo pink live AND Echo Bear live (shorts; Mountain cannot confirm shorts).
- Trigger on the trigger timeframe: S turns on, or a new Continuation Up / Negative Cross prints while S
  is on (shorts mirror). Entry at the next bar's open of the trigger timeframe.
- Exits (not swept): E1 = first pink (Continuation Down or Positive Cross) on the trigger timeframe,
  filled next open; E2 = E1 plus a Dynamic-level stop (round-1 structure-stop winner). Caps: 120 bars
  60m, 60 bars 4H/1D, 26 bars 1W. Same-side add/hold (D4) is reported as a descriptive variant on H1
  survivors only, not counted and not used for a verdict.

## 5. Hypotheses (14; configs counted in N2)

| ID | Hypothesis (D-ID) | Universe | Configs |
|---|---|---|---|
| H1a | MTF headline (D6): 60m trigger, 4H gate in S (2 TFs) | 24 stocks, long + short | 4 |
| H1b | 60m trigger, 4H + 1D gates (3 TFs) | stocks, L/S | 4 |
| H1c | 60m trigger, 4H + 1D + 1W gates (4 TFs) | stocks, L/S | 4 |
| H1L | H1c with S_light | stocks, long | 2 |
| H1d | Author ladder: 1D trigger, 1W gate | stocks, L/S | 4 |
| H1e | 2-TF 60m trigger + 1D gate (ETF L/S, crypto L) + weekly-from-daily -> 1D (ETF L); in-sample-informed | ETF, crypto | 8 |
| H2 | Pooled daily author entries, round-1 params: R1 W3 (both pinks), R1b W3 (first pink), R5 X0.25% POS 0.5 (first pink) (D2, D5) | stocks | 3 |
| H10 | Theme gate (D3): H2 entries only when theme_hot (next bar); plus hold-while-theme_hot equal-weight | stocks | 4 |
| H3 | Cross-sectional rank, score = Bravo live + Echo live + level/4 + fresh blue within 5 bars; top 3/5 x daily/weekly rebalance long-only + top5-minus-bottom5 weekly; must beat 60-day momentum ranking | stocks | 5 |
| H4 | Filter/sizing on buy-and-hold: F1 hold while S; F2 size 1.0 if level >= 3 else 0.5; F3 hold while Bravo blue live | stocks, ETFs, crypto daily | 9 |
| H5 | Magnitude (options lead): \|close[t+h]-close[t]\|/ATR and RV(h)/RV20 after Bravo diamonds, Echo crosses, Mountain level changes, squares, h = 5, 20, vs non-event bars (date-clustered) | stocks; ETF+crypto | 16 |
| H6 | Meta-label R1b/R5 daily proposals: L2 logistic (C = 1), depth-3 tree; features per `H6_FEATURES` incl. aligned-TF count and theme score; walk-forward, training ends >= 5 bars before the test block (purge/embargo); must beat take-all and a random take with the same rate | stocks | 2 |
| H7 | Crypto daily R1 W3, R2 W3 T3, R4, R5 central, R5 round-1 best (flagged selected); in-sample-informed | BTC, ETH | 5 |
| H9 | D7a: R1b daily signal at day D's close, entered on D+1.. on the first 60m trigger (Continuation Up, Negative Cross, touch of the daily Dynamic Support, close above the first-hour high) within a 1- or 3-day window (8) vs the D+1 open (1); stop = trigger bar's low (open baseline: first 60m bar's low); same E1 exit; report entry price, stop distance, R, fill rate, missed winners | stocks (9), ETFs (9, in-sample-informed) | 18 |

**N2 = 88 configs.** Cumulative program count 110,054 + 88 = **110,142**.
Not counted: H8 OHLCV proxy fidelity (enabler; bars: Flow Value corr >= 0.90, event F1 >= 0.80,
Dynamic Support median error <= 0.5%, Mountain level agreement >= 0.80; generic formulas only, never a
reconstruction of vendor code; terms risk noted; no live use without David), the n = 1..4 alignment
table (descriptive), theme_hot_strict (sensitivity), D4 add/hold (descriptive), D7b intrabar entry
(PARKED: needs live alert logging; it doubles as the repaint check).

## 6. Evaluation and bars (frozen)

- Next-open fills, costs on every fill, stop-first, gaps at the open, as in round 1.
- Per hypothesis: in-sample (discovery), anchored walk-forward OOS, one-shot stock holdout (after a
  committed pre-holdout decision), exposure-matched random baseline (200 draws), equal-weight universe
  buy-and-hold, SMA200 trend hold (H4), 60-day momentum ranking (H3), take-all and random-take (H6).
- Lag test: trigger delayed 1 and 2 bars; HTF information delayed one extra HTF bar (H1).
- DSR: stock scopes at N2 = 88, and the cumulative 110,142 as a stress line; ETF/crypto scopes at the
  cumulative 110,142 (same ideas, same data). Nulls: round-1 sign-flip best-of-N on each hypothesis
  family's choice set, shuffled-signal null per row.
- KEEP only if ALL hold: walk-forward OOS net expectancy > 0 with the date-block CI above 0; holdout net
  > 0 with >= 30 independent trades (>= 60 for 60m-trigger hypotheses); beats the exposure-matched AND
  the universe baseline; survives the 1-bar delay (and the HTF extra-bar lag for H1) and 2x costs; DSR
  >= 0.90 under the rule above; plateau ratio >= 0.5 where a parameter has neighbours. Otherwise DROP.
  If a hypothesis fails only because effective trades < 30, it is labelled THIN (inconclusive), not
  KEEP. In-sample-informed scopes can at best be CANDIDATE FOR FORWARD.
- Forward paper test: the best 1-2 that clear the bars, or clear all but DSR with a plausible rationale
  (recorded under NEEDS_DECISION), get a forward ledger (CSV-drop feed, hidden task, no orders).
- Anything thought of after results is round 3.

## Addendum A (frozen 2026-12-05 ~10:25 ET, after the structure check, before any stock outcome)

- Data: Addendum 7 of the brief - 39 tickers x 1D/60m/4H/1W, full history, SHA-verified. Primary universe = the
  original 24; the 15 extra tickers (SATL ASTS RKLB PL RDW NAUT PDSB SNDK MU AXTI LAES NTSK S CIFR OPEN) are a
  declared extension reported as a second universe ('all39'). No config, bar, N2 or hypothesis changes.
- Stamps: 60m bars open 09:30..15:30 (RTH, 7 per day); 4H session bars open 09:30 and 13:30; 1W bars are stamped
  on the week's first session (Mon, or Tue/Wed after holidays) and treated as closing Friday 16:00 ET.
- Polarity check (Flow Value rising at Negative Cross): median 0.99, minimum 0.875 across files.
- SPAC-shell mask (structure only): drop bars before the first valid date where, within a ticker's first 3
  years, a trailing 40-session window closes entirely within $9-$11 with a median daily range < 1%; valid from
  10 sessions after the last such window. Applied to all timeframes. First valid dates: ASTS 2020-12-30, CIFR 2021-09-09, IONQ 2021-10-07, OKLO 2024-02-09, PL 2021-12-01, QBTS 2022-08-10, RDW 2021-09-17, RGTI 2022-03-08, SATL 2022-01-24.
  The rule did not fire on NAUT, LAES or OPEN (their exports start after any shell period or the trust
  price did not sit in the band); they are used as exported.
- Daily walk-forward blocks: 2021-01-01 .. 2025-05-31 in 6-month blocks (9 blocks); daily holdout 2025-06-01 .. 2026-12-01.
- 60m walk-forward blocks: 2021-07-01 .. 2026-05-31 (10 blocks); 60m holdout 2026-06-01 .. 2026-12-01.
- A ticker enters a multi-timeframe test only from the date all required timeframes have closed bars.

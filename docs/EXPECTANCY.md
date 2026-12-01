# Expectancy: why exits alone can't rescue a signal (and where they help)

*Plain words, for a non-coder. Numbers are from our own tests.*

## The one formula that decides whether a strategy makes money

> **Expectancy per trade = (win rate × average win) − (loss rate × average loss) − costs**

Win rate on its own tells you nothing, and neither does reward-to-risk ("R:R"). Only the whole formula matters:
- A strategy that wins 30% of the time can be very profitable if its wins are big.
- A strategy that wins 70% of the time can lose money if its losses are big.

It's easiest to measure everything in **R**, the amount you risk on a trade (entry to stop). A 2R target means you win twice what you risk.

## ADD v4, with its real numbers

Oncha1nd's ADD script, tested on Binance BTC and ETH perpetuals, 1-minute bars, 2020-2026, about 10,000 trades per coin (docs/ADR.md):

| | BTC | ETH |
| --- | --- | --- |
| Stop distance (median) | 17 bp (0.17%) | 23 bp |
| Target | 2R (34 bp) | 2R (46 bp) |
| Win rate before costs | 34.8% | 34.8% |
| Average result per trade **before costs** | **−0.3 bp** | **+0.6 bp** |
| Round-trip cost (cheapest venue: 0.05% fee each side + spread + slippage) | about 14 bp | about 14 bp |
| Average result per trade **after costs** | **−14.0 bp** | **−13.0 bp** |

**Step 1: before costs it is a coin flip.**
- With a 2R target and a 1R stop, you need to win 1 in 3 trades (33.3%) just to break even, because 1 × 2R = 2 × 1R.
- ADD wins 34.8%. That's a hair above break-even, and some trades end on a time exit rather than at the stop or target.
- Net of that, the edge before costs is about zero: −0.3 and +0.6 bp per trade. The 95% ranges include zero.

**Step 2: costs are a fixed toll on every trade.**
- About 14 bp per round trip, against a 17 bp stop, is a toll of about **0.8R on every single trade**, win or lose.
- A strategy with zero edge before costs pays that toll 10,000 times. That's the whole story of the failure.

## Why changing the stop and target can't create an edge from nothing

If the signal has no information, price after entry is a random walk. On a random walk, a target R times as far away as the stop is hit about **1 time in (1 + R)**:

| Target | Win rate (random walk) | Expectancy before costs |
| --- | --- | --- |
| 1R | 50% | 0.5 × 1 − 0.5 × 1 = **0** |
| 2R | 33% | 0.33 × 2 − 0.67 × 1 = **0** |
| 3R | 25% | 0.25 × 3 − 0.75 × 1 = **0** |
| 4R | 20% | 0.20 × 4 − 0.80 × 1 = **0** |

A wider R:R just trades win rate for payoff, and the product stays the same: zero before costs, minus the toll after. **Exits redistribute an edge; they can't create one.** That's why the 8 ADD variants failed, including 5-6× wider stops. Gross stayed about zero (+0.3 and +3.3 bp per trade on 15-minute bars).

## Where exits *do* help, honestly

1. **They shrink the toll.**
   - Cost is a fixed number of basis points per trade, so a wider stop makes it a smaller share of R. On 15-minute bars ADD's stops were 69-88 bp, so the 14 bp toll became about 0.2R instead of 0.8R.
   - That turns a disaster into a slow leak. It still can't make a zero edge positive.
2. **They let real trends run.**
   - If price really does tend to keep going (momentum), a trailing stop or a far target captures the fat tail of winners.
   - Our one strategy with that property is weekly crypto momentum (TSMOM). It was a near miss: Sharpe 1.40 against buy-and-hold's 0.89, with a deflated Sharpe of 0.93 against a 0.95 bar.
3. **Cheaper fills.** Patient limit orders (maker) halve the fee. But we found the fills you get are the bad ones (adverse selection), which ate the saving for ADD.

## So what did the exits round find?
The results are below.

## Results of the exits round (frozen grid, one harness, 475 configs)

**Frozen and counted.**
- Frozen in `src/flow_signals/preregister_exits.py` (commit dc9ddcf, 17:07 ET) before any config was computed. Harness in 1a13fe0. Every config counts as a trial, so the program total is **580 trials**.
- Reproduce with `python -m flow_signals.studies.exit_sweep`, which writes `reports/exit_sweep.json`.

**One bug, disclosed.**
- In the first run, all 25 SPY configs had zero trades: a timestamp-unit bug mapped every entry onto the last bar.
- It was fixed with a test (c93220a), and the whole sweep was rerun once. The crypto numbers were identical in both runs.
- The buggy report is kept as `reports/exit_sweep_run1_spy_bug.json`.

**Verdict: DROP.** It fails all 4 GO checks. No exit setting turns any of these signals into a robust edge.

| | Result |
| --- | --- |
| Best config before the holdout | weekly crypto momentum (TSMOM), 4-hour bars, stop 3 × ATR, target 3R, patient limit (maker) entries |
| Its numbers, 2020-01..2025-10 | Sharpe 1.21 net; **+242 bp per trade net** (+249 gross); 219 trades |
| Its holdout, 2025-11..2026-10 (one shot) | **Sharpe −0.46**, −5.3% (21 trades) |
| Its fresh month, 2026-11 | no trades: the momentum signal was off all month |
| Its deflated Sharpe (580 trials) | **0.00** as pre-registered (0.42 with the lenient method, see below) |
| Walk-forward (the honest out-of-sample test) | it picked TSMOM 4h, 3 × ATR stop / 2R maker in every block. OOS Sharpe **0.42**, 95% interval of the daily mean −3.2 to +8.6 bp (includes zero), only 162 trades (bar: 200) |

**What each strategy family showed.**
- **ADD:**
  - Even with wider ATR stops and every R:R, gross stays at about zero. The median 15-minute config makes −2 bp per trade before costs.
  - Its best config, ADD on 4-hour bars, made only 2 trades in 6 years.
  - This is the textbook result above: exits can't create an edge.
- **ADR:** every one of its 150 configs is negative even before costs. The 15-minute median is −14 bp per trade gross, on about 1,600 trades.
- **SPY breakout + weekly trend (the startup.io closest call):**
  - Positive before costs in 23 of 25 exit configs (median gross Sharpe 0.63).
  - Positive after costs in **0** of 25. The best, a 1.5 × ATR stop with a 4R target, makes +3.7 bp per trade gross and −0.2 net; its holdout Sharpe is −0.61.
  - A real but tiny edge that costs swallow.
- **Weekly crypto momentum:**
  - The only family where exits produce positive net results: 91 of 150 configs (4-hour bars best).
  - But the best ones failed the holdout, and the walk-forward version is weak.
  - Tight brackets cut trends short. The original rule, which holds until the weekly signal turns off, is still the strongest version we have, and it's the one on forward paper.

## "Are we too strict?" (numbers)
- **Luck benchmark.** With 580 tries on about 5.8 years of daily data, the best of 580 *coin-flip* strategies would be expected to show a Sharpe of about **1.28** by luck alone. Our best config showed **1.21**. That's indistinguishable from the luckiest of 580 coin flips, and its holdout went negative, which is what luck does.
- **Which configs pass at a looser bar:**

| DSR bar | Configs passing (pre-registered DSR) | Configs passing (lenient DSR, diagnostic) | Family false-positive rate (200 null simulations) |
| --- | --- | --- | --- |
| 0.95 (ours) | 0 | 0 | 0% (< 0.5%) |
| 0.90 | 0 | 0 | 0% (< 0.5%) |
| 0.80 | 0 | 0 | 0% here; 0.5% in run 1 |

- **About the two DSR columns:**
  - **Pre-registered:** the pre-registered DSR measures the spread of Sharpe across all 475 configs. Very bad configs (ADR, Sharpe down to −8) widen that spread, which pushes every DSR to 0.
  - **Lenient diagnostic:** added after run 1 and labelled as such. It assumes each trial is pure noise, the friendliest defensible version. Even then, the highest DSR is 0.42.
- **How the false-positive rate was measured:**
  - Every day's returns were multiplied by the same random ±1 across all configs. That keeps the configs' correlation but makes every true edge zero.
  - In those null worlds, the best of 475 configs reached a DSR of 0.21 (median), 0.47 (90th percentile) and 0.71 (99th).
  - So a DSR bar of 0.80 already lets through fewer than 1 in 100 pure-luck families. 0.90 and 0.95 are stricter still.

**Plain-English answer.**
- **No, the bar isn't what's killing these ideas.** Nothing in this round passes even at 0.80, and lowering the bar to 0.80 wouldn't change any verdict this round.
- **The bar is what protects us from luck.** With 580 tries, a Sharpe of 1.2 is what luck alone produces, and the holdout confirmed it here.
- **One place where 0.95 vs 0.90 did matter:** the original weekly crypto momentum test (DSR 0.93 when it was trial 77). That's why it's on forward paper, which is the right next step: forward data costs no extra trials. The ladder in docs/GO_LIVE_LADDER.md lets a documented near miss like that go to paper, never straight to money.

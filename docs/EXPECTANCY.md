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
See the "Results" section below. It's filled in from `reports/exit_sweep.json` after the single frozen run.

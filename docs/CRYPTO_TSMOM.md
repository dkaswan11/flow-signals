# Weekly crypto time-series momentum (BTC/ETH): NO-GO on the frozen bar, a near miss

The rule was frozen in `src/flow_signals/preregister_crypto_tsmom.py` (commit 2ab90de, 2026-11-30 23:39 ET) and in DECISIONS.md before the history was fetched, then run once.

To reproduce: `scripts/fetch_crypto_daily.py` (Binance spot daily, public), then `python -m flow_signals.studies.crypto_tsmom` (writes `reports/crypto_tsmom.json`).

## Rule
From Liu & Tsyvinski (RFS 2021; SSRN 2018): past 1–4 week returns predict the next week.
- **Signal.** BTC and ETH are each a 50% sleeve. A sleeve is long when its 28-day return is above 0; otherwise it sits in 0%-yield cash.
- **Timing.** Decide at Sunday's UTC close; trade at Monday's close.
- **Benchmark.** 50/50 buy-and-hold, rebalanced weekly.
- **Costs.**
  - Primary: spot-ETF-like, with $0 commission, 2 bp half-spread, 1 bp slippage and a 0.25%/yr expense.
  - Stress: Coinbase 0.90% taker.

## Result (out of sample 2019-01 → 2026-10, Sharpe of daily excess over T-bills, 365-day)
| book | Sharpe | CAGR | vol | max drawdown |
| --- | --- | --- | --- | --- |
| **momentum, ETF costs** | **1.40** | 79% | 48% | **48%** |
| momentum, Coinbase costs | 1.19 | 62% | 48% | 51% |
| 50/50 hold, ETF costs | 0.89 | 49% | 68% | 76% |
| 50/50 hold, Coinbase costs | 0.88 | 48% | 68% | 76% |

**Context (2017-09 → 2018, inside the paper's sample):** momentum Sharpe 0.35 vs 0.16 for holding. Momentum lost 57% in 2018 against 76% for holding.

**Calendar-year returns (ETF costs), momentum vs hold:**
- 2022 bear: −12% vs −65%.
- 2025: +42% vs −6%.
- 2021: +289% vs +197%.
- Up years where momentum lagged: 2023 (+75% vs +122%) and 2024 (+62% vs +82%).

The position changed in 152 weeks, about 17 a year across the two sleeves.

## Pre-registered checks
| check | result | pass |
| --- | --- | --- |
| edge vs hold ≥ 0.10 | **+0.50 [+0.03, +1.01]** | yes |
| CI lower bound > 0 | +0.03 | yes |
| DSR ≥ 0.95 over 77 trials | **0.93** | **no** |
| edge > 0 at Coinbase costs | +0.30 [−0.18, +0.81] | yes |
| edge > 0 in both halves | 2019–22 +0.62, 2023–26 +0.34 | yes |
| **verdict** | | **NO-GO** (4 of 5) |

## Reading it
- **The best result in the program, but not a pass.** The edge over holding is large and its CI clears zero. It holds in both halves and survives retail Coinbase fees. But the deflated Sharpe, which accounts for all 77 trials run so far, is 0.93, under the frozen 0.95. The bar is not relaxed after the fact.
- **Where the edge comes from.** Mostly from sitting out bear phases (2018, 2022, 2025–26), with lower volatility (48% vs 68%). It gives up upside in steady bull years. That is the classic trend profile, and it is far stronger in crypto than in the ETF test (docs/TREND.md), because crypto drawdowns are so deep.
- **Caveats.**
  - The ETF cost model is applied to years before spot ETFs existed (2024). Low-fee exchange access was available, and the Coinbase stress case still has a positive edge.
  - The sample is only 7.8 years, and both halves' CIs individually include zero.
  - A 48% drawdown is still a 48% drawdown.

## Honest next step (no new trial)
Run the frozen rule forward on paper. The rule is unchanged, so this adds no trial; the forward record is new evidence that wasn't available to anyone fitting it. `scripts/paper_crypto_tsmom.py` logs each Sunday's decision to a local CSV. Scheduling it as a Windows task needs David's yes (NEEDS_DECISION.md).

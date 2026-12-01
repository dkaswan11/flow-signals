# CBOE PutWrite (PUT) and BuyWrite (BXM) vs SPY: NO-GO for both

The rule was frozen in `src/flow_signals/preregister_cboe.py` (commit eb1ba53, 2026-11-30 23:26 ET) and in DECISIONS.md before either index was downloaded, then run once.

To reproduce: `scripts/fetch_cboe_premium.py`, then `python -m flow_signals.studies.cboe_premium` (writes `reports/cboe_premium.json`).

## Question
Does harvesting the equity volatility risk premium the plain way beat simply holding SPY, risk-adjusted, after the indices launched? The two ways tested are monthly cash-secured at-the-money SPX puts (PUT) and SPX covered calls (BXM).

This is the premise behind the weekly SPY butterfly paper ledger.

## Setup
- **Indices.** Published daily levels from CBOE's public CSV, minus a retail drag of 1%/yr (2%/yr stress). Both already include T-bill interest on the collateral.
- **Comparison.** SPY total return (Yahoo adjusted close).
- **Measure.** Sharpe of daily excess over 13-week T-bills, 252-day annualisation.
- **Out of sample.** 2007-07 → 2026-11. The public PUT file is daily only from 2007, so there is no earlier context.

## Result (out of sample, net of the 1% drag unless stated)
| | PUT | BXM | SPY |
| --- | --- | --- | --- |
| Sharpe over bills (gross, no drag) | 0.45 | 0.35 | **0.53** |
| Sharpe over bills (net) | 0.38 | 0.28 | **0.53** |
| CAGR | 6.0% | 4.6% | **10.5%** |
| volatility | 14.0% | 14.4% | 19.7% |
| max drawdown | 37.6% | 40.9% | 55.2% |
| 2008-09 → 2009-03 | −25.2% | −28.0% | −37.0% |
| Covid crash (02-19 → 03-23) | −28.9% | −30.2% | −33.4% |
| 2022 | −8.6% | −12.2% | −18.2% |
| 2020 calendar year | +1.1% | −3.7% | +18.3% |

## Pre-registered checks (all must pass)
| check | PUT | BXM |
| --- | --- | --- |
| Sharpe − SPY ≥ 0.10 | −0.15 [−0.31, +0.05] | −0.25 [−0.39, −0.07] |
| CI lower bound > 0 | no | no |
| DSR ≥ 0.95 over 75 trials | 0.22 | 0.12 |
| edge ≥ 0.10 at a 2% drag | −0.22 | −0.31 |
| edge > 0 in both halves (2007–16 / 2017–26) | −0.01 / −0.31 | −0.14 / −0.37 |
| **verdict** | **NO-GO** | **NO-GO** |

## Reading it
- **The premium is real, but it doesn't beat holding the stock.** Selling options gave a smoother ride: about 30% less volatility and smaller crash losses. Risk-adjusted, though, it lost to SPY even before any cost. For BXM the gap is significant.
- **The crash cushion is thin.** The worst drawdown was still 38–41%, because a short put loses almost as much as the stock in a fast crash. The upside is capped, so the strategy lags badly in strong years (2013, 2019, 2020, 2023).
- **What it means for the butterfly ledger.** The broad volatility risk premium has not been a better use of equity risk since 2007. The VRP butterfly's remaining case rests on its VIX gate, and on a 2-year holdout carried by one regime. The ledger keeps running, since stopping it is David's call, but this result lowers the prior that it will pass.

## Caveats
- Index levels have no bid-ask cost; the 1–2% drag is an assumption. Funds that track these (PUTW, XYLD) have expense ratios of about 0.4–0.6% before slippage.
- SPY's adjusted close includes its 0.09% fee, so the comparison slightly favours the indices.

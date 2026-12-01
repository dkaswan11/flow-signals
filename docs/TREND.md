# Monthly multi-asset trend following: NO-GO

The rule was frozen in `src/flow_signals/preregister_trend.py` (commit 7a8a774, 2026-11-30 23:22 ET) and in DECISIONS.md before the data was fetched, then run once.

To reproduce: `scripts/fetch_trend_data.py`, then `python -m flow_signals.studies.trend` (writes `reports/trend.json`).

## Rule
This is the 12-month time-series momentum of Moskowitz, Ooi & Pedersen (2012), long-only for a retail account.
- **Signal.** Each month, every ETF (SPY, EFA, EEM, TLT, IEF, GLD, DBC, VNQ) is held if its 12-month total return beats the T-bill return over the same window. Otherwise its slice goes to 13-week T-bills.
- **Weights.** Inverse 63-day volatility across all 8. No leverage, no shorts.
- **Timing.** Decide at the month-end close; trade at the next day's close.
- **Costs.** $0 commission. Half-spread 1 bp for SPY and 2 bp for the others, plus 1 bp slippage per side.
- **Data.** Free: Yahoo adjusted closes, and Treasury daily bill rates (13-week coupon equivalent).

Walk-forward: nothing is fit, so every post-publication day is out of sample. Each year 2010–2026 is reported as its own block in `reports/trend.json`.

## Result (out of sample 2010-01 → 2026-11, net, Sharpe of daily excess over T-bills)
| book | Sharpe | CAGR | max drawdown | 2008-09→09-03 | Covid crash | 2022 |
| --- | --- | --- | --- | --- | --- | --- |
| **trend** | **0.57** | 4.8% | **9.0%** | +4.9% | −6.5% | −2.4% |
| static equal weight (benchmark) | 0.54 | 6.7% | 20.6% | −24.5% | −19.1% | −13.7% |
| static inverse-vol | 0.54 | 5.7% | 20.5% | −8.5% | −14.5% | −14.6% |
| 60/40 SPY/IEF | 0.82 | 9.5% | 21.2% | −19.6% | −18.4% | −16.6% |
| SPY buy-and-hold | 0.75 | 13.7% | 33.7% | −37.0% | −33.4% | −18.2% |

(The 2008–09 column is in the paper's own sample, 2007-06 → 2009, and is context only. Trend's Sharpe there was 0.75.)

## Pre-registered checks (all must pass)
| check | result | pass |
| --- | --- | --- |
| Sharpe − static EW ≥ 0.10 | +0.03 [−0.27, +0.33] | no |
| paired CI lower bound > 0 | −0.27 | no |
| DSR ≥ 0.95 over 73 trials | 0.47 | no |
| edge ≥ 0.10 at 2× slippage | +0.03 | no |
| edge > 0 in both halves | 2010–17 +0.14, 2018–26 −0.09 | no |

Against SPY the difference is −0.18 [−0.62, +0.23]; against 60/40 it is −0.25 [−0.67, +0.13].

## Reading it
- **No edge.** On risk-adjusted return, trend ties a static mix of the same ETFs after publication, and the second half is worse. This is what the post-2012 trend literature reports.
- **It changes the risk shape.** The worst drawdown is 9% against 21–34%, and it sidestepped most of 2008 and 2022. The cost is about 2 percentage points a year of CAGR against equal weight, and 9 against SPY.
- **Costs are not the problem.** Turnover is about 2× a year, and 2× slippage moves the Sharpe by under 0.01.
- **Not a GO.** A lower drawdown at a lower return is a risk preference, not the pre-registered edge, so the verdict stays NO-GO. A drawdown-limited sleeve would be a new question needing its own pre-registration, and it would cost a trial.

## Caveats
- Yahoo adjusted closes are free and unofficial. A dividend-adjustment error would hit every book equally.
- The common start is limited by DBC (2006-02).
- There are 8 ETFs, not the paper's 58 futures. Futures trend needs leverage and shorting, which aren't in scope for a retail account.

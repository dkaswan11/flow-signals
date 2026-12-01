# Pre-registered rules

Written before the market backtests in this repository were run. Code constants live in `flow_signals.preregister` and studies import them. The holdout is the last 30% of each series after an embargo of `horizon_bars`. Nothing is refit on the holdout.

Position is long or flat. A short book would need margin that is not in the retail spot fee, so it is not the headline.

| id | rule | horizon |
| --- | --- | --- |
| `of_imbalance_1m` | 15-bar taker-buy imbalance above 0.10 is long | 15 one-minute bars |
| `of_cvd_1h` | 6-bar cumulative volume delta, z-score versus the prior 48 bars, long above 1 | 4 one-hour bars |
| `of_absorption_1m` | volume z above 1.5 versus the prior 60 bars and absolute return z below 0.5; fade, long only | 15 one-minute bars |
| `of_large_print_1m` | signed quantity above the prior day's 99th percentile, imbalance above 0.05 is long | 15 one-minute bars |
| `opt_equity_pc` | Cboe equity put/call ratio above its prior 60-session median is long SPY | 1 session |
| `opt_skew_25d` | 25-delta put IV minus 25-delta call IV above its prior 20-session median is long | 1 session |
| `opt_gex` | Black-Scholes dealer gamma using open interest; scored only when a history of OI exists | 1 session |
| `kronos_small_1d` | Kronos-small next-bar close above the last close is long. Labels start 2024-07-01 | 1 bar |

Planned symbol cells are the 17 pairs in `PLANNED_TRIALS`. Baselines for Kronos (last-return sign, 20-bar moving-average sign, and a flat book) are comparisons, not extra rules that can be picked after the fact. Fee venue and the 0x/1x/2x slippage grid are cost sensitivities, not extra signal trials.

`n_strategies_tried` in every market report is `len(PLANNED_TRIALS)`.

## Monthly multi-asset trend (frozen 2026-11-30 23:21 ET, before fetching the ETFs or pre-2023 T-bills)
Constants: `flow_signals.preregister_trend`. Rule: Moskowitz, Ooi & Pedersen (2012) 12-month time-series momentum, long-only for retail. Nothing is fit.

- **Universe and weights.** SPY, EFA, EEM, TLT, IEF, GLD, DBC and VNQ. Each is long when its 12-month total return beats T-bills over the same 252 days, otherwise its slice sits in T-bills. Weights are inverse 63-day volatility across all 8, with no leverage and no shorts.
- **Timing.** Decide at the month-end close; trade at the next day's close.
- **Costs.** $0 commission. Half-spread 1 bp for SPY and 2 bp for the others, plus 1 bp slippage per side; 2× slippage stress.
- **Benchmarks.** Static equal weight across the 8 (primary), static inverse-vol, SPY buy-and-hold, and 60/40 SPY/IEF.
- **Samples.** Out of sample is post-publication, 2010-01 → 2026-11, with halves 2010–17 and 2018–26. 2007-06 → 2009 is in the paper's sample and is context only.
- **GO (all must hold, OOS, net, Sharpe of excess over T-bills).**
  - Sharpe(trend) − Sharpe(static EW) ≥ 0.10.
  - The paired block-bootstrap CI's lower bound is above 0.
  - DSR ≥ 0.95 over 73 trials.
  - The edge is still ≥ 0.10 at 2× slippage.
  - The edge is positive in both halves.
- **Trial count.** +1 trial (72 → 73).

## CBOE PutWrite and BuyWrite vs SPY (frozen 2026-11-30 23:25 ET, before downloading either index)
Constants: `flow_signals.preregister_cboe`.

- **What is tested.** PUT and BXM as published, minus a 1%/yr retail drag (2%/yr stress), against SPY total return.
- **Measure.** Sharpe of daily excess over 13-week T-bills, 252-day annualisation.
- **Samples.** Out of sample 2007-07 → 2026-11, after PUT's launch, with halves 2007-07–2016 and 2017–2026. 1988–2007-06 is back-filled context only.
- **GO per index (all must hold).**
  - Sharpe(index − drag) − Sharpe(SPY) ≥ 0.10.
  - The paired block-bootstrap CI's lower bound is above 0.
  - DSR ≥ 0.95 over 75 trials.
  - The edge is still ≥ 0.10 at a 2% drag.
  - The edge is positive in both halves.
- **Trial count.** +2 trials (73 → 75).

## Weekly crypto time-series momentum (frozen 2026-11-30, before fetching the 2017–2022 history)
Constants: `flow_signals.preregister_crypto_tsmom`. Rule from Liu & Tsyvinski (RFS 2021; SSRN 2018).

- **Rule.** BTC and ETH, 50% sleeves. Each sleeve is long when its 28-day return is above 0, otherwise it holds 0%-yield cash.
- **Timing.** Decide at Sunday's UTC close; trade at the next day's close.
- **Benchmark.** 50/50 buy-and-hold, rebalanced weekly.
- **Costs.**
  - Primary: spot-ETF-like, with $0 commission, 2 bp half-spread, 1 bp slippage and a 0.25%/yr expense.
  - Stress: Coinbase 0.90% taker.
- **Samples.** Out of sample is 2019-01 → 2026-10, with halves 2019–22 and 2023–26. 2017-09 → 2018 is context only.
- **GO (all must hold; Sharpe of daily excess over T-bills, 365-day).**
  - Edge versus the benchmark ≥ 0.10.
  - The paired block-bootstrap CI's lower bound is above 0.
  - DSR ≥ 0.95 over 77 trials.
  - The edge is still > 0 at Coinbase costs.
  - The edge is positive in both halves.
- **Trial count.** +1 (76 → 77).
- **Disclosure.** Kronos's daily MA-20 baseline on BTC/ETH (2024-07 onward) was seen before this; it is a different rule.

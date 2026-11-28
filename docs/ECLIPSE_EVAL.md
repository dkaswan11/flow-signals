# EclipseCharts evaluation

2026-11-28. David asked to "really look into the option of using the eclipse thing". This
note covers what Eclipse is, what can and can't be checked, what the public proxy tests
show, and whether a paid test would be worth his money. Pre-registration and methods are in
`docs/ECLIPSE.md`; numbers are in `reports/eclipse_proxy.json`.

## What Eclipse is
- **The claim** (X, @EclipseCharts, 2026-11-27): "We're launching a powerful neural net,
  trained on 2.3M candles with 71% accuracy. Completely free, on all markets".
- **The product.** eclipse.trade (Eclipse Quantitative LLC, Wyoming) is a charting web app,
  not a TradingView script.
  - The neural-net tools are nSurface (free), nOHLC and nHA (Pro, $59/mo; Premium $129/mo).
  - Without a subscription, "every Pro tool is free on Bitcoin's daily chart". So "free, on
    all markets" in the post doesn't match the site's own pricing.
  - The signal API costs $129/mo and needs an account and key.
- **Closed source.** The terms bar extracting indicator code (s.6) and redistributing
  signals (s.7). The site doesn't use "71%" or "2.3M" anywhere, and states no target,
  horizon or train/test split. Its own evaluation guide says "a high agreement score does
  not, on its own, establish a profitable edge."
- **What "accuracy" probably means.** The nHA card says "Its colour matched the trend more
  often than Heikin Ashi's." That's agreement between a bar's colour and a trend label, not
  a forecast of the next move.

## What can and can't be verified
| Question | Status |
| --- | --- |
| Is it free on all markets? | No. The site's pricing says Pro tools are free only on BTC daily. |
| What does 71% measure? | Not stated anywhere public. Most likely colour-vs-trend agreement. |
| Out-of-sample signal history? | Not public. API only (paid, account, no-redistribution terms). |
| Can we recreate the model? | No. Inputs, target and training are undisclosed. |
| Can we test its closest public baseline? | Yes: Heikin-Ashi colour, the thing nHA says it beats. Done below. |

We did not sign up, take a trial, pay, use a key or accept their terms (hard limits).

## Proxy results (pre-registered; holdout after costs)
**The "71%" reproduced with no forecasting skill.**
- Across BTC, ETH, SPY and QQQ daily bars, plain HA colour agrees with a centered 20-bar
  trend label (which looks at future bars) on 63–66% of bars.
- Smoothed HA agrees on **71.5–75%**, which is right where Eclipse's number sits.
- The same colours call the next bar's direction on **49–52%** of bars, which is the
  base rate.
- On a pure random walk (a unit test), HA colour still "agrees with the trend" over 60% of
  the time.
- So an agreement number in the 70s is what a trivial smoother scores. It isn't evidence of
  predictive power.

**Daily long-flat rules** (holdout: crypto 2025-07 → 2026-11, ETFs 2018-11 → 2026-11).
Bar: beat buy-and-hold Sharpe by ≥ 0.10.

| Symbol | Buy-hold | ha | sha (smoothed) | ha_trend |
| --- | ---: | ---: | ---: | ---: |
| BTC | −0.99 | −3.39 | −1.09 | −1.59 |
| ETH | −0.65 | −1.59 | −1.10 | −0.54 |
| SPY | 0.81 | 0.31 | 0.71 | 0.27 |
| QQQ | 0.83 | 0.08 | 0.68 | 0.52 |

- 11 of 12 cells are NO-GO.
- ETH `ha_trend` technically clears the bar (−0.54 vs −0.65), but only by staying out of a
  falling market 73% of the time. It still lost money (CI −2.56 to +1.12). With 53 trials,
  one marginal pass in 12 is about what chance gives.

**Confluence filter** (HA colour as a mandatory condition on the breakout playbook,
walk-forward 2018-01 → 2025-11, holdout 2025-12 → 2026-11): **NO-GO in every variant.**

| Rule (walk-forward OOS, 1×) | Trades | Gross | Net | Sharpe [95% CI] | vs no filter |
| --- | ---: | ---: | ---: | --- | --- |
| breakout, no filter | 1,059 | +$1,422 | −$1,238 | −0.84 [−1.49, −0.13] | — |
| + HA green | 1,003 | +$1,394 | −$1,115 | −0.76 [−1.45, −0.04] | +0.07 [−0.10, +0.26] |
| + smoothed HA green | 1,019 | +$1,570 | −$983 | −0.66 [−1.29, +0.05] | +0.18 [+0.06, +0.30] |
| + HA green and above SMA-50 | 993 | +$1,416 | −$1,072 | −0.74 [−1.40, −0.05] | +0.10 [−0.10, +0.30] |

- Smoothed HA trims losses slightly, and that difference is statistically real. But it
  falls short of the pre-registered +0.3, the strategy still loses money, and DSR over 53
  trials is about 0.01.
- The 2025-12 → 2026-11 holdout agrees: all four lose (Sharpe −0.55 to −0.77).
- At 2× costs every variant is below −1.5.

## Would a paid Pro test ($59/mo) be worth it? Recommendation: not now
- **What $59 buys.** One month of watching nOHLC/nHA on more markets. It doesn't buy a
  signal history (the API is separate, $129/mo, and can't be redistributed). One month of
  forward observation gives roughly 4 weekly or 20 daily signals. That's far too few to tell
  skill from luck: our bars need dozens of trades and a deflated Sharpe ≥ 0.95.
- **What's free already.** nHA/nOHLC are free on BTC's daily chart. If David wants to test
  it, the cheapest honest path is for him to log the BTC-daily nHA colour each day for 3–6
  months (one row per day, written before the next bar opens). We then score it against the
  `sha` proxy and buy-and-hold with the same code. That needs an Eclipse account, which only
  David can decide to make.
- **What it would have to show before any money is spent.** On out-of-sample data stamped
  before each bar:
  1. a next-bar (or stated horizon) hit rate clearly above the base rate, or a long-flat
     Sharpe that beats buy-and-hold by ≥ 0.10 after costs;
  2. that it beats our smoothed-HA proxy by the same margin, because if it doesn't, the
     "neural" part adds nothing;
  3. over ≥ 6 months, with no repainting (values fixed once a bar closes).
- **If Eclipse ever publishes** a timestamped, non-repainting signal history with a stated
  target, scoring that would be worth more than any paid month. We'd run it through the
  same harness.

David decides any spending. This note only recommends.

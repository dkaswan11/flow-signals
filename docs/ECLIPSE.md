# EclipseCharts "neural net, 71% accuracy": what it is and how it was tested

Frozen 2026-11-28, before any run. Trials `conf_tr_ha` and `ha_color_1d` (×4 symbols)
take the pre-registered count to 41.

## What it is (sources read 2026-11-28)
- The X post (2026-11-27): "We're launching a powerful neural net, trained on 2.3M candles
  with 71% accuracy. Completely free, on all markets".
- eclipse.trade is a paid charting web app (Eclipse Quantitative LLC), not a TradingView
  script. nSurface is free. nOHLC and nHA are Pro ($59/mo); without a subscription "every
  Pro tool is free on Bitcoin's daily chart". The API is $129/mo and needs an account.
- Closed source. The terms bar extracting indicator code (s.6) and redistributing signals
  (s.7). Neither "71%" nor "2.3M" appears on the site, and no target, horizon, or
  train/test split is stated. The site's own evaluation guide says "a high agreement score
  does not, on its own, establish a profitable edge."
- The nHA card: "Neural Heikin Ashi ... Its colour matched the trend more often than Heikin
  Ashi's." So "accuracy" most likely means agreement of a bar's colour with a trend label,
  not prediction of the next bar's return.

## Why not the real signals
Pulling them needs an account, a paid tier or API key, and accepting Eclipse's data terms.
All three are outside the hard limits. The model can't be recreated (inputs, target and
training are undisclosed).

## What is tested instead
1. `conf_tr_ha`: the confluence breakout playbook (no gate) with "5-min Heikin-Ashi bar is
   green" added as a mandatory filter. Same walk-forward, holdout, costs and bars as the
   confluence study, and it must beat the same playbook without the filter by ≥ 0.3 Sharpe.
2. `ha_color_1d`: long the next daily bar when today's HA bar is green, on BTC, ETH, SPY and
   QQQ. It must beat buy-and-hold Sharpe by ≥ 0.10 on the last 30%, after costs.
3. Diagnostic (not a trial): for the same HA colour, the share of bars that "agree with the
   trend" (sign of a centered 20-bar MA slope, which uses future bars) next to the share
   that call the next bar's direction. This shows how a 70%-style agreement number can sit
   on top of coin-flip forecasting.

If plain HA colour has no out-of-sample value, a model claimed to agree with the trend
somewhat more often is not evidence of an edge either. That's an argument, not a proof.
Only Eclipse's own out-of-sample signal history could settle it.

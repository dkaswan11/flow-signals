# Calendar anomalies

Plan: `../NEXT_RESEARCH.md` (trading folder). Parameters: `preregister.CALENDAR_TOM`.
Frozen 2026-11-28 14:10 ET, before any run on these rules.

## Turn of the month (`tom_1d`, SPY and QQQ)
- **Claim.** US stocks earn most of their return over the last trading day of a month and
  the first three trading days of the next. McConnell & Xu (2008, RFS) find this across
  1926–2005 and 35 countries. The usual story is month-end cash flows: payroll, pension
  contributions and fund rebalancing.
- **Rule.**
  - Long SPY (or QQQ) from the close of day −2 to the close of day +3, so it earns the
    close-to-close total returns of days −1, +1, +2 and +3. Flat otherwise.
  - There are no parameters to tune. The window is the paper's.
  - The calendar is known in advance, so the position never depends on market data.
- **Engine.**
  - `backtest.simulate` with total-return closes as the execution prices, i.e. MOC fills.
  - The target is shifted so each position covers exactly the intended close-to-close
    days.
  - Costs: `costs.us_equity` at 1x (1 bp half-spread + 1 bp slippage per side). "2x" is the
    project's usual 2x slippage, so 3 bp per side.
- **Benchmark.** Buy-and-hold on the same engine and days.
- **Holdout.** 2009-01-01 → the last bar. Every day of it is after publication.
  2000–2008 is shown for context only, since the paper's sample already covered it.
- **GO needs all of:**
  1. Sharpe minus buy-and-hold Sharpe ≥ 0.10 at 1x.
  2. The paired circular block bootstrap (block 5, 2,000 reps) 95% CI low on that difference
     is > 0.
  3. DSR ≥ 0.95 over `trial_count()` (55), with `var = max(family variance, 1/n)`.
  4. Sharpe ≥ buy-and-hold Sharpe at 2x costs.
  5. The edge is > 0 in both halves of the holdout (2009–2017 and 2018–2026).
- **A GO is still only a candidate.** It would go to forward paper logging next to the VRP
  fly.

## Results (run 2026-11-28 14:20 ET, once, `reports/calendar.json`)
**NO-GO on both symbols. Every one of the five conditions fails.**

| Holdout 2009-01 → 2026-11 | SPY | QQQ |
| --- | --- | --- |
| Turn-of-month Sharpe, 1x [95% CI] | 0.39 [−0.04, 0.83] | 0.51 [0.07, 0.94] |
| Buy-and-hold Sharpe | 0.83 | 0.95 |
| Edge vs buy-hold, paired [95% CI] | −0.44 [−0.95, +0.04] | −0.44 [−0.92, +0.03] |
| Edge at 2x | −0.47 | −0.46 |
| Edge 2009–2017 / 2018– | −0.56 / −0.34 | −0.60 / −0.32 |
| DSR (55 trials) | 0.26 | 0.44 |
| Trades, cost paid on $10k | 430, $860 | 430, $860 |
| Mean return, window days vs other days | 7.1 vs 5.6 bp | 10.5 vs 7.3 bp |

- **What's left of the effect.** Window days still earn slightly more than other days. But
  the rule is invested only 19% of the time, and that gap is far too small to beat being
  invested every day.
- **Context, 2000–2008.** That period is already inside the paper's sample. There the rule
  did beat buy-and-hold: SPY 0.28 vs −0.04, QQQ 0.16 vs −0.16, mostly by sitting out the 2008
  crash. That fits the post-publication decay McLean & Pontiff (2016) report for published
  anomalies.
- **Not a filter either.** We won't test it as an overlay. It isn't pre-registered, and on
  these numbers it would add a trial for little hope.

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

## ADR V7 port (frozen 2026-11-30, before any ADR data was fetched)

Constants: `flow_signals.preregister_adr` (own module so this branch, off main, doesn't conflict with drafts #9-#12). Source: Oncha1nd's open-source Pine script "Axum ADR V7", v2.0 (`research/oncha1nd/ADR_V7.pine` in the trading folder). v1.0 has the same detection logic and differs only in labels and alerts, so it adds no trial.

- **Parameters.** The author's defaults with his stated settings: 1SD setups off, 2SD on, session 00:00-16:00 America/Los_Angeles, 50-bar percentiles (volume 95th, |delta| 90th), secondary ratio 0.90, 2 opposing bars in 5, 60-bar expiry, CVD filter off. Nothing is fit.
- **Variants.** `adr_2sd_tv` (primary: TradingView candle-signed volume, which is what the author's 1-minute chart shows), `adr_2sd_taker` (Binance taker delta = 2 x taker buy - volume), and `adr_both_tv` (1SD and 2SD on, the script's raw input defaults). Each runs on BTCUSDT and ETHUSDT perps, 1-minute, 2020-01 to 2026-10, from data.binance.vision.
- **Trade.** Enter at the next open. Target: the +/-1SD band at the signal bar. Stop: the auction extreme. Stop first if both are touched in one bar. Time exit at the first bar out of session or on a new UTC day. One position at a time, 1x notional.
- **Costs per side.** lowcost: 0.05% taker + 1 bp half-spread + 1 bp slippage. us_retail: the COSTS.md Coinbase 0.90% taker. Gross is also reported.
- **GO, per symbol, primary variant, lowcost, full sample.** All must hold: at least 200 trades; net Sharpe at least 1.0 (365-day); the 95% block-bootstrap CI of mean daily net return excludes 0; both halves positive; DSR at least 0.95 over 72 trials; beats the naive fade; net positive at 2x slippage. **KEEP** needs GO on both symbols and a net-positive us_retail result. **KEEP-AS-FILTER** applies if the standalone rule fails but the SPY confluence trial passes. **DROP** otherwise.
- **Confluence trial.** PB-MR plus a 7th item, an `adr_2sd_tv` long on SPY 1-minute bars inside the 5-minute decision bar. Ungated; k in {4, 5}, picked by the existing walk-forward; holdout 2025-12-01..2026-11-26 run once. This adds 2 trials.
- **Reported slices, not trials.** By year, by session block, 1SD vs 2SD setups, and the author's likely design window (2026-05..2026-10).

## Axum ADD port (frozen 2026-12-01, before any ADD signal or backtest was computed)

Constants: `flow_signals.preregister_add`. Source: Oncha1nd's open-source Pine script "Axum ADD — 1D + 2D Auction Sweep", v4.0, the latest public version (`research/oncha1nd/ADD_SecondaryDelta_v4.0.pine` in the trading folder; version history in `ADD_DIFF_NOTES.md`). Disclosure: the Binance data is the ADR study's, already on disk, and ADR's DROP was known.

- **Method.** The ADR test's, unchanged: the same data, splits, costs, trade engine, naive-fade baseline, the 7 GO checks, DSR and the SPY confluence trial. Only the indicator and its levels differ.
- **Parameters.** v4.0 input defaults: ±1 and ±2 SD on (2 SD takes priority), 50-bar percentiles (volume 95th, |delta| 90th), weakness 0.90, 60-bar primary expiry, sweep within 30 bars of the secondary bar by at least 1 tick, confirmation within 10 bars of the first sweep on a separate candle that closes back beyond the reference with a directional body, opposing delta not required, stop 1 tick beyond the deepest sweep extreme, target 2R, one trade at a time (the script's own TP/SL tracking blocks new setups), CVD off, session 00:00–16:00 America/Los_Angeles.
- **Variants.** `add_v4_tv` (primary), `add_v4_taker` (Binance taker delta), `add_2sd_tv` (2 SD only, which is the v3.0 logic), each on BTCUSDT and ETHUSDT. With 2 confluence trials that makes 8 trials, for 85 program-wide.
- **Trade.** Enter at the next open after the confirmation bar. Stop and target are the script's fixed levels. Stop first if both are touched in one bar. Time exit at the first bar out of session or on a new UTC day.
- **Verdict.** As for ADR: KEEP, KEEP-AS-FILTER or DROP.
- **Forward paper test.** Runs whatever the verdict, as decided in advance: the primary variant, daily, BTC and ETH, lowcost costs, `scripts/paper_add.py` → `data/paper/add_ledger.csv`.

## Close-confirmed S/R and a higher-timeframe trend filter (frozen 2026-12-01, before either feature was computed)

Constants and full definitions: `flow_signals.preregister_srhtf`. These are two generic public rules, named and implemented independently, inspired by the plain-language advice in a commercial indicator guide that David bought (docs/STARTUPIO_RULES.md). They are not a reconstruction of any proprietary indicator.
- **`htf_trend`.** The last completed weekly close against its 10-week SMA: up or down, and unknown until 10 weeks exist.
- **`sr_close_confirm`.** A 5-minute bar whose low comes within 0.25 ATR5 of a support (PDL, prior VAL or POC, ORB low, prior-week low) and whose close holds at or above it.
- **11 trials, 96 program-wide.**
  - PB-MR with the HTF filter, PB-TR with the HTF filter, and PB-MR with item 2 replaced by `sr_close_confirm`, each at k ∈ {4, 5} picked per walk-forward train window (6 trials).
  - A standalone S/R bounce on SPY (1 trial).
  - ADR V7 and ADD v4.0 on BTC and ETH, taking only the labels that agree with `htf_trend` (4 trials).
- **Bars.**
  - SPY add-ons: holdout net Sharpe above the unchanged playbook's and above 0, and walk-forward DSR ≥ 0.95.
  - Standalone S/R: at least 100 out-of-sample trades, holdout Sharpe above 0 and above the VWAP fade's, and DSR ≥ 0.95.
  - Crypto filters: ADR's 7 GO checks, with the unfiltered rule as the baseline, passing on both symbols.
- **Everything else is unchanged:** nogate, the sizer, costs and the holdout run once.

## ADD improvement round (frozen 2026-12-01, before any variant was computed)

Constants and full definitions are in `flow_signals.preregister_add_variants`. This follows BRIEF ADDENDUM and ADDENDUM 2: fees kill ADD, so the variants must attack the cost-to-stop ratio.

**Disclosure.** The plain ADD, ADR and S/R-plus-weekly-trend results were known when this was frozen. Variant (e) is included because it was the closest call.

**The variants.** Eight in all, counted as 8 trials (pooled BTC/ETH books), bringing the program total to 104. Each changes one thing versus plain ADD v4.0:
- **(a)–(b)** The same logic on 5-minute and 15-minute bars.
- **(c)** A stop floor of 4× the round-trip cost (56 bp).
- **(d)** Maker limit entries, live for 5 bars. They fill only when price trades through, with the target as a maker limit and 0.02% maker fees.
- **(e)** A gate: weekly trend plus a daily close beyond the prior day's high or low.
- **(f)** A mechanical sweep and reclaim of the prior UTC day's low (high for shorts).
- **(g)** Balance days only: the day opens inside the prior day's range.
- **(h)** A funding-rate positioning gate: the last rate against the median of the previous 90.

**Samples.**
- Walk-forward: train anchored from 2020-01, with 6-month test blocks from 2022-01 to 2025-10. The best train Sharpe is picked each block, or the book stays flat if that Sharpe is ≤ 0.
- Holdout: 2025-11 to 2026-10, scored once, for the variant picked on the whole pre-holdout period.

**GO bar.** All of these must hold:
- walk-forward net Sharpe ≥ 1.0, with the bootstrap CI above 0;
- DSR ≥ 0.95;
- at least 200 walk-forward trades;
- holdout Sharpe > 0, and positive at 2× slippage.

**Forward test.** The top 2 variants go into the ADD paper ledger whatever the verdict.

## Exits round (frozen 2026-12-01 17:07 ET, before any config was computed)

Constants: `flow_signals.preregister_exits`. Entries are each base strategy's frozen rule (ADD v4.0, ADR V7, weekly crypto TSMOM, SPY PB-TR k=5 + weekly trend). Exits: 25 configs. 20 brackets (k × ATR14 stop, k ∈ {0.5, 1, 1.5, 2, 3}, target R ∈ {1, 2, 3, 4}), 3 chandelier trails (k ∈ {1, 2, 3}) and 2 time stops (8 or 32 bars, with a 3 ATR stop); all exit at 200 bars at the latest. Crypto timeframes are 15m, 1h and 4h, at two fee tiers: taker (0.05% + 1 + 1 bp) and maker-entry (0.02%, filled only on a trade-through within 3 bars). That's 475 configs, for **580 trials** program-wide. Walk-forward picks the best train Sharpe each 6 months from 2022, or stays flat if none is positive. The holdout, 2025-11 to 2026-10, is one shot for these configs; the fresh month 2026-11 is reported for the pick. GO: walk-forward Sharpe ≥ 1 with its CI above 0, DSR ≥ 0.95, ≥ 200 trades, and a positive holdout at 2× slippage. Strictness study: DSR at bars 0.80, 0.90 and 0.95, with 200 sign-flip nulls.

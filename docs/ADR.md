# ADR V7 (Auction Delta Reversal): port and out-of-sample test

**Verdict: DROP.** It loses money before costs, on both coins, in every year, and in every variant. It doesn't help as a confluence either.

The rules were frozen in `src/flow_signals/preregister_adr.py` (commit 9a39afb, 2026-11-30 22:45 ET) before any data was fetched. Each test was then run once.

Reproduce with:
- `scripts/fetch_adr_klines.py`
- `python -m flow_signals.studies.adr` (writes `reports/adr.json`)
- `python -m flow_signals.studies.adr_confluence` (writes `reports/adr_confluence.json`)

## What it is
"Axum ADR V7 — Clean SD Reversals" is an open-source TradingView script by Oncha1nd (also posting as TombradyXbt), v2.0, published 2026-11-29. The source is at `research/oncha1nd/` in the trading folder. The author calls it a discretionary aid and says that "profitability has not been established". He trades it on a BTCUSDT.P 1-minute chart, from 00:00 to 16:00 Pacific, with 2SD setups only.

The logic, ported line for line in `src/flow_signals/signals/adr.py`:
1. Anchor a VWAP to the day on hlc3, with ±1 and ±2 standard-deviation bands.
2. **Primary.** An in-session bar whose volume is at or above the 95th percentile, and whose |delta| is at or above the 90th percentile, of the previous 50 bars, selling into −2SD (long setup) or buying into +2SD (short setup).
3. **Secondary.** A new extreme beyond both the primary's price and the band, with |delta| no more than 0.9 × the primary's (exhaustion).
4. **Confirm.** At least 2 opposing-delta bars since the latest extreme (in a 5-bar window), a close back inside the band, an up (or down) bar beyond the prior close, and the target still ahead. The signal fires on the bar close.
5. The target is ±1SD and the stop is the auction extreme. A setup expires after 60 bars and resets at each new day and at each session start or end.

v1.0 has the same detection code; only its labels and alerts differ. So "v1.0 vs v2.0" costs nothing to answer: the signals are identical.

## Where the port can differ from TradingView
- **Delta.** On a 1-minute chart, `requestUpAndDownVolume("1")` signs each bar's whole volume by candle direction (TradingView's Up/Down Volume rule). The primary variant does exactly that. Binance's real taker delta (2 × taker buy − volume) was a separate pre-registered variant, and it did no better.
- **VWAP standard deviation.** It is the volume-weighted standard deviation, as `ta.vwap` computes it. It is calculated about the day's first price for precision; the value is the same.
- **Percentiles.** They use nearest rank over the previous 50 bars, with the current bar excluded (`volume[1]`). Nothing qualifies until 50 bars exist. That never binds, because sessions open at 07:00 or 08:00 UTC.
- **The day.** A new day is the UTC day, which is Binance's daily boundary on TradingView. The session test uses each bar's open time in America/Los_Angeles, start inclusive and end exclusive.
- **Tests.** The script draws labels; we take its signals as trades. There are 14 unit tests on hand-built bars (`tests/test_adr.py`), including a no-look-ahead test: changing or dropping later bars never changes an earlier signal.

## Test setup (frozen)
- **Data.** Binance USD-M perpetual 1-minute klines for BTCUSDT and ETHUSDT, 2020-01 → 2026-10, about 3.59M bars each, from public data.binance.vision zips checked by SHA-256.
- **Trade.** Enter at the next bar's open. The target (±1SD at the signal bar) is a touch fill. The stop is the auction extreme; a gap through it fills at the open. If both are touched in one bar, the stop fills first. Otherwise the trade exits at the first bar out of session or on a new UTC day. One position at a time, 1× notional, no compounding.
- **Costs per side.**
  - lowcost: 0.05% taker, 1 bp half-spread and 1 bp slippage. This is Binance's regular tier, which US persons can't use; it is the most generous case.
  - us_retail: Coinbase 0.90% taker, the COSTS.md headline.
  - Gross is reported too.

## Results (lowcost venue, full sample, primary variant unless stated)
| | BTC | ETH |
| --- | --- | --- |
| trades | 4,569 | 4,423 |
| win rate (gross / net) | 40.8% / 35.5% | 40.7% / 38.2% |
| avg per trade, **gross** | **−2.1 bp** | **−1.7 bp** |
| avg per trade, net | −15.7 bp | −15.3 bp |
| avg R (net) | −0.60 | −0.41 |
| profit factor (gross / net) | 0.91 / 0.50 | 0.94 / 0.61 |
| median risk (entry to stop) | 33 bp | 44 bp |
| Sharpe (gross / net, daily, 365) | −0.93 / −6.59 | −0.55 / −4.76 |
| net Sharpe, 2× slippage | −7.16 | −5.21 |
| net, US retail (0.90% taker) | −186 bp/trade | −185 bp/trade |
| halves 2020-01..23-05 / 23-06..26-04 (gross bp) | −3.9 / −0.5 | −4.4 / +0.2 |
| author's likely design window 2026-05..10 (gross bp) | −0.6 | +5.5 |
| DSR over 72 trials | 0.00 | 0.00 |
| GO checks passed (of 7) | 2 (trade count, beats naive fade) | 2 |

Notes on the results:
- The net Sharpe is negative in every calendar year, 2020 to 2026, on both coins.
- **Variants.**
  - `adr_2sd_taker` (real taker delta): −2.4 / −1.7 bp gross, Sharpe −7.07 / −4.77 net.
  - `adr_both_tv` (1SD setups on, the script's raw defaults): twice the trades and worse, −10.3 / −7.5 net. Its 1SD setups gross −1.6 bp and its 2SD setups −1.6 bp (BTC). The author's advice to turn 1SD off doesn't rescue the 2SD side.
- **Session blocks** (Pacific time, gross bp per trade), reported as slices, not trials:
  - 00:00–06:30: BTC −2.5, ETH −5.7.
  - 06:30–13:00 (the US cash session): BTC −3.4, ETH −0.6.
  - 13:00–16:00: BTC +5.0, ETH +9.8, on about 500 trades each. That is still net negative at lowcost (−8.7 and −3.9 bp). It was found after the fact, so it is not acted on.
- **Naive baseline** (fade any close beyond ±2SD back to ±1SD, stop at the signal bar's extreme): 30k trades, +0.3 bp gross and −13.6 bp net. ADR "beats" it only because the baseline trades six times more often into the same costs.
- **Why it can't work at these costs.** A round trip costs about 14 bp at the cheapest venue, and the median distance to the stop is 33–44 bp. The signal would need a gross edge of about +14 bp per trade just to break even. It has about −2 bp.

## As a confluence (SPY, PB-MR + `adr_long` as a 7th item)
- **Setup.** ADR (2SD, candle-signed delta) ran on SPY 1-minute regular-hours bars, with the day resetting each session. It fired a long in 1,593 of 213,075 five-minute decision bars.
- **Walk-forward 2018-01 → 2025-11.** k = 5 was picked in every block. 2,256 trades against 2,203 without the item; net −$5,187 against −$5,104; Sharpe −7.01 against −6.92.
- **Holdout 2025-12-01 → 2026-11-26, run once.** Net −$1,186 against −$1,166; Sharpe −7.08 against −7.30. That is "above" the comparison, but it is negative and fails the bar (holdout Sharpe > 0, DSR ≥ 0.95). It adds about 50 trades over 10 years, so it barely changes the playbook.
- Per the frozen rule, the outcome is not KEEP-AS-FILTER.

## Paper alert path
None was built. The plan said to sketch one only if the test was promising, and it wasn't.

## Caveats
- The author's own edge may come from discretion: he removed a 1-minute auction-sweep requirement and asks users to add their own sweep context. A mechanical port can't test discretion. It does show that the mechanical signal loses before costs.
- Only Binance perps were tested. TradingView's BTCUSDT.P chart shows the same Binance prints.

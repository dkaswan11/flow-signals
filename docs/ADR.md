# Oncha1nd's ADR V7 and ADD: ports and out-of-sample tests

**Both are DROP, and so is every one of 8 pre-registered ADD variants** (higher timeframes, wider stops, maker entries, context gates). Neither script has an edge before costs, so none survives fees. Each failed its standalone GO bar on BTC and ETH and its SPY confluence trial.

ADD is the author's newer script, tested with the same frozen method as ADR: the same data, splits, costs, engine, baseline, GO checks, DSR and confluence trial.

## Side by side (primary variants, Binance perps 1m, 2020-01 → 2026-10, lowcost venue: 0.05% taker + 1 bp half-spread + 1 bp slippage per side)

| | ADR V7 (`adr_2sd_tv`) BTC | ADR V7 ETH | **ADD v4.0 (`add_v4_tv`) BTC** | **ADD v4.0 ETH** |
| --- | --- | --- | --- | --- |
| Entry idea | 2 opposing bars + reclaim of the band | | sweep of the secondary-delta extreme + reclaim | |
| Exits | target ±1SD, stop at the auction extreme | | stop 1 tick beyond the sweep, target 2R | |
| Trades | 4,569 | 4,423 | 10,985 | 10,358 |
| Win rate, gross | 40.8% | 40.7% | 34.8% | 34.8% |
| Avg per trade, **gross** | **−2.1 bp** | **−1.7 bp** | **−0.3 bp** | **+0.6 bp** |
| Gross mean/day, 95% CI | [−6.8, −1.0] bp | [−6.9, +0.8] bp | [−5.2, +2.6] bp | [−1.9, +7.1] bp |
| Avg per trade, net | −15.7 bp | −15.3 bp | −14.0 bp | −13.0 bp |
| Median risk (entry to stop) | 33 bp | 44 bp | 17 bp | 23 bp |
| Sharpe, gross / net (daily, 365) | −0.93 / −6.59 | −0.55 / −4.76 | −0.25 / **−10.80** | +0.41 / **−7.96** |
| Net mean/day, 95% CI | [−31.9, −25.7] bp | [−31.3, −23.1] bp | [−65.9, −57.2] bp | [−59.0, −49.1] bp |
| Net, 2× slippage (Sharpe) | −7.16 | −5.21 | −11.83 | −8.84 |
| Net, US retail 0.90% taker | −186 bp/trade | −185 bp/trade | −184 bp/trade | −183 bp/trade |
| Halves, net Sharpe (20-01..23-05 / 23-06..26-04) | both < 0 | both < 0 | −9.0 / −13.8 | −7.1 / −9.6 |
| Author's design window 2026-05..10 (gross bp) | −0.6 | +5.5 | +1.4 | +2.4 |
| Years with net Sharpe > 0 | 0 of 7 | 0 of 7 | 0 of 7 | 0 of 7 |
| DSR | 0.00 (72 trials) | 0.00 | 0.00 (85 trials) | 0.00 |
| GO checks passed (of 7) | 2 | 2 | 2 (trade count, beats naive fade) | 2 |
| SPY confluence, holdout net Sharpe (with / without) | −7.08 / −7.30 | | −7.53 / −7.30 | |
| **Verdict** | **DROP** | | **DROP** | |

Reading the table:
- **Costs.** ADD's gross result is about zero (both 95% intervals span 0). Its stops are about half as far as ADR's (17–23 bp), and a round trip costs about 14 bp at the cheapest venue. So costs take nearly a whole R on every trade, and the net Sharpe is worse than ADR's even though the gross result is better.
- **The naive fade.** ADD "beats" the naive ±2SD fade only by trading a third as often into the same costs.
- **Cumulative loss.** Because results are not compounded (1× notional per trade), the cumulative net loss exceeds 100% of notional (BTC −1,535%, ETH −1,351%). The max-drawdown field in `reports/add.json` is therefore not meaningful.

## ADD improvement round: 8 variants (2026-12-01, DROP)

**Why this round.** David asked for iteration rather than one test. The diagnosis was that fees kill ADD: its stops sit 17–23 bp away against a ~14 bp round trip, and it is flat before costs. So the variants attack that cost-to-stop ratio, and the remaining slots go to context gates.

**How it was run.**
- **Frozen first.** `src/flow_signals/preregister_add_variants.py` (commit 0ce108e, 11:24 ET) was frozen before any variant was computed. Code is in 123c3fd, run once with `python -m flow_signals.studies.add_variants`, writing `reports/add_variants.json`.
- **One change each.** Every variant changes one thing versus plain ADD v4.0 and is scored as a pooled 50/50 BTC/ETH book. 8 trials, 104 program-wide.
- **Walk-forward.** Anchored, on 2020-01 → 2025-10, picking the best train Sharpe per 6-month block from 2022, or staying flat if that Sharpe ≤ 0.
- **Holdout.** 2025-11 → 2026-10, scored once.
- **Costs.** lowcost (0.05% taker + 2 bp per side). The maker variant pays 0.02% on its maker legs.

| Variant (one change vs plain ADD) | Pooled net Sharpe, 2020-01..2025-10 | Gross bp/trade BTC / ETH | Net bp/trade BTC / ETH | Median stop BTC / ETH | Trades BTC / ETH | Holdout net Sharpe |
| --- | --- | --- | --- | --- | --- | --- |
| plain ADD v4.0 (reference, not a trial) | −12.17 | −0.4 / +0.4 | −14.1 / −13.3 | 18 / 24 bp | 9,230 / 8,933 | −14.21 |
| (a) 5-minute bars | −3.28 | +1.6 / +0.4 | −12.2 / −13.4 | 41 / 53 bp | 2,274 / 2,097 | −4.69 |
| (a) 15-minute bars | −1.44 | +0.3 / +3.3 | −13.5 / −10.4 | 69 / 88 bp | 1,072 / 1,055 | −2.59 |
| (b) stop ≥ 4× round trip (56 bp) | −7.66 | −1.8 / −2.1 | −15.6 / −15.8 | 56 / 56 bp | 6,445 / 7,183 | −5.35 |
| (c) maker entries, trade-through fills, maker target | −7.27 | −1.0 / −0.4 | −8.4 / −7.9 | 18 / 24 bp | 8,925 / 8,620 | −7.96 |
| (d) weekly trend + daily breakout gate | −2.96 | +0.2 / +1.9 | −13.5 / −11.8 | 19 / 27 bp | 1,030 / 1,017 | −4.24 |
| sweep of the prior day's low/high, made mechanical | −0.96 | −3.6 / +13.5 | −17.3 / −0.2 | 28 / 42 bp | 329 / 270 | −3.27 |
| balance-day regime | −12.17 | −0.4 / +0.4 | −14.1 / −13.3 | 18 / 24 bp | 9,228 / 8,931 | −14.21 |
| funding positioning gate | −8.95 | −0.2 / +0.4 | −13.9 / −13.3 | 17 / 23 bp | 5,227 / 5,373 | −9.00 |

**Outcome.**
- **Walk-forward: flat throughout.** Every train window's best variant had a negative Sharpe (−0.71 to −0.94), so the rule stayed flat in all 8 blocks.
- **Holdout pick: none.** The best pre-holdout Sharpe was −0.96, so nothing was picked.
- **GO checks: 0 of 4.** DSR is 0.00 for every variant. **Verdict: DROP.**

**What the round shows.**
- **Wider stops don't reveal a hidden edge.**
  - At 15 minutes the stops are 69–88 bp, 5–6× the round-trip cost, yet gross profit per trade is still about zero (+0.3 / +3.3 bp).
  - The forced 56 bp stop floor turns gross slightly negative.
  - So costs were not hiding an edge; there is no edge to hide. Fewer, wider trades only lose less in total.
- **Maker execution halves the cost but not the problem.**
  - The net loss drops to about −8 bp per trade.
  - Gross turns slightly negative: fills only arrive when price trades through the limit, which is adverse selection.
- **Gates.** Every gate cuts trades without lifting gross profit per trade beyond noise.
  - The mechanical prior-day sweep looked good on ETH before the holdout (+13.5 bp gross on 270 trades), but BTC was −3.6, and ETH's holdout was −8.2 bp on 56 trades. That is noise.
- **A pre-registered rule that turned out vacuous.** Crypto trades around the clock, so each UTC day opens at the previous day's close, which is always inside the previous day's range. The balance-day filter therefore removed almost nothing. It is reported as frozen and not replaced after the fact.

**Forward paper test** (decided in advance: the top 2 by pre-holdout Sharpe, whatever the verdict). `add_sweep_pd` and `add_15m` are logged daily in the ADD paper ledger next to plain `add_v4_tv`.

## ADD v4.0 ("Axum ADD — 1D + 2D Auction Sweep")

The rules were frozen in `src/flow_signals/preregister_add.py` (commit 85b0c56, 2026-12-01 10:42 ET) before any ADD signal was computed. The port and study were committed in 0dbea0e (10:45 ET), and each test was then run once.
- **Disclosure.** The Binance data is the ADR study's, already on disk, and ADR's DROP was known before the freeze.
- **Program-wide trials.** 77 before ADD; ADD adds 8, for 85.

Reproduce with:
- `python -m flow_signals.studies.add` (writes `reports/add.json`)
- `python -m flow_signals.studies.add_confluence` (writes `reports/add_confluence.json`)

**Source.** The latest public version, v4.0, published on TradingView 2026-12-01 04:28 UTC (11-30 23:28 ET). It was read from the public script page and the pine-facade endpoint, with no account. It is saved as `research/oncha1nd/ADD_SecondaryDelta_v4.0.pine`, with v1.0–v3.0 alongside and a diff note in `ADD_DIFF_NOTES.md` (trading folder). v1.0 entered immediately on the secondary-delta bar. From v3.0 on, that bar only sets a reference level that price must sweep and then reclaim.

**Logic** (`src/flow_signals/signals/add.py`, which shares ADR's delta, session, VWAP-band and percentile code):
1. **Primary delta.** The same as ADR: an in-session bar with volume at or above the 95th percentile and |delta| at or above the 90th percentile of the previous 50 bars, selling below −1SD/−2SD (long setup) or buying above +1SD/+2SD (short setup). 2 SD takes priority, and both bands are on by default in v4.0.
2. **Secondary delta.** A new auction extreme beyond the primary's price, still beyond the setup band, with |delta| no more than 0.9 × the primary's. That bar's low (long) or high (short) becomes the reference.
3. **Sweep.** Within 30 bars, price trades at least 1 tick beyond the reference, and the deepest extreme is tracked from there.
4. **Confirm.** Within 10 bars of the first sweep, a later candle (not the one that made the deepest extreme) closes back beyond the reference with a directional body.
5. **Trade levels.** Entry at that close (in our test, the next open). The stop is 1 tick beyond the deepest extreme; the target is 2R. One trade at a time: the script's own TP/SL tracking blocks new setups until the stop or target is hit, and that state carries across days.

**Variants** (DSR over 85 trials):

| Variant | BTC trades / gross bp / net Sharpe | ETH trades / gross bp / net Sharpe |
| --- | --- | --- |
| `add_v4_tv` (primary: v4.0 as published, candle-signed delta) | 10,985 / −0.3 / −10.80 | 10,358 / +0.6 / −7.96 |
| `add_v4_taker` (Binance taker delta) | 10,609 / −0.7 / −11.28 | 9,750 / +0.9 / −7.51 |
| `add_2sd_tv` (2 SD only = the v3.0 logic) | 3,937 / −2.2 / −5.97 | 3,634 / +0.1 / −4.02 |

**Slices** (reported only, not trials; lowcost, gross bp per trade):
- **By band.** In `add_v4_tv`, 1SD setups made +0.2 (BTC) and +0.8 (ETH); 2SD setups made −1.3 and +0.3.
- **By session block** (Pacific time):
  - 00:00–06:30: −1.0 / −1.0.
  - 06:30–13:00: −0.5 / +0.9.
  - 13:00–16:00: +2.2 / +3.7 on about 1,700 trades each, still net −11.5 / −10.0.
- **The 13:00–16:00 pattern.** That block is positive before costs for ADR and for every ADD variant. It is still net negative everywhere. It was seen after the fact for both studies, so it is not acted on. Testing it would need its own pre-registration and a new trial.

**Confluence (SPY, PB-MR + `add_long` as a 7th item, ungated, k ∈ {4, 5}):**
- **Signal rate.** ADD fired a long in 3,229 of 213,075 five-minute decision bars.
- **Walk-forward 2018-01 → 2025-11.** k = 5 was picked in every block. 2,289 trades against 2,203 without the item; net −$5,225 against −$5,104; Sharpe −7.08 against −6.92.
- **Holdout 2025-12-01 → 2026-11-26, run once.** Net −$1,208 against −$1,166; Sharpe −7.53 against −7.30. It fails all three checks: not above the comparison, not above 0, and DSR 0.00. So it is not KEEP-AS-FILTER.

**Forward paper test.** The brief asks for one whatever the verdict, and it was decided in advance in `preregister_add.FORWARD`. `scripts/paper_add.py` logs each UTC day's `add_v4_tv` signals and paper fills on BTC and ETH to `data/paper/add_ledger.csv`.

**Caveats.**
- **Discretion.** The author presents ADD as a confluence "for exhaustion … at daily extremities" and says "you need your own HTF context". The mechanical rule can't test discretion; it does show that the mechanical signal has no edge before costs.
- **Tick sizes.** Binance's current ones are used for the whole sample: BTCUSDT 0.1, ETHUSDT 0.01. They only move the 1-tick sweep distance and the stop buffer.

---

# ADR V7 (Auction Delta Reversal)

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

# Crypto funding carry (`carry_1d`, BTC and ETH)

Plan: `../NEXT_RESEARCH.md` #4. Parameters: `preregister.CARRY`, frozen 2026-11-28 15:35 ET
(commit 2556828), before any data for this test was fetched. Paper only: no account, no
orders.

## The rule
- **Position.** Either long $10k spot and short $10k USD-M perp, which is delta-neutral, or
  flat.
- **Decision.** Taken at each 00:00 UTC close from funding already settled. Enter when the
  trailing 30-day mean funding rate is > 0; exit when it is < 0.
- **P&L in position.** The funding the short receives, plus the spot return minus the perp
  return (basis).
- **Costs.** Both legs are charged on every entry and exit:
  - spot: Kraken Pro 80 bp taker + 1 bp half-spread + 1 bp slippage;
  - perp: 5 bp taker (Kraken futures tier 1) + 1 bp + 1 bp.
- **Data.** data.binance.vision (public): funding, perp 1d and spot 1d from 2020-01 to
  2026-10 (`scripts/fetch_carry.py` → `data/processed/carry_1d.parquet`). Binance's funding
  stands in for the market rate; US persons can't trade on Binance.
- **Holdout.** 2023-01-01 → 2026-10-31. Earlier data is context only.
- **GO needs all of:**
  - Sharpe ≥ 1.0 at 1x;
  - bootstrap CI low > 0;
  - DSR ≥ 0.95 over 60 trials;
  - Sharpe > 0 at 2x;
  - Sharpe > 0 in both halves.

## Frozen result: GO on the bar, for both coins (`reports/carry.json`)
| Holdout 2023-01 → 2026-10 | BTC | ETH |
| --- | --- | --- |
| Sharpe, 1x [95% CI] | 4.70 [2.71, 9.66] | 5.78 [3.42, 12.49] |
| Return a year on notional | 5.8% | 6.4% |
| Exposure; entries | 93%; 3 | 93%; 2 |
| Sharpe at 2x | 4.59 | 5.67 |
| Sharpe by half (split 2024-11-30) | 6.27 / 2.99 | 10.51 / 2.35 |
| DSR (60 trials) | 0.99 | 1.00 |
| Always on (not a trial) | 7.94, 6.7% a year | 7.58, 6.8% a year |

## Why this is still not an edge (post-hoc, disclosed)
The frozen bar has a flaw that I only saw once the result came in. It judged a
market-neutral strategy against **zero-rate cash**. Over 2023–2026, cash itself paid about
4.6% a year. `scripts/carry_diagnostics.py` (`reports/carry_diagnostics.json`) adds what the
bar left out. **These numbers do not change the frozen verdict.** They change what the
verdict means.

| | BTC | ETH |
| --- | --- | --- |
| Mean 13-week T-bill, 2023-01 → 2026-10 (US Treasury) | 4.6% | 4.6% |
| Excess over T-bills, capital = notional (no margin, impossible) | +1.2% (excess Sharpe 0.99) | +1.7% (1.59) |
| Excess over T-bills, capital = notional + 1/3 margin (3x perp) | **−0.2%** (−0.23) | **+0.2%** (0.20) |
| Excess over T-bills, capital = notional + 1/2 margin (2x perp) | −0.7% (−0.86) | −0.4% (−0.51) |
| P&L by year (on notional) | 2023 6.9%, 2024 10.2%, 2025 5.1%, **2026 0.2%** | 7.2%, 13.0%, 4.9%, **−0.8%** |
| Largest 30-day spot rally (short-perp margin stress) | +59% | +70% |
| Max drawdown; worst 30 days | 1.8%; −1.8% | 2.0%; −1.1% |

- **It roughly matches T-bills once margin is counted.** The perp short needs collateral
  that the spot leg can't provide unless both legs sit on one venue with cross-margin.
  Counting a third of notional as margin, carry earns about what T-bills paid, with
  exchange counterparty risk on top.
- **It is fading.** Funding fell through 2025 and is about zero in 2026.
- **The tail risk doesn't show in Sharpe.** A 59–70% rally in 30 days would liquidate a 3x
  short unless margin is topped up. Daily funding P&L is smooth, which is why Sharpe looks
  so high.
- **The venue is a proxy.** These are Binance rates, and US-reachable perps such as
  Coinbase Derivatives and Kraken futures set their own funding. That data was not checked.

**Decision: don't promote it.**
- A forward paper log would add nothing. Funding history is public and never revised, so a
  rescore later on fresh data is free and equivalent.
- Future market-neutral trials will be judged on **excess return over T-bills at realistic
  capital**, set in the pre-registration.

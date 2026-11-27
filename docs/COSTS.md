# Costs

Fills are marketable. Maker rebates and VIP tiers are not used. The 0x / 1x / 2x grid scales only the slippage term. Fees and the half-spread stay on at every multiple, including 0x.

## Crypto

Modeled on Binance USDT klines and aggTrades, with the retail fee of the execution venue below. USDT is treated as USD. The book itself is not in the archive, so the half-spread is an assumption: 1 bp per side for BTC and ETH (2 bp full spread). 1x slippage is another 1 bp per side.

| venue | role | rate | source | as of |
| --- | --- | --- | --- | --- |
| Coinbase Advanced, US spot, entry tier (under $10k qualifying volume) | taker | 0.90% | [Coinbase blog, 16 Sep 2026](https://www.coinbase.com/blog/were-lowering-fees-for-many-active-traders-on-coinbase-advanced) | effective 16 Sep 2026; retrieved 27 Nov 2026 |
| Coinbase Advanced, same tier | maker | 0.50% | same | not used; would require a resting order |
| Kraken Pro spot, tier 1 ($0+ 30-day volume) | taker | 0.80% | [Kraken Pro fees](https://www.kraken.com/pro/fees) | page retrieved 27 Nov 2026 |
| Kraken Pro spot, tier 1 | maker | 0.40% | same | not used |

The headline crypto book uses the Coinbase US taker rate because that is the worse retail schedule of the two for a US person. Kraken is reported beside it.

## US stocks

Commission is $0. The half-spread charged against the bar open (treated as the mid) is 1 bp for SPY and QQQ and 2 bp for single names. 1x slippage is 1 bp per side. One Yahoo quote for SPY on 27 Nov 2026 showed a much tighter touch, so this half-spread is conservative relative to that single quote, and it is still an assumption rather than a historical book.

## Options

A buy prints the ask and a sell prints the bid. Versus the mid, each fill costs half the quoted spread, and a round trip costs the full spread. No per-contract commission is added. This run does not have a historical chain with both open interest and a tradable bid-ask path long enough to score an options position, so the options rule that is actually backtested trades the underlying under the stock schedule. The snapshot calculator still prices the chain at the bid and ask when it reports a spread.

## Risk

Max position is 1x the starting notional. No leverage. A day that loses 2% of starting equity flattens on the next open and takes no new risk until the next session. The kill switch forces the target to zero. Stops are not intrabar: a gap through the limit is taken.

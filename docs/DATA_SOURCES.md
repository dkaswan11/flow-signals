# Data sources

## Crypto bars and prints

Observation venue is Binance spot public archives at `data.binance.vision`, which need no account. Monthly klines supply `taker_buy_base_asset_volume`. Daily aggTrades supply aggressor side (`is_buyer_maker = true` is an aggressor sell) for the large-print and absorption rules.

Vendored panels, built by `scripts/build_crypto_panels.py`:

| file | what | window |
| --- | --- | --- |
| `data/processed/crypto_1m.parquet` | BTCUSDT, ETHUSDT 1-minute klines | 2026-08-01 to 2026-10-31 |
| `data/processed/crypto_1h.parquet` | BTCUSDT, ETHUSDT 1-hour klines | 2024-07-01 to 2026-10-31 |
| `data/processed/crypto_agg_1m.parquet` | minute bars from aggTrades, with prior-day large-print tags | 2026-11-10 to 2026-11-26 |

Execution costs are Coinbase Advanced US and Kraken Pro, not Binance's own fee schedule. The archive has no historical book, so the 1 bp half-spread is an assumption. See `docs/COSTS.md`.

Some 2026 kline files stamp open time in microseconds. Older files use milliseconds. The parser branches on magnitude.

## Not used

Coinbase and Kraken public REST exist and need no key for a short recent window. They are not the history behind these panels. Hyperliquid is not contacted.

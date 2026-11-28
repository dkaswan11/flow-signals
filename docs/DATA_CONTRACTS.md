# Data contracts

Timestamps are ISO-8601 UTC. A decision at bar close `t` may use rows with `ts <= t` only. The fill is the next bar's open. Forward returns used for the information coefficient run from that next open to the open `horizon` bars later.

## Bar

| field | type | meaning |
| --- | --- | --- |
| symbol | string | `BTCUSDT`, `SPY`, ... |
| venue | string | where the print was observed |
| ts | string | bar open time |
| timeframe | string | `1m`, `1h`, `1d` |
| open, high, low, close | float | reference prices; the open is the mid proxy when no book is stored |
| volume | float | base-asset volume |
| taker_buy_volume | float or null | aggressor buy volume when the source has it |

Parquet files use these column names. `flow_signals.store` rejects a frame that drops one.

## TradePrint

`aggressor` is `buy`, `sell`, or `unknown`. A Binance aggTrade with `is_buyer_maker = true` is an aggressor sell.

## OptionContract

`right` is `C` or `P`. `volume` and `open_interest` are null when the source does not publish them. A null open interest cannot be turned into gamma exposure.

## Quote

`bid` and `ask` are the touch. The local paper broker buys the ask and sells the bid.

## Run report

`reports/<run_id>.json` carries `strategy`, `venue`, `data_window` (`start`, `end`, `bar`), `n_trades`, `gross_pnl`, `fees`, `slippage_cost`, `net_pnl`, `max_drawdown`, `sharpe`, `turnover`, and `assumptions`.

`net_pnl = gross_pnl - fees - slippage_cost - spread_cost`. `spread_cost` is inside `assumptions` and repeated as a top-level extra field. P&L is dollars on a fixed notional (`assumptions.starting_equity`, default 10000), not a compounded equity. `max_drawdown` is a positive fraction of peak equity. `sharpe.value` is the annualized Sharpe of daily pnl divided by starting equity, with a circular block-bootstrap 95% interval. `turnover` is the sum of absolute position changes divided by the number of days.

`assumptions.research = false` marks the synthetic fixture. Market studies set it true.

# Kickoff: flow-signals (repo: https://github.com/dkaswan11/flow-signals, base branch `main`)

## Goal and what "done" means

Answer with honest numbers: **"Do order-flow, options-flow, or Kronos-forecast signals predict short-horizon returns on stocks or crypto well enough to profit after costs?"** David bookmarked order-flow tools (@BigBoyOrderflow autofilters), Public's options chain/Greeks API, Kronos (open-source candlestick foundation model, github.com/shiyu-coder/Kronos, MIT), and free market-data library lists (github.com/wilsonfreitas/awesome-quant). Build signals from these ideas and measure them.

Done: a signal research harness, at least one signal from each family below with a walk-forward backtest, and RESULTS.md giving a verdict per signal.

## Signal families

1. Crypto order flow: trade-flow imbalance, cumulative volume delta, absorption, and large-print filters (the "autofilter" idea) from public trade data (data.binance.vision aggTrades bulk archives; Coinbase/Kraken public REST/websocket). Horizons from 1m to 1h.
2. Options flow / dealer positioning on US stocks/ETFs (SPY, QQQ, a few liquid single names): unusual-volume vs open interest, put/call skew, and a GEX (gamma exposure) estimate computed with Black-Scholes from public chain data. Free historical options chains with OI are scarce. Find a legitimately free, no-account source (CBOE public delayed quotes/daily stats, any open dataset). If only current snapshots exist, build a forward collector, run it for your session, backtest what history allows, and say clearly how much history a real test needs. Public.com's API needs a brokerage account, so mark it `BLOCKED: needs David to open a Public account` and list what it would add.
3. Kronos: run the open-source Kronos-small (or the smallest released) weights locally on CPU on crypto and stock daily/hourly bars, and score its directional forecasts out of sample versus naive baselines (last-return sign, zero, a moving average). Use only data after the model's training cutoff for evaluation, or state the leakage risk if that's impossible. Keep compute modest.

Stock price bars: use a free, no-account source (e.g. Stooq CSV downloads, or Yahoo via yfinance as research-only; note the ToS caveat in docs). Alpaca paper trading needs an account: write the paper-execution adapter behind an interface with a local paper broker as the default, and mark Alpaca `BLOCKED: needs David to create an Alpaca paper account (free)`.

## Costs

Stocks: half-spread plus slippage, $0 commission retail. Options: full bid-ask, so trade at the ask and sell at the bid. Crypto: base taker/maker fees of Coinbase Advanced and Kraken retail tiers, cited with dates. Risk limits in code: max position, daily loss, kill switch.

## Report

Per signal: information coefficient and hit rate out of sample, then a simple trading rule's net P&L, fees, Sharpe with a CI, and turnover. Rank them. Budget: what paid data (e.g. historical options OI/flow feeds) a real test would need and its monthly price, cited.

## Worker rules (copied verbatim from pstack poteto-mode worker.md)

You are working for the operator. The operator is the person this whole run works for, not the agent that wrote your kickoff. These rules hold for every task even where your kickoff does not repeat them. Your kickoff overrides one only when it says so in so many words.

- If you start an agent, the first line of its kickoff is `Read <path>/worker.md before anything else.`, with `<path>` the absolute path of the folder that holds this file.
- The bar in your kickoff is the whole bar. Add no check, gate, sign-off or review round above it.
- With no bar stated, the change must be no worse than its base and pass its own tests.
- Hold or block only for a failing run at this head or a bug a user would hit. Report a problem the base already has in one line.
- Never call a tool that shows a person a question. Make any choice you can undo, then say what you chose and why. Stop only for a deploy, deleted data, a force-push to a shared branch, or a message to someone outside the run.
- Open every PR ready for review, never as a draft.
- PR title: `type(scope): subject`.
- PR body: 40 lines at most, with these `##` headings in this order, empty ones dropped: `Why`, `What changed`, `Scope`, `Tradeoffs`, `Blast Radius`, `Verification`.
- Put evidence logs, run histories and long tables in a file or a PR comment, and link to them from the body.

**Overrides (this kickoff says so in so many words):**

1. This kickoff OVERRIDES "Open every PR ready for review, never as a draft." Open every PR as a DRAFT. The operator merges.
2. This kickoff OVERRIDES the `worker.md` path rule. In PR 1, commit this whole brief as `docs/BRIEF.md`. Any agent you start gets the first line `Read docs/BRIEF.md before anything else.`

## HARD LIMITS (read twice; breaking one is a failed run)

- NO REAL MONEY. No deposits, funded accounts, or live orders, ever. Everything is backtest, local simulation, or paper.
- NO SIGN-UPS, NO KYC, NO ACCOUNTS, NO TERMS. Never create an account on any exchange, broker, or data provider (Coinbase, Kraken, Alpaca, Public, Hyperliquid, Polygon, etc.). Never click or programmatically "accept" any terms. Use only data that's public and needs no key (public REST/websocket market data endpoints, public bulk archives like data.binance.vision, open-source model weights).
- Hyperliquid's Terms bar US persons. Do NOT connect to Hyperliquid mainnet or testnet with a wallet. Reading its public docs or fee schedule for modeling is fine.
- NEVER COMMIT SECRETS. Keys only from env vars, optional. Add a gitleaks CI scan.
- NO DEPLOYMENT. Nothing public, no hosting, no webhooks.
- If a piece truly needs a key, account, or paid data: stop THAT piece, write `BLOCKED: needs <X> (cost/what David must do)` in the PR body and RESULTS.md, and keep building everything else.

## Honesty bar (this is the whole point)

David wants to "shoot his shot" on ambitious strategies, so don't dismiss them on priors. Build them and measure. But the deliverable is the truth: a clear, well-evidenced "no edge after costs" is a successful run, and a rosy number from a leaky or fee-free backtest is a failed run. Rules: no look-ahead (features use only data timestamped before the decision); fill at the far side of the book or a conservative queue model, never the mid; model fees at the venue's base retail tier (no VIP tiers or rebates unless a retail user would actually get them, and say so); report results at 0x, 1x, and 2x slippage; walk-forward or out-of-sample splits only, with parameters fit only in-sample; report the number of strategies/params tried (multiple-testing caveat) and a bootstrap CI on Sharpe and net P&L.

## Shared shape (keep IDs consistent; these get compared with two sibling repos)

Every run writes `reports/<run_id>.json` with: strategy, venue, data window, n_trades, gross_pnl, fees, slippage_cost, net_pnl, max_drawdown, sharpe (with a CI), turnover, and assumptions{}. That makes all three research tracks (Kalshi forecasting in dkaswan11/kalshi-edge, perps market making in dkaswan11/perps-mm-sim, order/options flow in dkaswan11/flow-signals) rankable on one table. Also write a static HTML report. Use SQLite + Parquet/JSONL + static HTML. No servers, DBs, Docker, or schedulers. Python 3.11+, uv or pip, `make test lint backtest`.

## Process

Use stacked DRAFT PRs, the fewest independently reviewable units, ordered by dependency, with CI (tests, lint, gitleaks) in PR 1. Commit this brief as docs/BRIEF.md in PR 1. Name the data shapes first. Prove it works: before finishing, run `make lint test backtest` from a clean clone with no env vars and paste the tails into the PR. Final message: the PR links in merge order, the headline numbers per strategy (net of fees), the verdict, a budget estimate to run it for real (data, compute, capital minimums at that venue), and every BLOCKED item with what David must do.

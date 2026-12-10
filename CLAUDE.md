# flow-signals: notes for coding agents

This is paper research on whether order flow, options, calendar or indicator signals keep an edge out of sample after fees. **No real money, ever.** Verdicts are in `RESULTS.md`, and every frozen rule is in `docs/PREREGISTER.md`.

## Hard limits (non-negotiable)
- **Paper or demo only.** No live orders, accounts, sign-ups, deposits, KYC or paid data. Never accept a data vendor's terms.
- **Keys.** Never print, log, copy or commit a key (`.env*`, the Alpaca file named by `ALPACA_ENV_FILE`). Free public endpoints only.
- **Git.** No pushes to `main`, no merges, no force-push. Work on `feat/`, `fix/`, `docs/` or `research/` branches and open **draft** PRs.
- **Off limits.** Don't delete anyone's files. Don't edit `.claude/` settings or the `watcher/` hooks in the parent folder.
- **Running jobs.** Don't kill processes you didn't start. Don't restart a job that Claude Code stopped for memory unless asked; this machine has about 8 GB of RAM.
- **Escalation.** Money, keys, accounts, paid data, deletions or a pivot go to `NEEDS_DECISION.md` in the parent folder. Decide everything else yourself and log it in `DECISIONS.md` there.

## Research rules
1. **Pre-register before fetching or running.** Freeze the parameters, splits, costs and GO bar in `preregister*.py` plus `docs/PREREGISTER.md`, and commit first. The commit time is the audit trail. Score each frozen test once.
2. **Count every trial.** A deflated Sharpe deflates over the program-wide count, which includes the stacked drafts and kalshi-edge's 4 (72 after ADR). Baselines and cost grids are comparisons, not trials.
3. **Timing.** Decide at a bar close and fill at the next bar's open. Nothing at or after `t+1` may feed a decision at `t`. Every new signal gets a no-look-ahead test (change or drop later bars; earlier signals must not move).
4. **Costs.** Use `docs/COSTS.md`. Crypto headline: Coinbase Advanced US taker 0.90%, with Kraken 0.80% beside it. A low-cost perp reference (0.05% taker + 1 bp half-spread + 1 bp slippage) is the most generous case, not the US-retail case. SPY/QQQ: $0 commission, 1 bp half-spread, 1 bp slippage per side, stressed at 2×.
5. **Market-neutral rules** are judged on excess return over T-bills at realistic capital, margin included.
6. **Report honestly.** Show gross before net, CIs, by-year results, both halves and the DSR. Post-hoc slices are labelled and never acted on.

## Repo map
- `src/flow_signals/`
  - `data/`: parsers for Binance, Alpaca, Yahoo, CBOE, OCC and SqueezeMetrics. Network fetchers live in `scripts/`.
  - `features/`: intraday 5-minute features, flow and profile.
  - `signals/`: `confluence`, `order_flow`, `gex`, `options_flow`, and `adr` (draft #13).
  - `studies/`: one module per study; each writes `reports/<name>.json`.
  - Shared modules: `backtest.py` (daily simulate), `intraday_backtest.py` (minute event loop), `costs.py`, `metrics.py`, `validation.py` (DSR, PBO via CSCV, placebo, random entries), `preregister.py` (frozen constants; `preregister_adr.py` arrives with #13), `contracts.py` (data shapes).
- `scripts/`: fetchers, the ops runners (`ops_run.ps1`, `run_*.ps1`), and the paper ledger.
- `docs/`: `COSTS`, `DATA_CONTRACTS`, `DATA_SOURCES`, `PREREGISTER`, and one doc per study (`CONFLUENCE`, `GEX`, `VRP`, `ADR`, ...).
- `data/`: git-ignored, raw and processed parquet. Scheduled tasks run from a pinned detached worktree, `..\flow-signals-ops`, not this checkout. Don't move that pin casually (docs/OPS.md on #11).

## Data contracts
These follow `docs/DATA_CONTRACTS.md`.
- Bars: `symbol, venue, ts (open time, ISO-8601 UTC), timeframe, open, high, low, close, volume, taker_buy_volume?`. `store` rejects a frame missing a column.
- Report JSON keys are `contracts.REPORT_KEYS`.
- Minute files are `data/processed/*_1m.parquet` (SPY/QQQ/VIXY: tz-aware New York `ts` plus `session`). The ADR perps files are `adr_<sym>_1m.parquet` with epoch-ms `ts`.

## Commands (Windows: use `.venv\Scripts\python.exe`)
- Tests: `python -m pytest -q`. For a narrow target: `python -m pytest tests/test_adr.py -q`.
- Lint: `python -m ruff check src tests scripts` **and** `python -m ruff format --check src tests scripts`. Run both before every push; CI runs `make lint test backtest`.
- A study: `PYTHONPATH=src python -m flow_signals.studies.<name>`.
- Encoding: set `PYTHONIOENCODING=utf-8`, or write output to a file, because the console is cp1252.

## Slowness is a bug
If a step is slow, fix the default path (cache, parallelise, a narrower test target, chunking to save memory) instead of waiting it out.
- Timebox a speedup to about 3 minutes. If it isn't green by then, revert it and move on.
- Only optimise what will run again.
- Never trade away accuracy, verification or scope for speed.

This idea comes from @shinboson's slow-turn-retro post. The Stop-hook version is a proposal only (docs/IDEAS_CLAUDE_CODE.md); `.claude/` is not edited here.

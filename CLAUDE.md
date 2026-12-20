# flow-signals

Order-flow, options-flow and Kronos research track. Specs: docs/BRIEF.md.

## Checks
CI runs `make lint test backtest` on Ubuntu. `make` isn't installed on this Windows machine, so run the same steps with the repo venv:
- `.venv\Scripts\python -m ruff check src tests scripts`
- `.venv\Scripts\python -m pytest -q`
- `.venv\Scripts\python -m flow_signals backtest` (slower; CI runs it too)

## Rules
- Paper, demo or public-data simulation only: no live orders, no real money, and no sign-ups, KYC, accounts or accepted terms. Alpaca means the paper host only.
- Keys are read at runtime from env vars or `..\.env.alpaca` in the parent trading folder. Never open, print or commit them.
- Work on a branch and open a draft PR; David merges. No pushes to main, force-pushes or branch deletes.
- Results must be honest: no look-ahead, fees and slippage included, walk-forward or out-of-sample only, preregistered in docs before you look, and every trial counted.
- Ask first (NEEDS_DECISION.md in the parent trading folder) before deleting anything, overwriting a file you didn't create, or anything involving money, keys, accounts or paid data.
- The master handoff with goal, numbers and next steps is kalshi-edge/HANDOFF.md.

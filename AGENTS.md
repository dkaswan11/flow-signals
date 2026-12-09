# Agent rules

Every coding agent in this repo follows these rules. Task briefs do not repeat them.

## Safety

Paper trading only. Orders use the Alpaca paper endpoint `https://paper-api.alpaca.markets` (`PAPER_BASE` in `src/flow_signals/vps1/broker.py`). That module asserts the paper base URL through `assert_paper_url`, which refuses the live host `api.alpaca.markets`. Market data stays on `data.alpaca.markets` (`guard_url` in `src/flow_signals/data/alpaca.py`).

No real money, live accounts, sign-ups, or deposits.

Keys load only through `flow_signals.data.alpaca.load_keys` from the local `.env.alpaca` file (default `C:/Users/kaswa/dev/trading/.env.alpaca`). Never print, log, or commit secrets (`.env*`, `webhook.secret`). gitleaks runs in CI (`.github/workflows/ci.yml`).

## Git and PRs

Work on a branch and open a draft pull request. Do not merge, push to `main`, force-push, or delete branches. The owner merges.

The PR title is `type(scope): subject`. The body is at most 40 lines, with these sections: Why, What changed, Scope, Tradeoffs, Blast Radius, Verification.

Commits go out as the repo owner, with no bot co-author trailers.

## Done means

The full pytest suite and ruff (check and format) pass locally: `make test`, `make lint`, and `python3 -m ruff format --check`. CI is green.

Each task states its acceptance check up front. Mark the PR ready only when CI is green.

## Windows scheduled tasks

Run them hidden via the wscript `.vbs` launcher pattern (`scripts/run_vps1_hidden.vbs`, `scripts/run_tpc1_hidden.vbs`). WakeToRun stays off.

Do not edit scheduled tasks or the ops checkouts (`flow-signals-vps1-ops`, `flow-signals-tpc1-ops`) from a PR.

## Working style

Keep diffs small. One concern per PR. Test behavior, not implementation.

Keep a progress note in `PROGRESS.md` after each verifiable step so an interrupted run can resume. Delete it before marking the PR ready; it never lands on main.

Ask instead of guessing on anything that touches orders or money.

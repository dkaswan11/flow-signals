# Scheduled local tasks (paper only)

Four Windows tasks run under David's user account. All write local files only: no broker,
no orders, no accounts, no keys.

| Task | When (ET) | Wrapper | Writes |
| --- | --- | --- | --- |
| flow-signals OCC archive | weekdays 08:30 | `scripts/run_occ_archive.ps1` | `data/archive/occ/<day>/{SPY,QQQ}.parquet` |
| flow-signals VRP paper ledger | weekdays 16:20, 19:00 backstop | `scripts/run_paper_vrp.ps1` | `data/paper/vrp_ledger.csv` |
| flow-signals crypto TSMOM ledger | Mondays 09:00 | `scripts/run_paper_crypto.ps1` | `data/paper/crypto_tsmom_ledger.csv` |
| flow-signals ADD paper ledger | daily 09:15 | `scripts/run_paper_add.ps1` | `data/paper/add_ledger.csv` (each finished UTC day's ADD v4.0 signals and paper fills, BTC and ETH) |

## Where the tasks run: a pinned worktree
The tasks run from `C:\Users\kaswa\dev\trading\flow-signals-ops`. That's a git worktree
detached at a reviewed commit. They don't run from the dev checkout, because research work
switches branches there, and a branch without the paper code would break Monday's run.
`scripts/ops_run.ps1` sets `PYTHONPATH=<worktree>\src` and refuses to run (exit 2,
"PREFLIGHT FAILED" in the log) if `flow_signals` imports from anywhere else. It reuses the dev
checkout's `.venv` because nothing new is installed.

- **Move the pin to a newer reviewed commit:** run
  `git -C ..\flow-signals-ops checkout --detach <sha>`, then a `--dry-run` of each wrapper.
  - Git keeps the ledger and archive files the tasks wrote, unless the new commit changes
    those same files.
  - If git refuses, copy `data\paper` and `data\archive` aside, check out, and copy them back.
  - Don't use `git stash`: the stash stack is shared with the dev checkout.
- **Commit the forward record:** copy `data/paper/vrp_ledger.csv` and new `data/archive/occ/*`
  from the worktree to a branch in the dev checkout, then open a draft PR.

## Checks
- **Setup check on any day.** These fetch live data and write nothing:
  `powershell -File scripts\run_paper_vrp.ps1 --dry-run` and
  `powershell -File scripts\run_occ_archive.ps1 --dry-run`
- **Health:** `python scripts/ops_check.py` (run in the worktree with `PYTHONPATH=src`).
  - It reads `logs/*.status.json`, the ledger and the archive folders.
  - It flags a failed or stale last run, a missing archive day, an expired ledger row that
    was never settled, and a holiday table that runs out within 60 days.
  - Exit 1 means something needs a look.

## Failure behaviour
- **OCC archive:**
  - Each symbol is retried 3 times (30/60 s backoff).
  - A page that parses to fewer than 1,000 rows, zero total OI or fewer than 5 expiries is
    rejected. The raw text is kept and the run exits 1.
  - A second run on the same day skips symbols that are already archived.
- **VRP ledger:**
  - Each fetch is retried 3 times (60/120 s backoff).
  - The ledger is written atomically.
  - A due-but-skipped week is logged as `DUE BUT SKIPPED` with the reason.
  - The task time limit is 30 minutes, which leaves room for the worst-case retries.
- **Laptop asleep or logged off:** the tasks run only while David is logged on.
  - "Run as soon as possible after a missed start" is on.
  - A missed 16:20 run is covered by the 19:00 backstop the same day.
  - A whole missed Monday loses that week's entry. The script never back-fills a past week,
    by design, because a late entry would use quotes it could not have had.

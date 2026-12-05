# PROGRESS - TPC-1 worktree (V11 brief)

NEXT: S3b - push feat/tpc1-confluence and open the stacked DRAFT PR.

## State (2026-12-04 21:10 ET)
- Branch feat/tpc1-confluence, stacked on feat/vps1-spy-put-spread (9e64dc3, PR #24).
- Commits: 51502fd (tpc1 core), a8162f3 (ledger/data), cd32fa0 (book), 822d9f7 (runner/CLI/
  launchers; scripts/vps1.py --tpc-root), e1fbd09 (tests), 6f63f64 (docs/TPC1.md).
- Tests: full offline suite 292 passed (24 in tests/test_tpc1.py); ruff check + format clean.
  Command: `$env:PYTHONPATH="src"; ..\flow-signals\.venv\Scripts\python.exe -m pytest -o addopts="" -q`
- Nothing has called Alpaca from this worktree yet. No approval file exists.

## Conflicts / choices (copy to trading\PROGRESS.md)
- Half size: TPC-1 section says gex_neg AND iv_stress; combined-book section says either -> one
  account, stricter rule applies (either, or unknown).
- bs.py gamma already carried e^(-qT) on main; regression test added (note was stale).
- q = 1.2% is the note's unverified placeholder.
- TPC-1 note's build spec (run from flow-signals-ops, order tasks, wake-to-run) vs brief (own
  pinned checkout, dry-run tasks, no wake): followed the brief.
- 12% credit floor vs $0.25 floor: both enforced (max).
- grade.py (BH-FDR, bootstrap, random baseline) deferred to the day-30 review.
- Sim R: stop before target on the same bar; time stop at the 7th session close.

## Log
- 21:10 committed step 3 work in 6 chunks; wrote PLAN.md/PROGRESS.md.

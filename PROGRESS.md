# PROGRESS - TPC-1 worktree (V11 brief)

NEXT: V11 complete. Next is the Startup study in its own worktree flow-signals-startupio (see PLAN.md); its PLAN/PROGRESS live there.

## State (2026-12-04 21:20 ET)
- PR #25 (draft, stacked on #24), head f846e79 + handoff commit. PR #24 head 9e64dc3.
- Pins: flow-signals-vps1-ops @ 9e64dc3, flow-signals-tpc1-ops @ f846e79.
- Tests: 293 full suite, 25 TPC-1. ruff clean.
- Tasks (hidden wscript, dry run, no wake): VPS1 entry Mon 10:00; VPS1 report = combined report weekdays 18:30 (tpc1-ops);
  TPC1 scan 16:20, entry 09:25, manage 09:35/15:55. Verified: no --paper-orders, no approval file.
- Verbatim dry-run outputs, conflicts and NEEDS_DECISION: trading\PROGRESS.md "Update 2026-12-04 21:15 ET".

## Log
- 21:10 committed step 3 in 6 chunks; PLAN/PROGRESS written.
- 21:06 pushed, draft PR #25; PR #24 body updated.
- 21:08-21:12 step 4: pins, dry runs, fixes 1132249 + f846e79, tasks created/verified.
- 21:20 trading PROGRESS/DECISIONS, vault, PR #25 body updated.
- 2026-12-05 CI fix: scipy was undeclared (CI ImportError on #24/#25). implied_vol now bisects (e162cad on #24, cherry-picked f60f59c here); 293 local tests pass. Ops checkouts left pinned (local venv has scipy). Startup study done in flow-signals-startupio (PR #26).

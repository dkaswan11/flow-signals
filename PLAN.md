# PLAN - Startup.io confluence study (BRIEF_2026-12-04_STARTUPIO_CONFLUENCE.md + addenda 1-4)

Every resume: read docs/STARTUPIO_CONTEXT.md, then this file, PROGRESS.md and git log; continue at
the first unchecked box. Offline CSV analysis only. Data: C:\Users\kaswa\dev\trading\data\startupio\
(never committed). Cache/large outputs: C:\Users\kaswa\dev\trading\data\startupio\results\.
Draft PR only, commits as David without trailer, no comments restating code, no fmt: skip.

- [x] 0 Worktree research/startupio-confluence off origin/main d0af26b; docs/STARTUPIO_CONTEXT.md (2fe21c2)
- [x] 1 PLAN.md + PROGRESS.md
- [x] 2 Read sources once in full (rules note 057231b, deep reference, official docs, chart-reading,
      signal-capture, feasibility, indicator-rules); repo conventions (exit sweep, DSR/PBO, costs)
- [x] 3 Loader by position (28 cols, X Bar 2 Down) + offline tests
- [x] 4 Signal-structure checks that use no returns: polarity sanity, square position, pivot-structure
      (retroactive stamping), cross-layer overlap; write findings
- [x] 5 docs/STARTUPIO_PREREGISTER.md: "Why these hypotheses", atoms, combos, R1-R5, exits,
      management, stages, WF + holdout dates, costs, DSR/null/PBO, lag test, bars, frozen trial count.
      COMMIT before any return is computed
- [ ] 6 Backtest engine (next-open, stop-first, gaps, partials, adds, costs, borrow) + tests
- [ ] 7 Stage A entry search in-sample (cached per instrument x timeframe x side)
- [ ] 8 Stage B exits + management on top-K, in-sample (cached)
- [ ] 9 Walk-forward OOS for the selection rule; author-rule rows; baselines
- [ ] 10 Best-of-N null (reruns Stage A+B selection), DSR at cumulative N, PBO, selection decay
- [ ] 11 Lag test (k = 0,1,2,3,5) + regimes on finalists
- [ ] 12 One-shot holdout for frozen finalists (decision rule fixed beforehand)
- [ ] 13 scripts/startupio_repaint_check.py + synthetic test
- [ ] 14 docs/STARTUPIO_CONFLUENCE.md + small finalists CSV; ruff + full suite
- [ ] 15 Draft PR; trading PROGRESS.md/DECISIONS.md; vault; final summary

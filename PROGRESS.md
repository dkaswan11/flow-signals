# PROGRESS - Startup.io confluence study

NEXT: study complete (PR #26, verdict DROP). Remaining only on request: repaint check when David exports again (scripts/startupio_repaint_check.py old.csv new.csv).

## State (2026-12-04 21:25 ET)
- Worktree C:\Users\kaswa\dev\trading\flow-signals-startupio, branch research/startupio-confluence off d0af26b.
- Commits: 2fe21c2 docs/STARTUPIO_CONTEXT.md.
- No returns computed yet. Preregistration not written.
- Python: ..\flow-signals\.venv\Scripts\python.exe, PYTHONPATH=src.

## Log
- 21:25 STEP 0 done; PLAN/PROGRESS written.
- 21:40 steps 2-3: sources read; loader by position + 4 tests (src/flow_signals/startupio/load.py).
- 21:50 step 4 structure checks (scripts/startupio_structure.py -> data\startupio\results\structure.json; no returns):
  polarity matches the author map on all 10 files (FV rising at 98-99.6% of neg_cross, <=1.4% of pos_cross);
  Up Square at 0.77-0.91 of the 20-bar range, Down Square 0.17-0.25. Continuation diamonds are NOT stamped
  on the pivot bar (centered-window pivot share 0-0.8% vs 6-7% base; the swing extreme sits 2-5 bars BEFORE
  the signal in ~70%): printed on a confirming bar, so next-open entry is honest w.r.t. pivots (repaint is
  still unverified). Triangles are past-only highs/lows. Dynamic Support changes only on cont_up bars,
  median 0.7% (SPY 1D) below that bar's low. Flow Level is NOT a binning of Flow Value (level 0 spans FV
  -20..+24; the rules note was wrong). Overlap SPY 1D: bravo_live~fv_pos 0.68, bravo~echo 0.54,
  mountain>=3~echo 0.08 (Mountain is the most independent layer).
- 22:05 step 5 PRE-REGISTRATION committed 669e171 (docs/STARTUPIO_PREREGISTER.md + src/flow_signals/preregister_startupio.py): 52,206 trials this round, cumulative 52,786. No returns computed before this commit.
- 22:25 step 6 engine + atoms committed (src/flow_signals/startupio/{atoms,engine}.py; 10 engine tests). ~20 ms per config.
- 22:40 step 7 Stage A done (21 s, cache A_*.npz). Stage B + author launched (cache B_*, R_*, RB_*). Re-run the same command to resume; finished chunks are skipped.
- 22:55 evaluate.py + grid.py + scripts/startupio_evaluate.py committed (holdout guarded: refuses a second run).
- 23:00 step 13 repaint check script + tests (3) committed early while Stage B runs.
- 23:35 step 8 done: Stage B 95,508 configs (union of fold top-20: 63/55/33/50/43 entries), author 8,920 -> evaluated this round 109,474; cumulative N for DSR 110,054 (> frozen 52,786). Smoke test eq_1D_long: full pick filter(oversold, mtn_gt0) bracket 1.5ATR/2R IS +162 bp/trade (78 trades, Sharpe 0.66) but WF OOS Sharpe 0.03, -9.5 bp/trade.
- 00:05 first evaluation pass crashed at cr_1H (no WF blocks) after the 5 scopes + 26 author rows; fixed (2180482) and rerun with per-row checkpoints. Partial results seen: best-of-N null p eq_1D_long 0.12, eq_1D_short 0.99, cr_1D_long 0.005, eq_1H_long 0.16, eq_1H_short 0.09. cr_1D_long pick = pair(white_bull, dr_break, w3) + 1 ATR/5R. Author rows: ETF R-rules near zero/negative IS; crypto R1/R2/R4/R5 strongly positive IS and WF (crypto drift: check baseline bar).
- 00:40 evaluation.json complete (38 rows: 5 scope picks + 33 named author rows). PRE-HOLDOUT DECISION (written before scoring the holdout): every row fails >= 1 frozen bar; DSR at N=110,054 fails for all (max 0.54, cr_1D_long pick). Closest: cr_1D R-family pick fails only DSR (0.008); cr_1D_long scope pick fails wf CI, DSR, baseline. So the round verdict is DROP for every finalist regardless of the holdout; the holdout is scored once next for reporting.
- 00:55 holdout scored once (data\startupio\results\holdout.json); docs/STARTUPIO_CONFLUENCE.md + reports/startupio_tables.md + reports/startupio_finalists.csv. Verdict DROP (0/38). Full suite 217 passed, ruff clean.
- 01:00 draft PR #26 opened; trading logs + vault updated.

# PROGRESS - Startup.io ROUND 2

NEXT: step 4 (H8 proxy fidelity) or step 6 if stocksREADY.txt exists. Preregistration frozen at 394c6b8.

## State (2026-12-05 ~00:15 ET)
- Worktree C:\Users\kaswa\dev\trading\flow-signals-startupio-r2, branch research/startupio-round2 off
  research/startupio-confluence (4281dba). Commits: 702c380 docs/DAVID_IDEAS.md.
- data\startupio\stocks\ does NOT exist yet (no READY.txt): do non-stock work first.
- Theme feed present: data\startupio\theme_strength\ (theme_strength_daily.csv etc.).
- Round 1: N = 109,474 evaluated, cumulative 110,054. Round-1 holdout burned for SPY/QQQ/IWM/BTC/ETH.
- Python: ..\flow-signals\.venv\Scripts\python.exe, PYTHONPATH=src.

## D-ID status
- D1 exits: round 1 done; carried as frozen exit variants. D2 author rules: round 1 done; carried (H2, H7).
- D3 theme: feed landed; gate hypothesis pending. D4 management: carried (add/hold) pending.
- D5 stocks/abstract: pending (data not here yet). D6 MTF: pending (headline H1).
- D7a entry timing: pending (H9). D7b intrabar entry: PARKED (needs live alert logging).

## Log
- 00:15 round 2 started; CI fix for #24/#25 (scipy) done first (e162cad / f60f59c).
- 00:35 step 2: mtf.py (close times, as_of with extra_lag), theme.py (theme_gate, pass-through), load.py stock lookup (READY.txt required); 11 tests pass.
- 00:55 step 3 PRE-REGISTRATION committed 394c6b8: 14 hypotheses, N2=88, cumulative 110,142. No stock data present at freeze time (stocks folder absent).

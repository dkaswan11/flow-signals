# PROGRESS - Startup.io ROUND 2

NEXT: round 2 complete (PR #27). Forward paper ledger runs weekdays 18:45 once fresh exports land in datastartupiowd_drop. Repaint check after David re-exports SPY 1D.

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
- 01:20 step 5 (scripts/startupio_r2_etf_crypto.py -> data\startupio\results_r2\H7.json, H1e.json; in-sample-informed):
  H7 crypto daily: all 5 rules earn less per day than BTC/ETH buy-and-hold over WF (best 11.6 vs 17.0 bp/day) and none beats the random p90 per trade; burned holdout negative for 4/5; R5 X0.25% top-half first pink (round-1 pick) WF +204 bp/trade (CI>0), burned holdout +70 (51 trades), lag1 +195, retail -96 -> only forward-test candidate (fails baselines).
  H1e alignment HURTS: ETF long 60m trigger + 1D gate +2.6 bp/trade vs trigger alone +13.2 (WF); ETF short -9.2 vs -13.4; crypto 60m+1D -66 vs -10.7 (exploratory); ETF 1D + weekly-from-daily -49 vs -3.5.
  E2 implementation note (decided before scoring): if the Dynamic level is on the wrong side, E2 keeps the trade without a stop.
- 01:35 step 4 H8 proxy fidelity (results_r2\H8_fidelity.json): Flow Value corr 0.92-0.95 PASS on all 10 files; diamond event F1 0.33-0.51 FAIL (bar 0.80); Mountain level agreement 0.37-0.55 FAIL (bar 0.80); Dynamic Support median error 0.15-0.7% (passes on 1H/SPY 1D, fails crypto 1D). Proxy NOT usable as a feed; stopped per preregistration.
- 02:05 stock runners built + tested offline (src/flow_signals/startupio/{r2,r2score,r2book,r2meta,r2entry}.py; tests/test_startupio_r2.py 6 tests; full suite 230). Next: scripts/startupio_r2_stocks.py (structure check -> frozen dates addendum -> H1a-d, H2, H10, H3, H4, H5, H6, H9) once stocks\READY.txt exists.
- 09:25 scripts/startupio_r2_stocks.py committed; smoke-tested end-to-end on synthetic exports (STARTUPIO_DATA=<temp>, ~5 min). Real stock exports have NOT arrived (no data\startupio\stocks\).
- 09:45 ETF\/crypto parts done (results_r2\H4_H5_H9_etf_crypto.json); docs/STARTUPIO_ROUND2.md interim written. SMA200 hold baseline (inline calc): ETF WF Sharpe 0.66, crypto WF 1.14 (max DD -58%), crypto burned holdout -0.115.
- 09:55 draft PR #27 opened (interim, stacked on #26); trading PROGRESS/DECISIONS updated; NEEDS_DECISION: stock exports.
- 10:25 stocks landed 09:35 (Addendum 7: 39 tickers). Structure + frozen dates + SPAC mask committed as preregistration addendum A (20a7830). Daily WF 2021-01..2025-05, 60m WF 2021-07..2026-05; holdouts 2025-06-01 / 2026-06-01 .. 2026-12-01.
- 11:30 discovery (primary24) partial, files results_r2\stocks_discovery_primary24_*.json:
  H1 ladder: 60m trigger alone +59 bp/trade WF; +4H +18, +4H+1D +14, +all 4 +21 -> alignment HURTS per trade. Shorts negative. H1L long +31/+38, H1d long +258/+266 (Sharpe 0.61-0.65 vs EW 1.08). None beats random p90 except H1L/H1d marginally; CIs span 0.
  H2 R5 X0.25% POS0.5 first pink: WF +353 bp/trade, 822 trades (472 eff), CI daily [5.4, 21.9] bp, Sharpe 1.54 vs EW 0.99, random p90 194, lag1 +209, 2x +336, DSR N2 0.929 (cumulative 0.113), plateau flat (6 neighbours 340-353 bp, Sharpe 1.43-1.54; results_r2\stocks_discovery_primary24_R5_plateau.json, descriptive). Daily mean 13.5 bp < EW 19.8 (lower exposure).
  H10 theme-gated R5 +582 bp, Sharpe 1.49, DSR 0.80. H2 R1/R1b: Sharpe 0.93 < EW 0.99. H3 rank loses to 60d momentum. H4 F1/F2 Sharpe 1.10/1.12 vs EW 0.99 with lower DD, lower mean. H10 hold-while-hot Sharpe 1.34 DD -20%, DSR 0.81. H9: 60m triggers raise bp/trade (62-100 vs 31) but miss winners.
- 12:30 pre-holdout decision committed 523629a; holdout scored once (results_r2\stocks_holdout_primary24_*.json, R5 extras in stocks_holdout_primary24_R5_extra.json):
  H2 R5 X0.25% POS0.5 first pink (primary24): holdout +24.1 bp/trade (418 trades, 205 eff), 2x +7.1, lag1 +7.0, Sharpe 0.19 vs EW 0.64, random median 46 / p90 119 -> KEEP by the frozen rule (>0 at 1x and 2x, >=30 trades) but the edge collapsed vs WF (+353); weak evidence -> forward paper test (pre-registered rule).
  H10 theme-gated R5 holdout -35 -> not forwarded. H2 R1 +71 (Sharpe 0.32), R1b -72, H10 R1 -228, H10 R1b -100.
- 14:10 forward ledger built (scripts/startupio_fwd.py, 2415437): pinned checkout flow-signals-sufwd-ops, feed folder data\startupio\fwd_drop\, hidden task 'flow-signals STARTUPIO forward ledger (paper)' weekdays 18:45, test run exit 0, no orders, no wake. Earlier all39 discovery stopped at the 2h background limit; resumed from checkpoints.
- 14:40 final docs/STARTUPIO_ROUND2.md + reports/startupio_round2_rows.csv (13 KB) + tables. Verdict: H2 R5 KEEP by frozen rule (weak holdout) -> forward paper; everything else DROP; D6 alignment hurts.
- 15:05 all39 H5/H6 finished and appended to docs/STARTUPIO_ROUND2.md. Round 2 complete.

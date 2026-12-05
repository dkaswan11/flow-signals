# PLAN - Startup.io ROUND 2 (BRIEF_2026-12-04_STARTUPIO_ROUND2.md + addenda 5-6)

Every session: read docs/STARTUPIO_CONTEXT.md, docs/DAVID_IDEAS.md, then this file, PROGRESS.md and
git log; continue at the first unchecked box. Round 1 = docs/STARTUPIO_CONFLUENCE.md (DROP, PR #26).
Branch research/startupio-round2, stacked on research/startupio-confluence (#26). Draft PR only.
Data: data\startupio\ (ETF/crypto), data\startupio\stocks\ (ONLY if READY.txt exists),
data\startupio\theme_strength\. Cache: data\startupio\results_r2\. No raw exports committed.
No order endpoints, no approval files, hidden launchers only, no comments restating code.

- [x] 0 Worktree off round 1; CONTEXT inherited; docs/DAVID_IDEAS.md (702c380)
- [x] 1 PLAN.md + PROGRESS.md (round 2)
- [x] 2 Code needing no new data: stock-aware loader (by position), HTF as-of join on bar CLOSE times
      + no-lookahead tests, theme_gate(ticker, date) hook + test (D3)
- [ ] 3 docs/STARTUPIO_ROUND2_PREREGISTER.md: why round 1 failed, <=15 hypotheses (H1 MTF headline
      D6, H2 stocks D5, H3 ranking, H4 filter/sizing, H5 magnitude, H6 meta-label, H7 crypto, H9 D7
      entry timing, theme gate D3), frozen configs N2, date RULES for stock WF/holdout, bars.
      COMMIT before scoring anything
- [ ] 4 H8 proxy fidelity on existing files (enabler, not a trading hypothesis)
- [ ] 5 H7 crypto daily (in-sample-informed) + H1 2-TF on ETF/crypto (in-sample-informed)
- [ ] 6 Stocks: when READY.txt exists - structure check (lengths, stamps, 4H/1W conventions,
      polarity, pivots); freeze exact WF/holdout dates from the rule (addendum commit, no outcomes)
- [ ] 7 Stock hypotheses discovery + walk-forward (H1 ladder table n=1..4, H2, H3, H4, H5, H6, H9, theme)
- [ ] 8 Nulls, DSR (N2 and cumulative), plateau, lag (incl. HTF extra-bar lag), regimes
- [ ] 9 Pre-holdout decision commit; one-shot stock holdout
- [ ] 10 Forward paper ledger for best 1-2 survivors (only if they clear the bars / all but DSR),
       CSV-drop feed, hidden task, docs setup/undo
- [ ] 11 docs/STARTUPIO_ROUND2.md (D1-D7 status, tables), reports CSV; ruff + full suite
- [ ] 12 Draft PR (stacked on #26); trading PROGRESS/DECISIONS; vault; summary

D-ID map: D1 exits -> frozen exit variants (step 3); D2 author rules -> H2/H7; D3 theme -> theme gate
hypothesis + H6 feature (steps 2-3, 7); D4 management -> same-side add/hold variant in H1 (step 3);
D5 stocks/abstract uses -> H2-H6, H8; D6 multi-timeframe -> H1; D7a entry timing -> H9; D7b intrabar
entry -> PARKED (needs alert logging).

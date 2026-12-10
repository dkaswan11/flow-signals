# David's ideas ledger: Startup indicator study
Single source of truth for every idea David gives Maven. Engineering Lead mirrors each ID into Claude's PLAN.md (round 2) and reports its status back by ID. Ideas are never dropped silently: each ends as TESTED (result), FOLDED INTO (other ID), or PARKED (reason, David told).

| ID | Date/time ET | David's idea (his words, trimmed) | How to test | Status |
|---|---|---|---|---|
| D1 | Dec 4 18:00 | Trade setup matters: stop loss and TP levels, maximize profit, where to take profits, for every strategy | Exit menu (ATR, Dynamic S/R, swing, %, R, scaled TP1-3 + BE, trailing, time). Round 1: structure stops beat ATR by 76-126 bp on crypto longs | Round 1 done; carry the best stop types into round 2 |
| D2 | Dec 4 18:10 | Study sunxliao's X posts for how he uses the indicators; use as confluence | R1-R5 rules (vault 057231b). Round 1: crypto R5 best survivor | Round 1 done; carry into round 2 |
| D3 | Dec 4 18:20 | Theme/news layer: what's trending, where money flows, which tickers; "pinch of salt" add-on | Research Bot builds theme-strength series + sunxliao ticker history; test as gate | Round 2 (Research Bot building) |
| D4 | Dec 4 18:33 | Adjust or exit trades on an incoming opposite diamond (signal-driven management) | Round 1: counter-signal exits HURT longs 56-80 bp; same-side add/hold HELPED 40-109 bp | Round 1 done; keep add/hold, revisit exits per timeframe |
| D5 | Dec 4 23:09 | Don't drop it. Focus on specific tickers instead of ETFs; think abstractly about other uses of the suite | 24 theme stocks; cross-sectional ranking; filter/sizing on a baseline; magnitude/volatility (options); meta-labeling; crypto R-rules vs buy-and-hold; OHLCV approximation | Round 2 |
| D6 | Dec 4 23:11 | Align confluences across different timeframes | Headline hypothesis: agreement on 1W/1D/4H/60m (2, 3, 4 TFs), higher TF gates, lower TF triggers, closed bars only | Round 2 HEADLINE |
| D7 | Dec 4 23:17 | Is entering on the next candle smart? Maybe the trade is decided on the daily candle but entered within that day on a shorter timeframe | (a) Daily signal at close of day D, then on day D+1 enter on a 60m trigger (hourly blue diamond, Echo blue cross, touch of daily Dynamic Support, reclaim of the first-hour high) or a limit at a level, with the stop under the intraday structure. Compare vs the D+1 open on entry price, stop distance, R multiple, fill rate and missed winners. Also a 1-3 day entry window. (b) Entering DURING day D before the daily bar closes needs the live intrabar indicator state, which the CSVs don't have. Test later via alert logging (this doubles as the repaint check) | Round 2; pairs with D6. (b) waits for alert logging |

## Hard limits (unchanged)
Paper only. No merges, draft PRs only. Claude uses PLAN/PROGRESS handoff. Hidden launchers.

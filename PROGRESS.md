# PROGRESS - Startup.io alert-email ingest (feat/startupio-alert-ingest)

NEXT: step 6 hidden launcher (scripts/run_startupio_alert_ingest_hidden.vbs + .ps1), no task registration.

- Dec 5, 3:55 PM ET: worktree created off research/startupio-round2 @ cd4904f by Engineering Lead.
  No TradingView alert emails exist in David's Gmail yet (only receipts, login notices, promos from
  noreply@/hello@tradingview.com to kaswan.david@gmail.com), so fixtures are rendered from real
  export rows through the templates in PLAN.md.
- step 1 done: src/flow_signals/startupio/alerts.py (AlertRecord, Reject, parse, TEMPLATES, FIELDS, sessions, last_closed_session). Commit bc2c914.
- step 2 done: tests/fixtures/startupio_alerts/{build_fixtures.py, gmail_20261204T2200.jsonl (17 msgs: NVDA/PLTR/QUBT Dec 2-4 BRAVO+ECHO, PLTR Dec 4 ECHO missing), gmail_20261204T2300.jsonl (wrapped+entities QUBT dup, NVDA conflict close 139.99 later fired, QUBT NaN later dup, unresolved placeholder, NVDA 60m, m001 repeated)}.
- step 3 done: scripts/startupio_alert_ingest.py (+ dedupe\/daily_bars\/contiguous_tail\/alert_row in alerts.py). Fixture run (--now 2026-12-05T10:00-05:00, temp dirs): 22 messages, 21 records, 8 ok, 1 partial (PLTR 12-04), 2 conflicts, 1 reject, 1 D7b, exit 3.
- step 4 done: scripts/startupio_alert_repaint.py; on fixtures vs real exports: 0 differences on all carried columns (flow_level not carried without MOUNTAIN), exit 0.
- step 5 done: tests/test_startupio_alerts.py, 9 tests (2 use real exports, skipped in CI; both ran here). Full suite passes.

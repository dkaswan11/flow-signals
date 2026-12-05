# PROGRESS - Startup.io alert-email ingest (feat/startupio-alert-ingest)

NEXT: step 2 fixtures (tests/fixtures/startupio_alerts/*.jsonl from real export rows).

- Dec 5, 3:55 PM ET: worktree created off research/startupio-round2 @ cd4904f by Engineering Lead.
  No TradingView alert emails exist in David's Gmail yet (only receipts, login notices, promos from
  noreply@/hello@tradingview.com to kaswan.david@gmail.com), so fixtures are rendered from real
  export rows through the templates in PLAN.md.
- step 1 done: src/flow_signals/startupio/alerts.py (AlertRecord, Reject, parse, TEMPLATES, FIELDS, sessions, last_closed_session). Commit bc2c914.

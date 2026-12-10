# PLAN - Startup.io R5 forward test: TradingView alert-email ingest (EL-9 scope 3)

Goal: the ledger-only R5 forward test (docs/STARTUPIO_FWD.md, scripts/startupio_fwd.py, task
"flow-signals STARTUPIO forward ledger (paper)" 18:45 weekdays, pinned checkout
flow-signals-sufwd-ops) gets daily bars plus Startup indicator values from TradingView alert
emails, with no hand exports. David approved (Dec 5, 3:42 PM ET): "OK to set up parsing of
TradingView alert emails for the R5 forward test". Smallest change: an ingest that turns raw alert
emails into the SAME 28-column daily file the ledger already reads from data\startupio\fwd_drop\,
so the ledger code and its pinned checkout do not change.

Every session: read docs/STARTUPIO_CONTEXT.md (section 2 = the 28 columns by position and which
indicator owns each), docs/STARTUPIO_FWD.md, this file, PROGRESS.md and git log; continue at the
first unchecked box. Branch feat/startupio-alert-ingest (worktree flow-signals-sualerts) off
research/startupio-round2 (draft PR #27). Draft PR only, base research/startupio-round2.
Hard limits: ledger only, no broker, no keys, no orders, no approval files, no network calls from
this code (no Gmail API, no IMAP, no credentials of any kind: email arrives as files written by an
outside agent), hidden launchers only, no push to main, no merges, no force-push, .claude and
watcher untouched, never touch pid 8444, never print .env* or webhook.secret, no raw exports
committed. Do NOT modify flow-signals-sufwd-ops or the scheduled task. Do not change
scripts/startupio_fwd.py behaviour.

## Data flow (fixed; do not redesign)
1. Outside agent (Grok routine, read-only Gmail connector) writes raw emails to
   C:\Users\kaswa\dev\trading\data\startupio\alert_inbox\gmail_<YYYYMMDDTHHMM>.jsonl
   one JSON object per line: {"id": gmail message id, "threadId", "date": RFC3339 UTC,
   "from", "subject", "body": plain-text body (HTML stripped by Gmail, may contain &amp; entities,
   soft line wraps, extra TradingView boilerplate)}. The same message may appear in several files.
2. scripts/startupio_alert_ingest.py (this branch) parses every inbox file, dedupes, and REBUILDS
   its outputs deterministically from all raw input (idempotent: same input -> byte-identical output).
3. The existing ledger reads fwd_drop as today.

## Alert record format (David pastes these templates into TradingView; parse exactly this)
Records start with "SUFWD1|" and end with "|end". key=value fields split by "|". Whitespace and
newlines inside a record must be tolerated (collapse them), HTML entities unescaped first.
BRAVO (daily, every bar close):
SUFWD1|ind=BRAVO|tf={{interval}}|t={{ticker}}|x={{exchange}}|bt={{time}}|fired={{timenow}}|o={{open}}|h={{high}}|l={{low}}|c={{close}}|v={{volume}}|cu={{plot("Continuation Up Signal")}}|cd={{plot("Continuation Down Signal")}}|ut={{plot("Up Triangle")}}|dt={{plot("Down Triangle")}}|us={{plot("Up Square")}}|dq={{plot("Down Square")}}|dc={{plot("Down Circle")}}|uc={{plot("Up Circle")}}|ob={{plot("Overbought Signal")}}|os={{plot("Oversold Signal")}}|x1u={{plot("X Bar 1 Up")}}|x1d={{plot("X Bar 1 Down")}}|ds={{plot("Dynamic Support")}}|dr={{plot("Dynamic Resistance")}}|wbu={{plot("Bullish White Diamond")}}|wbe={{plot("Bearish White Diamond")}}|end
ECHO (daily, every bar close):
SUFWD1|ind=ECHO|tf={{interval}}|t={{ticker}}|x={{exchange}}|bt={{time}}|fired={{timenow}}|fv={{plot("Flow Value")}}|pc={{plot("Positive Cross Event")}}|nc={{plot("Negative Cross Event")}}|end
MOUNTAIN (optional, daily): SUFWD1|ind=MOUNTAIN|tf={{interval}}|t={{ticker}}|x={{exchange}}|bt={{time}}|fired={{timenow}}|fl={{plot("Flow Level")}}|end
D7b (60m, event-only, BRAVO template with tf=60): logged only.
Notes: the two "X Bar 2 Up" columns (16, 18) share one plot title, so they are not carried (blank).
Plot titles above are the export header names; verify each against a real export header in a test.
{{interval}} may be "1D", "D" or "60"; {{time}} is the bar OPEN time in UTC ISO ("2026-12-07T14:30:00Z")
-> bar day = that instant in America/New_York, date part. Numbers may be "NaN" -> blank. A value
still containing "{{" or a plot( call = unresolved placeholder -> reject the record with reason.

## Steps
- [x] 1 Data shape first: a typed AlertRecord (message_id, received, indicator, timeframe, ticker,
      bar_day / bar_time, fired, values dict) and a parse(body, envelope) -> (records, rejects).
      src/flow_signals/startupio/alerts.py. Pure, no I/O.
- [x] 2 Fixtures: tests/fixtures/startupio_alerts/*.jsonl built FAITHFULLY from real export rows
      (take the last 3 daily rows of 3 real tickers from data\startupio\stocks, incl. one small-tier
      ticker, render them through the templates above). Commit only the derived alert text needed
      (a handful of rows, not whole exports). Variants: plain body; HTML-stripped body with &amp;
      entities, soft wraps mid-record and TradingView boilerplate around it; the same message in two
      inbox files; a second alert for the same bar with different values (conflict: keep the
      earliest fired, log it); NaN; unresolved placeholder; ECHO missing for one bar; a 60m record.
- [x] 3 Ingest (scripts/startupio_alert_ingest.py, logic in alerts.py):
      a) dedupe by Gmail message id, then by (ticker, timeframe, indicator, bar_time); keep earliest
         fired; conflicts -> data\startupio\alert_ingest\conflicts.csv.
      b) data\startupio\alert_ingest\bars.csv: one row per (ticker, bar_day) for R.STOCKS daily,
         status ok | partial (one indicator missing) | missing (explicit row: an expected NYSE
         session after the base export's last bar, up to the last closed session, with no complete
         alert pair). NEVER skip silently. Expected sessions: weekdays minus a small hard-coded NYSE
         holiday set covering 2026-12..2027-03 (raise if asked beyond it). A session is closed after
         16:30 America/New_York.
      c) Merged daily file per ticker in fwd_drop: base = newest of (round-2 export via
         load.find_stock_file, any human export in fwd_drop for that ticker), then append ok alert
         bars strictly after the base's last bar, CONTIGUOUS only: stop at the first partial/missing
         session (so the ledger never sees a gap). Columns by position, 28, header identical to the
         export header; uncarried columns blank. File name must be picked by startupio_fwd.latest_export
         (sorted glob "*_<T>, 1D*.csv", last wins), so name it "zz-alerts_<T>, 1D.csv"; never overwrite
         a human export. Write atomically (tmp + os.replace). Unchanged content -> do not rewrite.
      d) D7b: timeframe != daily -> data\startupio\alert_ingest\d7b_events.csv (logged only, every
         carried field, fired vs bar time lag in seconds). Not used by the ledger.
      e) rejects -> alert_ingest\rejects.csv (message id, reason). Status JSON + one-line summary
         printed: messages, records, ok bars, partial, missing (list ticker/day), conflicts, rejects,
         newest merged bar per ticker. Exit 0 normally, 3 if any missing/partial/reject (LOUD).
- [x] 4 Repaint check (scripts/startupio_alert_repaint.py): compare alert-time values in bars.csv
      with a LATER human export of the same bars (fwd_drop or stocks), only on carried columns.
      Report per column: bars compared, differ, late-appearing flags (0->1), disappeared, max abs
      numeric diff. Reuse load.read_positional. Exit 1 if a flag changed.
- [x] 5 Tests (pytest, behaviour not internals): parse every fixture variant; idempotency (run
      twice, outputs byte-identical; same message in 2 files counted once); explicit missing row;
      contiguity stop; ROUND-TRIP: truncate a real export at day N-3, feed alerts rendered from its
      last 3 real rows, merged file equals the real export on carried columns, AND
      startupio_fwd.trades_for gives identical trades on merged vs real for that ticker; plot titles
      in the templates equal the real export header names; repaint script flags a planted change.
- [x] 6 Hidden launcher scripts\run_startupio_alert_ingest_hidden.vbs + .ps1 (same pattern as
      run_startupio_fwd*, waits, logs to logs\startupio_alert_ingest.log, status json). Do NOT
      register any scheduled task.
- [x] 7 Docs: docs/STARTUPIO_ALERTS.md (data flow, templates verbatim, TradingView settings, file
      outputs, plan budget: Plus = 100 technical alerts, 2-month expiry, no watchlist alerts;
      24 tickers x BRAVO+ECHO = 48 daily alerts, +24 D7b 60m BRAVO event alerts = 72). Update
      docs/STARTUPIO_FWD.md feed (c) line to "implemented". Run ruff/format + full pytest.
- [x] 8 Real-data dry run: copy fixtures into a TEMP inbox (not the real one), run the ingest with
      --inbox/--out/--drop pointing at temp folders, then run scripts/startupio_fwd.py --feed <temp
      drop> --root <temp ledger> and save both outputs to PROGRESS.md. Never write the real fwd_drop
      in this step.
- [x] 9 Commit small chunks ("type(scope): subject"), push the branch, open a DRAFT PR against
      research/startupio-round2. Title "feat(startupio): ingest TradingView alert emails for the R5
      forward ledger". Body <= 40 lines with sections Why / What changed / Scope / Tradeoffs /
      Blast Radius / Verification (real test counts and the dry-run output). Record the PR number
      in PROGRESS.md.

When done, reply with one plain summary: PR number, test count, dry-run output, anything that
could not be verified (real TradingView email format and plot-title resolution need David's first
live alert).

# Startup.io R5 forward ledger: TradingView alert-email feed

Feed (c) for docs/STARTUPIO_FWD.md. TradingView alerts email each daily bar's prices and Startup
indicator values; an outside agent copies the emails to a file; `scripts/startupio_alert_ingest.py`
turns them into the same 28-column daily file the ledger already reads. Paper ledger only. No
broker, no orders, no credentials: this code never touches the network or Gmail.

## Data flow
1. TradingView sends one email per alert to the account address (kaswan.david@gmail.com).
2. A Grok routine reads them with the read-only Gmail connector (search and read only) and writes
   `data\startupio\alert_inbox\gmail_<YYYYMMDDTHHMM>.jsonl` (one JSON object per message: id,
   threadId, date, from, subject, body). The same message may appear in several files.
3. `scripts\run_startupio_alert_ingest_hidden.vbs` runs the ingest, which rebuilds every output
   from all inbox files (same input, byte-identical output):
   - `data\startupio\alert_ingest\bars.csv`: one row per ticker and expected session, status
     `ok`, `partial` (BRAVO or ECHO missing) or `missing` (explicit row, never skipped).
   - `conflicts.csv` (a second alert for the same bar with other values; the earliest fired wins),
     `rejects.csv` (unresolved placeholder, bad number, ticker outside the 24), `d7b_events.csv`
     (60m alerts, logged only), `status.json`.
   - `data\startupio\fwd_drop\zz-alerts_<T>, 1D.csv`: the newest base export (round-2 or a human
     export in fwd_drop) plus the ok alert bars on consecutive sessions after it. It stops at the
     first partial or missing session, so the ledger never sees a gap. The `zz-` prefix makes the
     ledger's "last file wins" glob pick it; human exports are never overwritten.
4. The existing ledger task reads fwd_drop unchanged.
Exit codes: 0 complete, 3 something missing, partial or rejected (LOUD), 2 python not found.

## Alert templates (paste verbatim as the alert message)
BRAVO, daily (one per ticker), and D7b 60m (optional, same text):

    SUFWD1|ind=BRAVO|tf={{interval}}|t={{ticker}}|x={{exchange}}|bt={{time}}|fired={{timenow}}|o={{open}}|h={{high}}|l={{low}}|c={{close}}|v={{volume}}|cu={{plot("Continuation Up Signal")}}|cd={{plot("Continuation Down Signal")}}|ut={{plot("Up Triangle")}}|dt={{plot("Down Triangle")}}|us={{plot("Up Square")}}|dq={{plot("Down Square")}}|dc={{plot("Down Circle")}}|uc={{plot("Up Circle")}}|ob={{plot("Overbought Signal")}}|os={{plot("Oversold Signal")}}|x1u={{plot("X Bar 1 Up")}}|x1d={{plot("X Bar 1 Down")}}|ds={{plot("Dynamic Support")}}|dr={{plot("Dynamic Resistance")}}|wbu={{plot("Bullish White Diamond")}}|wbe={{plot("Bearish White Diamond")}}|end

ECHO, daily (one per ticker):

    SUFWD1|ind=ECHO|tf={{interval}}|t={{ticker}}|x={{exchange}}|bt={{time}}|fired={{timenow}}|fv={{plot("Flow Value")}}|pc={{plot("Positive Cross Event")}}|nc={{plot("Negative Cross Event")}}|end

Plot titles are the export header names (tested against a real export). The two "X Bar 2 Up"
columns share one title and are not carried (blank). Flow Level (Mountain) is not carried; R5 does
not use it. Alert values may be rounded to the indicator's display precision; the repaint check
measures that against later exports.

## TradingView settings (per ticker)
- Chart: the ticker on 1D with Bravo and Echo added.
- BRAVO alert: condition Bravo / Dynamic Resistance / Greater Than / value 0; trigger Once per bar
  close; name `SUFWD BRAVO 1D <TICKER>`; message = BRAVO template; notification Send email.
- ECHO alert: condition Echo / Flow Value / Greater Than / value -1000000; trigger Once per bar
  close; name `SUFWD ECHO 1D <TICKER>`; message = ECHO template; Send email.
- D7b (optional): on the 60m chart, condition Bravo / Continuation Up Signal / Greater Than / 0;
  Once per bar close; name `SUFWD BRAVO 60 <TICKER>`; BRAVO template; Send email.
- Budget on Plus (ends about 2027-01-04): 100 technical alerts, 2-month expiry, no watchlist
  alerts. 24 tickers x 2 = 48 daily alerts; with D7b 72.

## Repaint check
`python scripts/startupio_alert_repaint.py` compares the alert-time values in bars.csv with a later
human export of the same bars, on carried columns only, and exits 1 if a flag changed.

## Undo
Delete the alerts in TradingView, stop the routine, and delete `fwd_drop\zz-alerts_*.csv`; the
ledger falls back to the round-2 exports.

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
Only tickers in `CONFIGURED` (scripts/startupio_alert_ingest.py; now NVDA) make a missing or
partial session LOUD; add a ticker there in the same change that records its alerts going live.
The other tickers' sessions still get rows in bars.csv and are listed in status.json under
`not_configured_missing` / `not_configured_partial`, without exit 3. Rejects are always LOUD.

## Alert templates (paste verbatim as the alert message)
BRAVO, daily (one per ticker; its last five fields are the literal text `NaN`, see the 20-plot limit below), and D7b 60m (optional, same text):

    SUFWD1|ind=BRAVO|tf={{interval}}|t={{ticker}}|x={{exchange}}|bt={{time}}|fired={{timenow}}|o={{open}}|h={{high}}|l={{low}}|c={{close}}|v={{volume}}|cu={{plot("Continuation Up Signal")}}|cd={{plot("Continuation Down Signal")}}|ut={{plot("Up Triangle")}}|dt={{plot("Down Triangle")}}|us={{plot("Up Square")}}|dq={{plot("Down Square")}}|dc={{plot("Down Circle")}}|uc={{plot("Up Circle")}}|ob={{plot("Overbought Signal")}}|os={{plot("Oversold Signal")}}|x1u={{plot("X Bar 1 Up")}}|x1d=NaN|ds=NaN|dr=NaN|wbu=NaN|wbe=NaN|end

BRAVO2, daily (one per ticker; the relay's alert, see "Relay indicator"):

    SUFWD1|ind=BRAVO2|tf={{interval}}|t={{ticker}}|x={{exchange}}|bt={{time}}|fired={{timenow}}|x1d={{plot("x1d")}}|ds={{plot("ds")}}|dr={{plot("dr")}}|wbu={{plot("wbu")}}|wbe={{plot("wbe")}}|end

ECHO, daily (one per ticker):

    SUFWD1|ind=ECHO|tf={{interval}}|t={{ticker}}|x={{exchange}}|bt={{time}}|fired={{timenow}}|fv={{plot("Flow Value")}}|pc={{plot("Positive Cross Event")}}|nc={{plot("Negative Cross Event")}}|end

Plot titles are the export header names (tested against a real export). The two "X Bar 2 Up"
columns share one title and are not carried (blank). Flow Level (Mountain) is not carried; R5 does
not use it. Alert values may be rounded to the indicator's display precision; the repaint check
measures that against later exports.

## The 20-plot limit and the BRAVO2 relay
TradingView lets an alert message use only an indicator's first 20 plots
(<https://www.tradingview.com/support/solutions/43000531021-how-to-use-a-variable-value-in-alert/>:
"The highest plot ID is 19 (you can access only 20 first output series)"). In Startup Bravo, X Bar 1
Down, Dynamic Support, Dynamic Resistance and the two White Diamonds are plots 20, 22, 23, 24, 25, so
`{{plot("Dynamic Resistance")}}` arrived unfilled (`{{plot_23}}`) in the first live email (Dec 7) and
the record was rejected. R5 needs Dynamic Resistance, so those five values come from a relay:

- Relay indicator (private Pine script in David's TradingView, `SUFWD Bravo Relay`): five
  `input.source` inputs (X Bar 1 Down, Dynamic Support, Dynamic Resistance, Bullish and Bearish White
  Diamond), each pointed at the matching Startup Bravo plot by hand (Bravo has two plots titled
  "X Bar 2 Up", so names alone are ambiguous), re-plotted as plots titled `x1d`, `ds`, `dr`, `wbu`,
  `wbe`, plus `dr_ok` = `dr > 0 ? 1 : 0`. Add it to the chart next to Bravo and Echo. For personal
  paper use only; it reads Bravo's outputs and copies no logic.
- Alert: condition `SUFWD Bravo Relay` / `dr_ok` / Greater Than / 0, Once per bar close, name
  `SUFWD BRAVO2 1D <TICKER>`, message = the BRAVO2 template, Send email.
- Ingest: BRAVO's `NaN` tail fields mean "missing"; the BRAVO2 record for the same ticker, timeframe
  and bar fills them. A value BRAVO already has is never overwritten (a differing BRAVO2 value is
  logged in `conflicts.csv` and BRAVO's is kept). A bar is `ok` only with BRAVO, ECHO and all five
  tail values; BRAVO2 alone, BRAVO without BRAVO2, or Dynamic Resistance still missing is `partial`
  (LOUD, exit 3), so a gap cannot silently switch R5 off. A leftover `{{...}}` or `plot(` still
  rejects the record.
- Cutover (`alerts.RELAY_CUTOVER` = 2026-12-08, the first bar with a BRAVO2 alert): for a BRAVO
  record whose bar (`bt`, New York date) is before it, a tail field whose whole value is one
  `{{...}}` placeholder (e.g. `{{plot_20}}`) counts as missing, and that session is `ok` with BRAVO
  and ECHO alone; its x1d/ds/dr/wbu/wbe stay blank in the merged file (R5 cannot fire on that bar).
  Any other placeholder, and BRAVO tail placeholders on or after the cutover, are still rejected.
- Alert budget on Plus (100): 24 tickers x 3 (BRAVO, BRAVO2, ECHO) = 72; 96 with the 24 D7b alerts.

## TradingView settings (per ticker)
- Chart: the ticker on 1D with Bravo and Echo added.
- BRAVO alert: condition Bravo / Dynamic Resistance / Greater Than / value 0; trigger Once per bar
  close; name `SUFWD BRAVO 1D <TICKER>`; message = BRAVO template; notification Send email.
- BRAVO2 alert: see the relay section above (one per ticker).
- ECHO alert: condition Echo / Flow Value / Greater Than / value -1000000; trigger Once per bar
  close; name `SUFWD ECHO 1D <TICKER>`; message = ECHO template; Send email.
- D7b (optional): on the 60m chart, condition Bravo / Continuation Up Signal / Greater Than / 0;
  Once per bar close; name `SUFWD BRAVO 60 <TICKER>`; BRAVO template; Send email.
- Budget on Plus (ends about 2027-01-04): 100 technical alerts, 2-month expiry, no watchlist
  alerts. 24 tickers x 3 = 72 daily alerts; with D7b 96.

## Repaint check
`python scripts/startupio_alert_repaint.py` compares the alert-time values in bars.csv with a later
human export of the same bars, on carried columns only, and exits 1 if a flag changed.

## Undo
Delete the alerts in TradingView, stop the routine, and delete `fwd_drop\zz-alerts_*.csv`; the
ledger falls back to the round-2 exports.

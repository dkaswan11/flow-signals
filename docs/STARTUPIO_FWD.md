# Startup.io forward PAPER ledger (round-2 survivor H2 R5, primary 24 stocks)

Paper only. No broker, no keys, no order endpoint, no approval file. It records hypothetical fills so
the round-2 survivor gets a real out-of-sample period from 2026-12-05. No real money without David.

- Rule (frozen in round 2): R5 strong breakout (close > Dynamic Resistance x 1.0025 with the close in
  the top half of the bar, first bar of a run) on the 24 primary tickers' DAILY bars; exit at the
  first pink (Continuation Down or Echo Positive Cross). Entry and exit fill at the next bar's open
  in the export, net of the round-2 cost tier (5 bp/side large caps, 15 bp/side small tier).
- Why it is forward-tested: it passed every walk-forward bar (+353 bp/trade, CI > 0, beats random
  entries, Sharpe 1.54 vs 0.99, survives a 1-bar delay and 2x costs, DSR 0.93 at N2) and the frozen
  holdout rule (+24 bp/trade at 1x, +7 at 2x, 418 trades), but the holdout edge was far smaller and
  below random entries with the same exposure. The forward period decides.
- Feed (a), implemented: drop fresh TradingView daily exports (same 28-column format) into
  `C:\Users\kaswa\dev\trading\data\startupio\fwd_drop\` (any file name containing `_<TICKER>, 1D`).
  Without a fresh file a ticker uses its round-2 export, so nothing new happens until exports arrive.
  TradingView Plus ends around 2027-01-04. Feed (b), the OHLCV proxy, failed its fidelity bar.
  Feed (c), TradingView alert emails, is implemented: docs/STARTUPIO_ALERTS.md (it writes
  `zz-alerts_<T>, 1D.csv` into fwd_drop; the ledger code is unchanged).
- Outputs (not committed): `ledgers\startupio_fwd\trades.csv` (append-only event rows, IDs
  SUFWD-YYYYMMDD-n) and `reports\startupio_fwd\YYYY-MM-DD.txt`, inside the pinned checkout.

## Scheduled task (hidden, ledger only, no wake)

Pinned checkout: `C:\Users\kaswa\dev\trading\flow-signals-sufwd-ops` (detached at the round-2 head).
Task "flow-signals STARTUPIO forward ledger (paper)", weekdays 18:45, action:
`wscript.exe "C:\Users\kaswa\dev\trading\flow-signals-sufwd-ops\scripts\run_startupio_fwd_hidden.vbs"`.

    $vbs = "C:\Users\kaswa\dev\trading\flow-signals-sufwd-ops\scripts\run_startupio_fwd_hidden.vbs"
    $a = New-ScheduledTaskAction -Execute "wscript.exe" -Argument "`"$vbs`""
    $t = New-ScheduledTaskTrigger -Weekly -DaysOfWeek Monday,Tuesday,Wednesday,Thursday,Friday -At 18:45
    Register-ScheduledTask -TaskName "flow-signals STARTUPIO forward ledger (paper)" -Action $a -Trigger $t

Undo: `Unregister-ScheduledTask -TaskName "flow-signals STARTUPIO forward ledger (paper)" -Confirm:$false`,
then `git worktree remove C:\Users\kaswa\dev\trading\flow-signals-sufwd-ops` (the ledger lives inside it;
copy it out first if it should be kept).

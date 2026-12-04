# VPS-1: VIX-gated SPY put credit spread on Alpaca PAPER

**Status: built. ON HOLD (David, 2026-12-04 10:55 ET). No scheduled task is active, pending David's go, and no paper order has ever been sent.**
- **Tasks.** The two dry-run tasks created at 10:48 ET on 12-04 ("flow-signals VPS1 entry (dry run)" and "flow-signals VPS1 report (dry run)") were **disabled by the Engineering Lead** under that hold. Nothing in this repo creates or enables a task automatically; the task section below is documentation only.
- **Dry run.** The only runs against Alpaca were on 12-04 at 10:45–10:49 ET: market-data reads only, with zero order-endpoint calls. Recorded result: **skip**, because the VIX percentile was 0.65 > 0.50 and the credit at mid was $0.225 < $0.25. A fresh live preview is deferred to tonight, on David's go.
- **Paper orders** wait for David's explicit approval (see "Enabling paper orders").

**Spec.** The vault note `inbox/2026-12-04-1530-research-bot-paper-trading-pilot.md` (ai-memory 3de3ac7), section "BACKUP plan: VPS-1", and BRIEF_2026-12-04_VPS1.md. It is paper only: Alpaca's paper endpoint, no real money, no live account.

## The rules (`src/flow_signals/vps1/rules.py`)
- **When:** Mondays at 10:00 ET, if the market is open.
- **VIX gate:** the prior VIX close's 252-session percentile must be ≤ 0.50. This is the VRP-fly ledger's gate, reused as `paper_vrp.prior_vix_pct`. If VIX data is missing, the gate stays closed.
- **Which spread:**
  - The expiry is the one 10–14 calendar days out that is closest to 12; ties go to the earlier one.
  - Sell the put nearest −0.15 delta, using Alpaca's own greeks from the indicative feed.
  - Buy the put exactly $2 lower. If it doesn't exist, the week is skipped.
- **Price:** one `mleg` limit order at mid, in whole cents, never above mid. A credit is a **negative** `limit_price`, per Alpaca's docs.
  - After 5 minutes, ask $0.05 less credit, once.
  - Then cancel and skip.
  - Every price sent must be a credit of at least $0.25.
- **Event skip:** skip if any FOMC meeting day or CPI release falls between entry and expiry.
  - The dates come from the Fed's and BLS's official calendars (`vps1/events.py`). The 2027 FOMC dates are tentative.
  - The calendar is covered through 2027-12-10. A later window fails closed.
- **Limits:**
  - At most 2 open spreads, 1 contract each (about $175 at risk per spread).
  - The pilot stops at −$150 total paper P&L, realized plus open.
  - Kill switch: the file `ledgers/vps1/STOP`.
- **Exits** (`manage`):
  - Take profit when the spread costs ≤ 50% of the credit to close.
  - Stop when it costs ≥ 2× the credit.
  - Close at 15:30 ET on the trading day before expiry, holidays included. The final try crosses the spread, so a position is never held to expiry or assignment.
  - Closes run at mid, then +$0.05.

## Safety
- **Paper only, fail closed** (`vps1/broker.py`):
  - Every URL must be https to `paper-api.alpaca.markets` (orders) or `data.alpaca.markets` (market data).
  - `api.alpaca.markets` (live) is refused, both at import and on every call.
  - Order paths on the data host are refused too.
- **Dry run is the default.** In dry run, every `/v2/orders` call (any verb) raises `DryRunViolation` before any network access. Tests prove that a full dry-run entry makes only market-data GETs.
- **Paper orders need two keys:**
  - the `--paper-orders` flag, **and**
  - the file `ledgers/vps1/PAPER_ORDERS_APPROVED`, created by hand after David approves.
  - Without both, the run exits 3 before even loading keys.
- **Keys:** loaded by the existing `flow_signals.data.alpaca.load_keys` from `C:\Users\kaswa\dev\trading\.env.alpaca`. They are never printed, logged or stored; `AlpacaKeys` redacts itself.

## Ledgers and report (`ledgers/vps1/`, gitignored local records)
- **`trades.csv`:** append-only event rows (`open`, then `close`). Columns follow the note (`trade_id` VPS1-YYYYMMDD-n, `open_ts`, `legs`, `credit`, `nbbo_mid_at_entry`, `fill_slippage`, `exit_ts`, `exit_reason`, `pnl`, `vix_pct`), plus `event`, `mode`, `expiry`, `qty` and `exit_debit`. Dry runs never write here.
- **`decisions.csv`:** every entry decision (`would_place`, `placed` or `skip`) with all its reasons, the chosen legs, credit and the exact order JSON.
- **Atomic writes:** read, append, write a temp file, then replace.
- **`reports/YYYY-MM-DD.txt` and `reports/latest.txt`:** the daily text for Maven and David:
  - pilot P&L against −$150;
  - each open spread's delta, P&L and distance to the short strike;
  - the last decision;
  - the next entry check, with FOMC/CPI dates.

## Commands
- **Dry run** (it places no order, but it does read Alpaca market data, so run it only on David's go while the hold stands):
  - `python scripts/vps1.py enter`: exactly what the Monday task does.
  - `python scripts/vps1.py enter --any-day`: evaluate today's market as if it were Monday.
  - `python scripts/vps1.py enter --any-day --ignore-events`: also show the order the event filter would block (diagnostic).
  - `python scripts/vps1.py report`
- Run from the checkout with `PYTHONPATH=src`, or through `scripts\run_vps1.ps1 <enter|manage|report>`.

## Scheduled tasks (hidden, wscript launcher; run from the pinned checkout `C:\Users\kaswa\dev\trading\flow-signals-vps1-ops`)
- **The pinned checkout:** a detached worktree of this branch, like `flow-signals-ops`, so editing the branch never changes what runs.
- **Documentation only. Do not run until David says go.** No script runs these commands. If David approves dry-run scheduling, run the block below by hand. The two tasks it defines already exist, but disabled; to use them instead, re-enable them with `Enable-ScheduledTask -TaskName "<name>"`.
```powershell
$vbs = "C:\Users\kaswa\dev\trading\flow-signals-vps1-ops\scripts\run_vps1_hidden.vbs"
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -ExecutionTimeLimit (New-TimeSpan -Minutes 30) -MultipleInstances IgnoreNew -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
$principal = New-ScheduledTaskPrincipal -UserId "kaswa" -LogonType Interactive -RunLevel Limited
Register-ScheduledTask -TaskName "flow-signals VPS1 entry (dry run)" -Action (New-ScheduledTaskAction -Execute "wscript.exe" -Argument "`"$vbs`" enter") -Trigger (New-ScheduledTaskTrigger -Weekly -DaysOfWeek Monday -At "10:00") -Settings $settings -Principal $principal
Register-ScheduledTask -TaskName "flow-signals VPS1 report (dry run)" -Action (New-ScheduledTaskAction -Execute "wscript.exe" -Argument "`"$vbs`" report") -Trigger (New-ScheduledTaskTrigger -Daily -At "07:45") -Settings $settings -Principal $principal
```
- **Undo:**
```powershell
Unregister-ScheduledTask -TaskName "flow-signals VPS1 entry (dry run)" -Confirm:$false
Unregister-ScheduledTask -TaskName "flow-signals VPS1 report (dry run)" -Confirm:$false
```
- **The pinned checkout:** create it with `git -C ..\flow-signals worktree add --detach ..\flow-signals-vps1-ops <commit>`, and move it with `git -C ..\flow-signals-vps1-ops checkout --detach <commit>`. Never delete it while tasks point at it.

## Enabling paper orders later (only after David approves)
1. Create the approval file in the pinned checkout: `New-Item C:\Users\kaswa\dev\trading\flow-signals-vps1-ops\ledgers\vps1\PAPER_ORDERS_APPROVED`
2. Replace the dry-run entry task with a paper one, and add the exit manager:
```powershell
Unregister-ScheduledTask -TaskName "flow-signals VPS1 entry (dry run)" -Confirm:$false
Register-ScheduledTask -TaskName "flow-signals VPS1 entry (paper)" -Action (New-ScheduledTaskAction -Execute "wscript.exe" -Argument "`"$vbs`" enter --paper-orders") -Trigger (New-ScheduledTaskTrigger -Weekly -DaysOfWeek Monday -At "10:00") -Settings $settings -Principal $principal
$t = New-ScheduledTaskTrigger -Weekly -DaysOfWeek Monday,Tuesday,Wednesday,Thursday,Friday -At "09:45"
$t.Repetition = (New-ScheduledTaskTrigger -Once -At "09:45" -RepetitionInterval (New-TimeSpan -Minutes 15) -RepetitionDuration (New-TimeSpan -Hours 6 -Minutes 15)).Repetition
Register-ScheduledTask -TaskName "flow-signals VPS1 manage (paper)" -Action (New-ScheduledTaskAction -Execute "wscript.exe" -Argument "`"$vbs`" manage --paper-orders") -Trigger $t -Settings $settings -Principal $principal
```
3. **To stop:** create `ledgers\vps1\STOP` to halt new entries (exits still run), or delete the approval file to make every order call refuse again.
4. **Before the first paper Monday, verify in paper:** that Alpaca accepts `PATCH` (replace) on `mleg` orders. The docs don't say. If it doesn't, change `_work_order` to cancel and resubmit at the second price.

## Known limits
- **Quotes:** the indicative feed is free but not true OPRA NBBO, so its mids can differ from a broker's real quotes.
- **Fill realism:** Alpaca paper fills aren't real fills. This pilot tests operations (fills within $0.05 of mid, no rule breaches), not edge.
- **Time-based exits:** they rely on the manage task running near 15:30 ET. A sleeping PC can miss it, so wake-to-run for the manage task is part of the paper-orders decision.

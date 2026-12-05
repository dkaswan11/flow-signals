# TPC-1: trend-pullback confluence (Alpaca PAPER), plus the combined book

Status: rules **TPC-1 v1.1**, built and **dry-run only**. Paper orders need `--paper-orders`
and `ledgers/tpc1/PAPER_ORDERS_APPROVED` (made by hand only after David approves). Sources:
vault notes `inbox/2026-12-04-1545-research-bot-confluence-strategy.md` (v1.0) and
`inbox/2026-12-04-1553-research-bot-tpc1-vps1-v11-greeks.md` (v1.1). This branch is stacked
on `feat/vps1-spy-put-spread` (it uses the shared `greeks/` module and VPS-1's paper broker).

## Rules (frozen in `ledgers/tpc1/run.json`)

- Universe: 15 ETFs + 10 large caps (`tpc1/rules.py`). Daily SIP bars, adjusted.
- Gate G: close > SMA200 and 12-1 momentum > 0. Trigger T: Wilder RSI(2) < 10.
- Confluences C1-C6 (NA counts 0): C1 VIX <= its 252-day median or VIX/VIX3M < 0.95;
  C2 RS63 > SPY (SPY: close > SMA50); C3 breadth (share of universe above SMA50) >= 60%;
  C4 support (tag of SMA50, or within 0.5 ATR of the 20-day low); C5 no FOMC/CPI/NFP on the
  next two sessions; C6 VRP = VIX - RV20(SPY) >= 0.
- Grades: A = G+T and >= 4 of 6 (take); B = G+T, fewer (log only); N = near miss (log only).
- Entry: market-on-open next session. 1R = 2 x ATR14. Exits, first of: close > SMA5 (next
  open), +1.5R, stop, 7 sessions. Risk $37.50 (0.75% of $5,000), 25% notional cap, max 4 open,
  2 new a day, 2 per group (index, tech). Sleeve day -2% / drawdown -10% limits.
- Logged-only tags (never change grade, size or trade): capvol, div14, gex_pos/neg,
  iv_stress, opex_week, dte_opex, dow, above_flip, dist_put_wall_atr, ivr, skew, skew_rank,
  rr25, pcr_proxy, atm_iv, greek_quality_flag. An outage writes NA.

## Combined book (one paper account, two $5,000 sleeves)

`book/risk.py`: open risk <= $500, beta-delta <= $10k, SPY -5% gap stress <= $600 (VPS-1 at
full max loss), combined day -$200 / drawdown -$1,000, TPC-1 index ETFs inside VPS-1's +12
share delta cap. Joint regime switch: iv_stress or gex_neg (or unknown) -> VPS-1 off, TPC-1
half size. `book/report.py`: one combined report ~18:30 ET, `reports/combined/`, and
`ledgers/combined/daily.csv`. `scripts/vps1.py enter --tpc-root <ledgers\tpc1>` applies the
combined caps to VPS-1 entries.

## Commands (dry run unless `--paper-orders` + approval file)

    python scripts/tpc1.py scan     # grade the last completed session, plan A entries
    python scripts/tpc1.py enter    # 09:25 ET: opg buys (and opg sells for SMA5 exits)
    python scripts/tpc1.py manage   # 09:35 / 15:55 ET: fills -> OCO stop/target; time stop
    python scripts/tpc1.py report --vps-root <vps1 ledger>   # combined report

Ledgers (gitignored): `ledgers/tpc1/{setups,outcomes,trades,daily,decisions,iv_archive}.csv`,
`run.json`. Reruns of the same day add no rows.

## Scheduled tasks (hidden, dry run, run from the pinned checkout `flow-signals-tpc1-ops`)

Every action is `wscript.exe "C:\Users\kaswa\dev\trading\flow-signals-tpc1-ops\scripts\run_tpc1_hidden.vbs" <command>`.
No task passes `--paper-orders`. No wake-to-run.

| Task | When (local = ET) | Arguments |
|---|---|---|
| flow-signals TPC1 scan (dry run) | weekdays 16:20 | `scan` |
| flow-signals TPC1 entry (dry run) | weekdays 09:25 | `enter` |
| flow-signals TPC1 manage (dry run) | weekdays 09:35 and 15:55 | `manage` |
| flow-signals VPS1 report (dry run) | weekdays 18:30 (now the combined report) | `report --vps-root C:\Users\kaswa\dev\trading\flow-signals-vps1-ops\ledgers\vps1` |

Setup (PowerShell), e.g. the scan task:

    $vbs = "C:\Users\kaswa\dev\trading\flow-signals-tpc1-ops\scripts\run_tpc1_hidden.vbs"
    $a = New-ScheduledTaskAction -Execute "wscript.exe" -Argument "`"$vbs`" scan"
    $t = New-ScheduledTaskTrigger -Weekly -DaysOfWeek Monday,Tuesday,Wednesday,Thursday,Friday -At 16:20
    Register-ScheduledTask -TaskName "flow-signals TPC1 scan (dry run)" -Action $a -Trigger $t

Undo: `Unregister-ScheduledTask -TaskName "flow-signals TPC1 scan (dry run)" -Confirm:$false`
(same for entry/manage); to restore the VPS-1-only report, point "flow-signals VPS1 report (dry
run)" back at `flow-signals-vps1-ops\scripts\run_vps1_hidden.vbs report` (docs/VPS1.md).
Re-pin the checkout: `git -C ..\flow-signals-tpc1-ops checkout --detach <sha>`.

## Choices made where the notes conflict or are silent (also in PROGRESS.md)

- Half size: the TPC-1 section says gex_neg AND iv_stress; the combined-book section says
  either. One account carries both rules, so the stricter (either, or unknown) applies.
- C5 adds NFP (BLS 2026-27 schedule) to the FOMC/CPI dates from `vps1/events.py`.
- Simulated R: stop before target when both print the same day; the time stop exits at the
  7th session's close; gaps through stop or target fill at the open.
- Greek tags use a 10-60 DTE chain at K/S 0.78-1.10; SPY's gamma profile tags every setup
  (QQQ uses its own). IV rank stays NA until 252 archived days exist.
- `grade.py` (BH-FDR, clustered bootstrap, random baseline) is deferred to the day-30 review;
  the report's learning line shows A vs B mean sim_R_net with n.

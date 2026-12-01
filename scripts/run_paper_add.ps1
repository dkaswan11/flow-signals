# Daily forward paper ledger for Axum ADD v4.0 (docs/ADR.md on flow-signals #19, preregister_add.FORWARD).
# Local CSV only (data/paper/add_ledger.csv): no broker, no orders, no keys, no account.
# Registered as the Windows task "flow-signals ADD paper ledger" (daily 09:15 local; a missed run starts
# when the PC is next available), per the Engineering Lead's 2026-12-01 brief. Logs every finished UTC day
# not yet in the ledger (up to 10 days back); a second run the same day does nothing. Log: logs/paper_add.log.
# Setup check on any day:  powershell -File scripts\run_paper_add.ps1 --dry-run
& (Join-Path $PSScriptRoot "ops_run.ps1") -Name "paper_add" -Script "paper_add.py" -ScriptArgs $args
exit $LASTEXITCODE

# Weekly forward paper ledger for vrp_fly_vix. Local CSV only: no broker, no orders, no keys.
# Registered as the Windows task "flow-signals VRP paper ledger" (weekdays 16:20 local, 19:00
# backstop), approved by David 2026-11-27. The script only logs on the first NYSE session of
# an ISO week; other days it just settles expired rows. Log: logs/paper_vrp.log.
# Setup check on any day:  powershell -File scripts\run_paper_vrp.ps1 --dry-run
& (Join-Path $PSScriptRoot "ops_run.ps1") -Name "paper_vrp" -Script "paper_vrp.py" -ScriptArgs $args
exit $LASTEXITCODE

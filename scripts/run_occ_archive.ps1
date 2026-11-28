# Daily OCC open-interest archive for GEX Phase C. Free public source, no account, no keys.
# Registered as the Windows task "flow-signals OCC archive" (08:30 local, weekdays).
# Skips non-NYSE sessions itself. Log: logs/occ_archive.log; status: logs/occ_archive.status.json.
# Setup check on any day:  powershell -File scripts\run_occ_archive.ps1 --dry-run
& (Join-Path $PSScriptRoot "ops_run.ps1") -Name "occ_archive" -Script "collect_gex_snapshot.py" -ScriptArgs $args
exit $LASTEXITCODE

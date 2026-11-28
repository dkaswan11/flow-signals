# Weekly forward paper ledger for vrp_fly_vix. Local CSV only: no broker, no orders, no keys.
# Registered as the Windows task "flow-signals VRP paper ledger" (weekdays 16:20 local),
# approved by David 2026-11-27. The script only logs on the first NYSE session of an ISO
# week; other days it just settles expired rows. Output appends to logs/paper_vrp.log.
$ErrorActionPreference = "Continue"
$repo = Split-Path -Parent $PSScriptRoot
Set-Location $repo
New-Item -ItemType Directory -Force (Join-Path $repo "logs") | Out-Null
$log = Join-Path $repo "logs\paper_vrp.log"
Add-Content -Path $log -Value "[$(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')] start" -Encoding utf8
& (Join-Path $repo ".venv\Scripts\python.exe") (Join-Path $repo "scripts\paper_vrp.py") 2>&1 |
    ForEach-Object { "$_" } | Add-Content -Path $log -Encoding utf8
$code = $LASTEXITCODE
Add-Content -Path $log -Value "[$(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')] exit $code" -Encoding utf8
exit $code

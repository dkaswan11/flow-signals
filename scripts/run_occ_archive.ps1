# Daily OCC open-interest archive for GEX Phase C. Free public source, no account, no keys.
# Registered as the Windows task "flow-signals OCC archive" (08:30 local, weekdays).
# Skips non-NYSE sessions itself. Output appends to logs/occ_archive.log (gitignored).
$ErrorActionPreference = "Continue"
$repo = Split-Path -Parent $PSScriptRoot
Set-Location $repo
New-Item -ItemType Directory -Force (Join-Path $repo "logs") | Out-Null
$log = Join-Path $repo "logs\occ_archive.log"
$stamp = Get-Date -Format "yyyy-MM-dd HH:mm:ss"
Add-Content -Path $log -Value "[$stamp] start" -Encoding utf8
& (Join-Path $repo ".venv\Scripts\python.exe") (Join-Path $repo "scripts\collect_gex_snapshot.py") 2>&1 |
    ForEach-Object { "$_" } | Add-Content -Path $log -Encoding utf8
$code = $LASTEXITCODE
Add-Content -Path $log -Value "[$(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')] exit $code" -Encoding utf8
exit $code

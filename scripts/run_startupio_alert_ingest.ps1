# Runner for the TradingView alert-email ingest (docs/STARTUPIO_ALERTS.md).
# Called by run_startupio_alert_ingest_hidden.vbs. Files only: reads data\startupio\alert_inbox,
# writes data\startupio\alert_ingest and zz-alerts_* files in data\startupio\fwd_drop.
# No network, no credentials, no orders. Logs to logs\startupio_alert_ingest.log and writes
# logs\startupio_alert_ingest.status.json. Exit 3 = something missing, partial or rejected (LOUD).
$ErrorActionPreference = "Continue"
$repo = Split-Path -Parent $PSScriptRoot
Set-Location $repo
$logs = Join-Path $repo "logs"
New-Item -ItemType Directory -Force $logs | Out-Null
$log = Join-Path $logs "startupio_alert_ingest.log"
$statusPath = Join-Path $logs "startupio_alert_ingest.status.json"
if ((Test-Path $log) -and ((Get-Item $log).Length -gt 5MB)) { Move-Item -Force $log "$log.1" }
function Write-Log([string]$text) {
    Add-Content -Path $log -Value "[$(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')] $text" -Encoding utf8
}
$started = Get-Date -Format "yyyy-MM-ddTHH:mm:ss"
Write-Log "start startupio_alert_ingest.py"
$python = $env:FLOW_SIGNALS_PYTHON
if (-not $python) {
    $local = Join-Path $repo ".venv\Scripts\python.exe"
    $sibling = Join-Path (Split-Path -Parent $repo) "flow-signals\.venv\Scripts\python.exe"
    $python = if (Test-Path $local) { $local } else { $sibling }
}
$code = 2
if (Test-Path $python) {
    $env:PYTHONPATH = Join-Path $repo "src"
    $env:PYTHONIOENCODING = "utf-8"
    & $python (Join-Path $repo "scripts\startupio_alert_ingest.py") 2>&1 | ForEach-Object { "$_" } | Add-Content -Path $log -Encoding utf8
    $code = $LASTEXITCODE
} else {
    Write-Log "PREFLIGHT FAILED: python not found at $python"
}
Write-Log "exit $code"
$commit = (& git -C $repo rev-parse --short HEAD 2>$null)
[ordered]@{ task = "startupio_alert_ingest"; started = $started; finished = (Get-Date -Format "yyyy-MM-ddTHH:mm:ss");
    exit = $code; commit = "$commit"; checkout = $repo } |
    ConvertTo-Json | Set-Content -Path $statusPath -Encoding utf8
exit $code

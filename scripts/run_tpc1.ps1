# Runner for the TPC-1 scheduled tasks (docs/TPC1.md). Called by run_tpc1_hidden.vbs.
# Usage: run_tpc1.ps1 <scan|enter|manage|report> [--paper-orders]
# Default is DRY RUN: no order endpoint is ever called unless --paper-orders is passed AND
# ledgers\tpc1\PAPER_ORDERS_APPROVED exists (scripts\tpc1.py enforces both).
# Runs this checkout's code (PYTHONPATH=<checkout>\src), logs to logs\tpc1_<command>.log and
# writes logs\tpc1_<command>.status.json. Keys are read by the Python loader; nothing here
# touches .env.alpaca, and nothing is ever printed from it.
$ErrorActionPreference = "Continue"
$repo = Split-Path -Parent $PSScriptRoot
Set-Location $repo
$command = if ($args.Count -gt 0) { $args[0] } else { "report" }
# @(...) must wrap the if: PS 5.1 unwraps a one-element if-result to a string,
# and @rest then splats that string character by character.
$rest = @(if ($args.Count -gt 1) { $args[1..($args.Count - 1)] })
$logs = Join-Path $repo "logs"
New-Item -ItemType Directory -Force $logs | Out-Null
$log = Join-Path $logs "tpc1_$command.log"
$statusPath = Join-Path $logs "tpc1_$command.status.json"
if ((Test-Path $log) -and ((Get-Item $log).Length -gt 5MB)) { Move-Item -Force $log "$log.1" }
function Write-Log([string]$text) {
    Add-Content -Path $log -Value "[$(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')] $text" -Encoding utf8
}
$started = Get-Date -Format "yyyy-MM-ddTHH:mm:ss"
Write-Log "start tpc1.py $command $($rest -join ' ')"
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
    # Pipe through Add-Content so the log stays UTF-8 (PowerShell 5.1 redirection writes UTF-16).
    & $python (Join-Path $repo "scripts\tpc1.py") $command @rest 2>&1 | ForEach-Object { "$_" } | Add-Content -Path $log -Encoding utf8
    $code = $LASTEXITCODE
} else {
    Write-Log "PREFLIGHT FAILED: python not found at $python"
}
Write-Log "exit $code"
$commit = (& git -C $repo rev-parse --short HEAD 2>$null)
[ordered]@{ task = "tpc1_$command"; started = $started; finished = (Get-Date -Format "yyyy-MM-ddTHH:mm:ss");
    exit = $code; commit = "$commit"; checkout = $repo; args = ($rest -join ' ') } |
    ConvertTo-Json | Set-Content -Path $statusPath -Encoding utf8
exit $code

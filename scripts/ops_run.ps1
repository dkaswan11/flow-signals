# Shared runner for the two scheduled paper/archive tasks. Local files only: no broker,
# no orders, no keys. Called by run_occ_archive.ps1 and run_paper_vrp.ps1.
#
# Hardening (2026-11-28):
# - Runs the code in THIS checkout (PYTHONPATH=<checkout>\src), not whatever the editable
#   install points at, so the tasks can live in a pinned worktree (docs/OPS.md) and keep
#   working while the dev checkout switches branches.
# - Preflight: python exists and imports flow_signals from this checkout, else exit 2.
# - Writes logs\<name>.status.json (start, end, exit code, commit) for scripts\ops_check.py.
# - Rotates logs\<name>.log past 5 MB (one .1 copy kept).
param(
    [Parameter(Mandatory = $true)][string]$Name,
    [Parameter(Mandatory = $true)][string]$Script,
    [string[]]$ScriptArgs = @()
)
$ErrorActionPreference = "Continue"
$repo = Split-Path -Parent $PSScriptRoot
Set-Location $repo
$logs = Join-Path $repo "logs"
New-Item -ItemType Directory -Force $logs | Out-Null
$log = Join-Path $logs "$Name.log"
$statusPath = Join-Path $logs "$Name.status.json"
if ((Test-Path $log) -and ((Get-Item $log).Length -gt 5MB)) {
    Move-Item -Force $log "$log.1"
}
function Write-Log([string]$text) {
    Add-Content -Path $log -Value "[$(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')] $text" -Encoding utf8
}
function Write-Status([string]$started, [int]$code, [string]$note) {
    $commit = (& git -C $repo rev-parse --short HEAD 2>$null)
    $status = [ordered]@{
        task = $Name; started = $started; finished = (Get-Date -Format "yyyy-MM-ddTHH:mm:ss")
        exit = $code; commit = "$commit"; checkout = $repo; note = $note
    }
    $status | ConvertTo-Json | Set-Content -Path $statusPath -Encoding utf8
}

$started = Get-Date -Format "yyyy-MM-ddTHH:mm:ss"
Write-Log "start $Script $($ScriptArgs -join ' ')"

$python = $env:FLOW_SIGNALS_PYTHON
if (-not $python) {
    $local = Join-Path $repo ".venv\Scripts\python.exe"
    $sibling = Join-Path (Split-Path -Parent $repo) "flow-signals\.venv\Scripts\python.exe"
    $python = if (Test-Path $local) { $local } else { $sibling }
}
if (-not (Test-Path $python)) {
    Write-Log "PREFLIGHT FAILED: python not found at $python"
    Write-Status $started 2 "python not found"
    exit 2
}
$env:PYTHONPATH = Join-Path $repo "src"
$env:PYTHONIOENCODING = "utf-8"
$where = (& $python -c "import flow_signals; print(flow_signals.__file__)" 2>&1 | Out-String).Trim()
if (-not $where.StartsWith((Join-Path $repo "src"), [System.StringComparison]::OrdinalIgnoreCase)) {
    Write-Log "PREFLIGHT FAILED: flow_signals imports from '$where', not $repo\src"
    Write-Status $started 2 "wrong flow_signals import"
    exit 2
}
$target = Join-Path $repo "scripts\$Script"
if (-not (Test-Path $target)) {
    Write-Log "PREFLIGHT FAILED: $target missing (wrong branch checked out?)"
    Write-Status $started 2 "script missing"
    exit 2
}

& $python $target @ScriptArgs 2>&1 | ForEach-Object { "$_" } | Add-Content -Path $log -Encoding utf8
$code = $LASTEXITCODE
Write-Log "exit $code"
Write-Status $started $code ""
exit $code

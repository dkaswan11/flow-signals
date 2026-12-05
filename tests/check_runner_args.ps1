# Prove that run_vps1.ps1 / run_tpc1.ps1 pass a single extra argument as one token
# under Windows PowerShell 5.1. CI is Linux, so this is run by hand (or on a Windows box).
# Usage: powershell -NoProfile -ExecutionPolicy Bypass -File tests\check_runner_args.ps1
$ErrorActionPreference = "Stop"
$repo = Split-Path -Parent $PSScriptRoot
$work = Join-Path $env:TEMP ("flow-signals-runner-args-" + [guid]::NewGuid().ToString("n"))
New-Item -ItemType Directory -Force $work | Out-Null
$stub = Join-Path $work "stub.cmd"
@"
@echo off
echo %* > "%~dp0captured-args.txt"
exit /b 0
"@ | Set-Content -Encoding ascii $stub
$env:FLOW_SIGNALS_PYTHON = $stub
$failed = 0
function Check([string]$script, [string]$cmd, [string[]]$extra, [string]$expectTail) {
    $captured = Join-Path $work "captured-args.txt"
    if (Test-Path $captured) { Remove-Item $captured -Force }
    $runner = Join-Path $repo "scripts\$script"
    & powershell.exe -NoProfile -NonInteractive -ExecutionPolicy Bypass -File $runner $cmd @extra
    if ($LASTEXITCODE -ne 0) {
        Write-Host "FAIL $script $cmd $($extra -join ' '): exit $LASTEXITCODE"
        return 1
    }
    $got = (Get-Content $captured -Raw).Trim()
    $pyName = if ($script -like "*vps1*") { "vps1.py" } else { "tpc1.py" }
    $expect = "$(Join-Path $repo "scripts\$pyName") $cmd $expectTail"
    if ($got -ne $expect) {
        Write-Host "FAIL $script $cmd $($extra -join ' ')"
        Write-Host "  expected: $expect"
        Write-Host "  got:      $got"
        return 1
    }
    Write-Host "ok $script $cmd $($extra -join ' ')"
    return 0
}
$failed += Check "run_vps1.ps1" "enter" @("--paper-orders") "--paper-orders"
$failed += Check "run_vps1.ps1" "enter" @("--paper-orders","--any-day") "--paper-orders --any-day"
$failed += Check "run_tpc1.ps1" "enter" @("--paper-orders") "--paper-orders"
$failed += Check "run_tpc1.ps1" "manage" @("--paper-orders") "--paper-orders"
Remove-Item -Recurse -Force $work
if ($failed -ne 0) { Write-Host "FAILED $failed check(s)"; exit 1 }
Write-Host "all runner-arg checks passed"
exit 0

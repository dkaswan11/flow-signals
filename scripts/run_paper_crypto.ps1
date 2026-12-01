# Weekly forward paper ledger for the frozen crypto TSMOM rule (docs/CRYPTO_TSMOM.md on #17).
# Local CSV only (data/paper/crypto_tsmom_ledger.csv): no broker, no orders, no keys, no account.
# Registered as the Windows task "flow-signals crypto TSMOM ledger" (Mondays 09:00 local; a missed run
# starts when the PC is next available), approved by David 2026-11-30. Logs the most recent Sunday's decision once;
# a second run that week does nothing. Log: logs/paper_crypto.log.
# Setup check on any day:  powershell -File scripts\run_paper_crypto.ps1 --dry-run
& (Join-Path $PSScriptRoot "ops_run.ps1") -Name "paper_crypto" -Script "paper_crypto_tsmom.py" -ScriptArgs $args
exit $LASTEXITCODE
' Silent launcher for the TradingView alert-email ingest (docs/STARTUPIO_ALERTS.md).
' Window style 0 = hidden. Waits so the caller sees the script exit code. Runs the checkout this
' file lives in. Files only: no network, no credentials, no orders.
Set sh = CreateObject("WScript.Shell")
Set fso = CreateObject("Scripting.FileSystemObject")
root = fso.GetParentFolderName(fso.GetParentFolderName(WScript.ScriptFullName))
sh.CurrentDirectory = root
cmd = "powershell.exe -NoProfile -NonInteractive -ExecutionPolicy Bypass -File """ & root & "\scripts\run_startupio_alert_ingest.ps1"""
rc = sh.Run(cmd, 0, True)
WScript.Quit rc

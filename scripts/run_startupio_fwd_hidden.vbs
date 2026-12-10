' Silent launcher for the "flow-signals STARTUPIO forward ledger (paper)" task (docs/STARTUPIO_FWD.md).
' Window style 0 = hidden. Waits so the task result matches the script exit code. No orders, no keys.
Set sh = CreateObject("WScript.Shell")
root = "C:\Users\kaswa\dev\trading\flow-signals-sufwd-ops"
sh.CurrentDirectory = root
cmd = "powershell.exe -NoProfile -NonInteractive -ExecutionPolicy Bypass -File """ & root & "\scripts\run_startupio_fwd.ps1"""
rc = sh.Run(cmd, 0, True)
WScript.Quit rc

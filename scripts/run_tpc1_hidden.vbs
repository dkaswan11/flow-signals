' Silent launcher for the "flow-signals TPC1 ..." scheduled tasks (docs/TPC1.md).
' Window style 0 = hidden. Waits so the task result matches the script exit code.
' Its arguments are passed to run_tpc1.ps1, e.g.  wscript.exe run_tpc1_hidden.vbs scan
' (dry run). Paper orders need "enter|manage --paper-orders" AND ledgers\tpc1\PAPER_ORDERS_APPROVED.
Set sh = CreateObject("WScript.Shell")
root = "C:\Users\kaswa\dev\trading\flow-signals-tpc1-ops"
sh.CurrentDirectory = root
cmd = "powershell.exe -NoProfile -NonInteractive -ExecutionPolicy Bypass -File """ & root & "\scripts\run_tpc1.ps1"""
For i = 0 To WScript.Arguments.Count - 1
    cmd = cmd & " " & WScript.Arguments(i)
Next
rc = sh.Run(cmd, 0, True)
WScript.Quit rc

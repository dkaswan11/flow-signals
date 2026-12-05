' Silent launcher for the "flow-signals VPS1 ..." scheduled tasks (docs/VPS1.md).
' Window style 0 = hidden. Waits so the task result matches the script exit code.
' Its arguments are passed to run_vps1.ps1, e.g.  wscript.exe run_vps1_hidden.vbs enter
' (dry run). Paper orders need "enter --paper-orders" AND ledgers\vps1\PAPER_ORDERS_APPROVED.
Set sh = CreateObject("WScript.Shell")
root = "C:\Users\kaswa\dev\trading\flow-signals-vps1-ops"
sh.CurrentDirectory = root
cmd = "powershell.exe -NoProfile -NonInteractive -ExecutionPolicy Bypass -File """ & root & "\scripts\run_vps1.ps1"""
For i = 0 To WScript.Arguments.Count - 1
    cmd = cmd & " " & WScript.Arguments(i)
Next
rc = sh.Run(cmd, 0, True)
WScript.Quit rc

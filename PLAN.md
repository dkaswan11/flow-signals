# PLAN - BRIEF_2026-12-04_V11 (TPC-1 worktree), then the Startup study

Source brief: `C:\Users\kaswa\dev\trading\BRIEF_2026-12-04_V11.md`. Hard limits: paper only, no
order endpoint in any run, no approval files, hidden wscript launchers, dry-run tasks only,
draft PRs only, no push to main, no merges, .claude/watcher/pid 8444 untouched.

## V11
- [x] S1 VPS-1 fixes (PR #24, 966e261)
- [x] S2 v1.1 greeks + VPS-1 v1.1 on the PR #24 branch (9e64dc3)
- [x] S3a TPC-1 code, combined book, CLI, launchers, tests, docs committed (51502fd..6f63f64)
- [x] S3b push feat/tpc1-confluence; open DRAFT PR stacked on feat/vps1-spy-put-spread
- [x] S3c update PR #24 body (v1.1 + shared greeks; test counts; no footer)
- [x] S4a re-pin flow-signals-vps1-ops to 9e64dc3 (git checkout --detach)
- [x] S4b create pinned detached worktree flow-signals-tpc1-ops at the TPC-1 head
- [x] S4c VPS-1 preview from vps1-ops: `python scripts\vps1.py enter --any-day --ignore-events` (verbatim)
- [x] S4d TPC-1 dry run from tpc1-ops: `python scripts\tpc1.py scan` and `enter` (verbatim)
- [x] S4e combined report once: `python scripts\tpc1.py report --vps-root ..\flow-signals-vps1-ops\ledgers\vps1` (verbatim)
- [x] S4f tasks: enable "flow-signals VPS1 entry (dry run)"; repoint "flow-signals VPS1 report (dry run)" to the combined report, weekdays 18:30; create "flow-signals TPC1 scan/entry/manage (dry run)"
- [x] S4g verify: every action wscript.exe + .vbs; no --paper-orders; no approval file
- [x] S4h trading\PROGRESS.md (verbatim outputs, conflicts, NEEDS_DECISION), DECISIONS.md, vault; PR body with outputs

## Startup study (only after every V11 box above is checked)
- [x] Read STARTUPIO_CONTEXT.md + BRIEF_2026-12-04_STARTUPIO_CONFLUENCE.md (main + addenda 1-4)
- [x] Addendum 4 STEP 0: worktree flow-signals-startupio, commit docs/STARTUPIO_CONTEXT.md
- [x] PLAN.md/PROGRESS.md in that worktree, then preregistration, then the rest

# Review instructions

Failure in this repo means a backtest or paper result that looks better than it really is
(look-ahead, fees or funding left out, tuning on the test window), or any path that could place
a live order, use real money, or leak a key. That is always Important.

- A claim about behavior needs a file and a line as evidence.
- If a bug is part of a pattern, say so, so every case gets fixed.
- When cost, fill or funding code changes, check the gross/net split and the funding sign.
- When anything touches an exchange or broker client, check the host is paper/demo or public data.
- Skip lockfiles, generated reports, data files, and anything CI already checks (ruff, pytest, gitleaks).
- Style and naming are a Nit. Report five of those at most.

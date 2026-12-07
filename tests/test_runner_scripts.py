"""The scheduled-task runners must keep a single extra argument as one argv token."""

from __future__ import annotations

import re
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
# PS 5.1 unwraps a one-element if-result to a string; @rest then splats characters.
# `$rest = @(if ...)` keeps a single extra flag as one argument.
REST_ASSIGN = re.compile(
    r"\$rest = @\(if \(\$args\.Count -gt 1\) \{ "
    r"\$args\[1\.\.\(\$args\.Count - 1\)\] \}\)"
)


def test_ps1_runners_wrap_rest_in_array() -> None:
    for name in ("run_vps1.ps1", "run_tpc1.ps1"):
        text = (SCRIPTS / name).read_text(encoding="utf-8")
        assert REST_ASSIGN.search(text), (
            f"{name} must assign `$rest = @(if ($args.Count -gt 1) "
            "{ $args[1..($args.Count - 1)] })` so Windows PowerShell 5.1 "
            "does not splat a single extra argument character by character"
        )

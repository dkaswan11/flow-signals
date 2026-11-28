"""Load ANTHROPIC_API_KEY without ever printing it. David adds the key himself."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

DEFAULT_ENV_FILE = Path("C:/Users/kaswa/dev/trading/.env")


@dataclass(frozen=True)
class ApiKey:
    value: str

    def __repr__(self) -> str:  # never leak the key through logs or tracebacks
        return "ApiKey(<redacted>)"

    __str__ = __repr__


def _from_file(path: Path) -> str | None:
    if not path.exists():
        return None
    for line in path.read_text(encoding="utf-8").splitlines():
        name, _, value = line.strip().partition("=")
        if name.strip() == "ANTHROPIC_API_KEY" and value.strip():
            return value.strip().strip("'\"")
    return None


def load_key(env_file: Path | None = None) -> ApiKey | None:
    """Environment first, then the env file (AI_ENV_FILE overrides the default path)."""
    if os.environ.get("ANTHROPIC_API_KEY"):
        return ApiKey(os.environ["ANTHROPIC_API_KEY"])
    path = env_file or Path(os.environ.get("AI_ENV_FILE", str(DEFAULT_ENV_FILE)))
    value = _from_file(path)
    return ApiKey(value) if value else None

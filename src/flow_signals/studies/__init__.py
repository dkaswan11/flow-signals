"""Study entry points. Each later family adds a module and one import here."""

from __future__ import annotations

from typing import Any

from flow_signals.studies.fixture import run as run_fixture


def run_all() -> list[dict[str, Any]]:
    return run_fixture()

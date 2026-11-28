"""Study entry points. Each later family adds a module and one import here."""

from __future__ import annotations

from typing import Any

from flow_signals.studies.confluence import run as run_confluence
from flow_signals.studies.fixture import run as run_fixture
from flow_signals.studies.gex import run as run_gex
from flow_signals.studies.gex_intraday import run as run_gex_intraday
from flow_signals.studies.kronos import run as run_kronos
from flow_signals.studies.options_flow import run as run_options_flow
from flow_signals.studies.order_flow import run as run_order_flow


def run_all() -> list[dict[str, Any]]:
    reports = run_fixture()
    reports.extend(run_order_flow())
    reports.extend(run_options_flow())
    reports.extend(run_gex())
    reports.extend(run_gex_intraday())  # empty until the Alpaca minute panels exist
    reports.extend(run_confluence())  # empty until the Alpaca minute panels exist
    reports.extend(run_kronos())  # empty until scripts/run_kronos.py has written forecasts
    return reports

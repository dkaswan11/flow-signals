"""Playbook definitions for the intraday event loop (docs/CONFLUENCE.md).

A playbook says when it may enter (window and entry rule) and how it exits:
- "mr": stop from `mr_stop`, target sVWAP (refreshed at each 5-min close), 90-min time stop.
- "tr": stop from `tr_stop`, 2R target, trail exit on a 5-min close below sVWAP.
- "hold": stop from `tr_stop`, no target, held to the flat-by time (ORB-only baseline).
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

from flow_signals.preregister import CONFLUENCE
from flow_signals.signals.confluence import mr_stop, num, tr_stop

Row = Mapping[str, Any]
EntryRule = Callable[[Row, Row | None], tuple[bool, int, dict]]


@dataclass(frozen=True)
class Playbook:
    name: str
    side: str  # the gate label that switches it on: "mr" or "tr"
    window: tuple[str, str]
    entry: EntryRule
    exits: str  # "mr" | "tr" | "hold"


def stop_distance(playbook: Playbook, close: float, row: Row) -> float:
    """Distance from the decision close to the stop. Sizing and the stop both use it."""

    stop = mr_stop(close, row) if playbook.exits == "mr" else tr_stop(close, row)
    return close - stop


def confluence_playbook(kind: str, k: int, params: Mapping[str, Any] = CONFLUENCE) -> Playbook:
    """PB-MR or PB-TR with count threshold k. Scores are read from the row (`mr_score`)."""

    if kind not in ("mr", "tr"):
        raise ValueError(kind)
    key = f"{kind}_score"

    def entry(row: Row, _prev: Row | None) -> tuple[bool, int, dict]:
        score = int(row[key])
        return score >= k, score, dict(row[f"{kind}_items"])

    window = params["mr_window"] if kind == "mr" else params["tr_window"]
    return Playbook(f"conf_{kind}_k{k}", kind, tuple(window), entry, kind)


def orb_only_playbook(params: Mapping[str, Any] = CONFLUENCE) -> Playbook:
    """Baseline: first 5-min close above the ORB high in the TR window, long to the close."""

    def entry(row: Row, prev: Row | None) -> tuple[bool, int, dict]:
        above = num(row, "close") > num(row, "orb_high")
        was_above = prev is not None and num(prev, "close") > num(prev, "orb_high")
        return above and not was_above, int(above), {"orb_cross": above and not was_above}

    return Playbook("baseline_orb_only", "tr", tuple(params["tr_window"]), entry, "hold")


def vwap_fade_playbook(params: Mapping[str, Any] = CONFLUENCE) -> Playbook:
    """Baseline: VWAP z <= -1 in the MR window, target sVWAP, MR stops."""

    def entry(row: Row, _prev: Row | None) -> tuple[bool, int, dict]:
        ok = num(row, "vwap_z") <= float(params["mr_vwap_z"])
        return ok, int(ok), {"vwap_stretch": ok}

    return Playbook("baseline_vwap_fade", "mr", tuple(params["mr_window"]), entry, "mr")

"""Event loop over 5-minute decision bars for the confluence playbooks (docs/CONFLUENCE.md).

Timing: a decision at the close of 5-min bar t uses its feature row only (data stamped at
or before that close) and fills at the open of the next 1-minute bar. Stops and targets
are checked on the 1-minute path; when both are touched in the same minute the stop fills
first. Every stop fill is at min(open, stop) less `stop_extra_bp`. A target is a resting
limit: it fills at max(open, target). Costs: half-spread + slippage (+ fees) on each
fill's notional from `CostSchedule`, the 1-minute open being treated as the mid.

Risk: risk_per_trade_frac of equity (times the session size multiplier) over the stop
distance, capped at 1x equity notional; one position; max_entries_per_day; a daily loss
stop (mark-to-market at each 5-min close, then done for the day); a weekly loss pause
(rest of the ISO week); flat by flat_by / flat_by_half_day; a kill switch.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any

import numpy as np
import pandas as pd

from flow_signals.backtest import SimResult
from flow_signals.costs import CostSchedule
from flow_signals.features.intraday import OPEN_MINUTE, prepare_1m
from flow_signals.intraday_book import Book, Position
from flow_signals.intraday_playbooks import Playbook, stop_distance
from flow_signals.preregister import CONFLUENCE, STARTING_EQUITY
from flow_signals.signals.confluence import (
    flag,
    gate,
    num,
    playbook_active,
    score_mr,
    score_tr,
    size_multiplier,
)

HALF_DAY_LAST_START = 13 * 60 - OPEN_MINUTE  # a session whose bars end by 13:00 is short


def clock_minutes(hhmm: str) -> int:
    """'15:55' -> minutes after the 09:30 open."""

    hh, mm = hhmm.split(":")
    return int(hh) * 60 + int(mm) - OPEN_MINUTE


@dataclass(frozen=True)
class SessionData:
    session: str
    ts: np.ndarray
    mod: np.ndarray
    open: np.ndarray
    high: np.ndarray
    low: np.ndarray
    close: np.ndarray
    rows: list[dict]
    ctx: dict
    half_day: bool


@dataclass(frozen=True)
class Prepared:
    sessions: list[SessionData]
    has_vixy: bool


@dataclass
class BacktestResult:
    trades: list[dict]
    daily: pd.DataFrame
    sim: SimResult
    notes: dict = field(default_factory=dict)


def prepare(
    bars_1m: pd.DataFrame,
    features: pd.DataFrame,
    context: pd.DataFrame | None,
    params: Mapping[str, Any] = CONFLUENCE,
) -> Prepared:
    """Split bars and features by session and score every row once."""

    m1 = prepare_1m(bars_1m)
    ctx_map = _context_map(context)
    by_feat = {s: part for s, part in features.groupby("session", sort=True)}
    out = []
    for session, part in m1.groupby("session", sort=True):
        if session not in by_feat:
            continue
        rows = _session_rows(by_feat[session], part["mod"].to_numpy(), params)
        ctx = ctx_map.get(str(session), {})
        short = int(part["mod"].iloc[-1]) < HALF_DAY_LAST_START
        out.append(
            SessionData(
                session=str(session),
                ts=part["ts"].to_numpy(),
                mod=part["mod"].to_numpy(),
                open=part["open"].to_numpy(dtype=float),
                high=part["high"].to_numpy(dtype=float),
                low=part["low"].to_numpy(dtype=float),
                close=part["close"].to_numpy(dtype=float),
                rows=rows,
                ctx=ctx,
                half_day=flag(ctx, "half_day") or short,
            )
        )
    has_vixy = bool(features["has_vixy"].any()) if "has_vixy" in features else False
    return Prepared(out, has_vixy)


def _context_map(context: pd.DataFrame | None) -> dict[str, dict]:
    if context is None or len(context) == 0:
        return {}
    return {str(r["session"]): r for r in context.to_dict("records")}


def _session_rows(feats: pd.DataFrame, mod: np.ndarray, params: Mapping[str, Any]) -> list:
    """Scored feature rows with the decision minute and the index of the next 1-min open."""

    close_mod = (feats["slot"].to_numpy(dtype=int) + 1) * int(params["bar_minutes"])
    nxt = np.searchsorted(mod, close_mod)
    rows = feats.to_dict("records")
    return [
        {**_scored(r, params), "_close_mod": int(c), "_nxt": int(n)}
        for r, c, n in zip(rows, close_mod, nxt, strict=True)
    ]


def _scored(row: dict, params: Mapping[str, Any]) -> dict:
    mr, mr_items = score_mr(row, params)
    tr, tr_items = score_tr(row, params)
    return {**row, "mr_score": mr, "mr_items": mr_items, "tr_score": tr, "tr_items": tr_items}


def run_backtest(
    prepared: Prepared,
    playbook: Playbook,
    cost: CostSchedule,
    *,
    gate_name: str = "nogate",
    gate_labels: Mapping[str, str] | None = None,
    sessions: Iterable[str] | None = None,
    kill_switch: bool = False,
    params: Mapping[str, Any] = CONFLUENCE,
    starting_equity: float = STARTING_EQUITY,
) -> BacktestResult:
    keep = None if sessions is None else set(sessions)
    book = Book(starting_equity, cost, params)
    for sd in prepared.sessions:
        if keep is not None and sd.session not in keep:
            continue
        label = gate_labels.get(sd.session, "none") if gate_labels else gate(gate_name, sd.ctx)
        active = playbook_active(label, playbook.side) and not kill_switch
        book.start_session(sd.session)
        if active:  # positions never carry overnight, so an inactive session is flat
            _run_session(book, sd, playbook, params)
        book.end_session()
    notes = {
        "has_vixy": prepared.has_vixy,
        "vixy_confluence": "used" if prepared.has_vixy else "VIXY absent: MR item 6 not met",
        "kill_switch": kill_switch,
        "gate": gate_name if gate_labels is None else "custom_labels",
        "playbook": playbook.name,
    }
    return BacktestResult(book.trades, book.daily_frame(), book.sim_result(), notes)


def _run_session(book: Book, sd: SessionData, pb: Playbook, params: Mapping[str, Any]) -> None:
    flat_mod = clock_minutes(params["flat_by_half_day" if sd.half_day else "flat_by"])
    w_start, w_end = clock_minutes(pb.window[0]), clock_minutes(pb.window[1])
    mult = size_multiplier(sd.ctx)
    prev: dict | None = None
    for row in sd.rows:
        close_mod, nxt = row["_close_mod"], row["_nxt"]  # nxt: first minute at the close
        if book.position is not None:
            _scan_minutes(book, sd, nxt)
        if book.position is not None:
            reason = _exit_reason(book, pb, row, close_mod, flat_mod, params)
            if reason:
                _exit_at_open(book, sd, nxt, reason, row)
                prev = row
                continue
            if pb.exits == "mr":
                book.position.target = num(row, "vwap")
        book.check_limits(num(row, "close"))
        can_enter = book.can_enter() and w_start <= close_mod <= w_end
        if can_enter and close_mod < flat_mod and nxt < len(sd.mod):
            _try_entry(book, sd, pb, row, prev, nxt, mult)
        prev = row
    if book.position is not None:
        last = len(sd.mod) - 1
        book.close_position(sd.session, sd.ts[last], sd.close[last], "session_end", None)


def _scan_minutes(book: Book, sd: SessionData, stop_at: int) -> None:
    pos = book.position
    assert pos is not None
    extra = float(book.params["stop_extra_bp"]) / 1e4
    for j in range(pos.scan_from, stop_at):
        o, h, lo = sd.open[j], sd.high[j], sd.low[j]
        if lo <= pos.stop:
            px = min(o, pos.stop) * (1.0 - extra)
            book.close_position(sd.session, sd.ts[j], px, "stop", None)
            return
        if np.isfinite(pos.target) and h >= pos.target:
            book.close_position(sd.session, sd.ts[j], max(o, pos.target), "target", None)
            return
    pos.scan_from = max(pos.scan_from, stop_at)


def _exit_reason(
    book: Book, pb: Playbook, row: dict, close_mod: int, flat_mod: int, params: Mapping
) -> str | None:
    pos = book.position
    assert pos is not None
    if close_mod >= flat_mod:
        return "flat_by"
    if book.check_limits(num(row, "close")):
        return "loss_limit"
    held = close_mod - pos.entry_mod
    if pb.exits == "mr" and held >= int(params["mr_time_stop_minutes"]):
        return "time_stop"
    if pb.exits == "tr" and num(row, "close") < num(row, "vwap"):
        return "vwap_trail"
    return None


def _exit_at_open(book: Book, sd: SessionData, nxt: int, reason: str, row: dict) -> None:
    j = min(nxt, len(sd.mod) - 1)
    px = sd.open[j] if nxt < len(sd.mod) else sd.close[j]
    book.close_position(sd.session, sd.ts[j], px, reason, row["close_ts"])
    book.check_limits(num(row, "close"))


def _try_entry(
    book: Book,
    sd: SessionData,
    pb: Playbook,
    row: dict,
    prev: dict | None,
    nxt: int,
    mult: float,
) -> None:
    ok, score, items = pb.entry(row, prev)
    if not ok:
        return
    close = num(row, "close")
    dist = stop_distance(pb, close, row)
    if not np.isfinite(dist) or dist <= 0:
        return
    shares = book.shares_for(close, dist, mult)
    if shares <= 0:
        return
    fill = float(sd.open[nxt])
    stop = fill - dist
    if pb.exits == "mr":
        target = num(row, "vwap")
    elif pb.exits == "tr":
        target = fill + float(book.params["tr_target_r"]) * dist
    else:
        target = float("nan")
    pos = Position(
        playbook=pb.name,
        entry_decision_ts=row["close_ts"],
        entry_ts=sd.ts[nxt],
        entry_mod=int(sd.mod[nxt]),
        entry_px=fill,
        shares=shares,
        stop=stop,
        target=target,
        risk_per_share=dist,
        score=score,
        items=items,
        size_mult=mult,
        scan_from=nxt,
    )
    book.open_position(pos)

"""VPS-1 orchestration: entry (Mondays 10:00 ET), manage (exits) and the daily report.

Every function takes its clock, broker and VIX series as arguments, so tests drive it offline.
Dry run is the default everywhere. In dry run the broker refuses order endpoints, and only
decisions.csv and the report are written.
"""

from __future__ import annotations

import json
import math
import time
from collections.abc import Callable
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

import pandas as pd

from flow_signals.paper_vrp import prior_vix_pct
from flow_signals.vps1 import ledger
from flow_signals.vps1.broker import PaperBroker
from flow_signals.vps1.events import event_skip_reason, events_between
from flow_signals.vps1.rules import (
    NY,
    RULES,
    close_order,
    entry_blockers,
    exit_reason,
    legs_json,
    open_order,
    pick_spread,
    puts_from_snapshots,
    vix_gate,
)

Sleep = Callable[[float], None]


def _mid(snap: dict[str, Any]) -> tuple[float, float, float, float | None]:
    q = snap.get("latestQuote") or {}
    bid, ask = float(q.get("bp") or 0.0), float(q.get("ap") or 0.0)
    delta = (snap.get("greeks") or {}).get("delta")
    return bid, ask, (bid + ask) / 2.0, (float(delta) if delta is not None else None)


def open_marks(broker: PaperBroker, root: Path) -> list[dict[str, Any]]:
    """Mark every open spread at mid: close cost, unrealized P&L, short delta."""

    out = []
    for row in ledger.open_trades(root):
        legs = json.loads(row["legs"])
        short, long_ = legs[0]["symbol"], legs[1]["symbol"]
        snaps = broker.option_snapshots([short, long_])
        sb, sa, sm, sd = _mid(snaps.get(short, {}))
        lb, la, lm, _ = _mid(snaps.get(long_, {}))
        cost = sm - lm
        credit, qty = float(row["credit"]), int(row["qty"])
        out.append({
            "row": row, "short": short, "long": long_, "short_strike": legs[0]["strike"],
            "cost_mid": cost, "cost_natural": sa - lb, "short_delta": sd,
            "unrealized": (credit - cost) * 100 * qty,
        })  # fmt: skip
    return out


def entry(
    now: datetime,
    broker: PaperBroker,
    vix: pd.Series,
    root: Path = ledger.ROOT,
    *,
    any_day: bool = False,
    ignore_events: bool = False,
    sleep: Sleep = time.sleep,
) -> dict[str, Any]:
    """Decide (and in paper mode place) this week's spread. Returns the decision row."""

    mode = "dry_run" if broker.dry_run else "paper"
    if ignore_events and not broker.dry_run:
        raise ValueError("--ignore-events is a dry-run diagnostic only")
    local = now.astimezone(NY)
    today = local.date()
    marks = open_marks(broker, root) if ledger.open_trades(root) else []
    pilot = ledger.realized_pnl(root) + sum(m["unrealized"] for m in marks)
    reasons: list[str] = []
    blocker = entry_blockers(now, len(marks), pilot, (root / "STOP").exists(), any_day)
    if blocker:
        reasons.append(blocker)
    vix_pct = prior_vix_pct(vix, today.isoformat()) if len(vix) else float("nan")
    gate_ok, gate_msg = vix_gate(vix_pct)
    if not gate_ok:
        reasons.append(gate_msg)
    spot = broker.latest_price(RULES["underlying"])
    snaps = broker.put_snapshots(
        RULES["underlying"],
        (today + timedelta(days=RULES["dte_min"])).isoformat(),
        (today + timedelta(days=RULES["dte_max"])).isoformat(),
    )
    spread, why = pick_spread(puts_from_snapshots(snaps), today)
    if why != "ok":
        reasons.append(why)
    if spread is not None:
        ev = event_skip_reason(today, spread.expiry)
        if ev and not ignore_events:
            reasons.append(ev)
        elif ev:
            reasons.append(f"[diagnostic: event filter ignored] {ev}")
    order = open_order(spread, spread.limits[0]) if spread and spread.limits else None
    blocking = [r for r in reasons if not r.startswith("[diagnostic")]
    row: dict[str, Any] = {
        "ts": local.isoformat(timespec="seconds"),
        "mode": mode,
        "action": "skip" if blocking else ("would_place" if broker.dry_run else "placing"),
        "reason": "; ".join(reasons) if reasons else f"all rules pass ({gate_msg})",
        "vix_pct": round(vix_pct, 4) if math.isfinite(vix_pct) else "",
        "spot": spot,
        "expiry": spread.expiry.isoformat() if spread else "",
        "short": spread.short.symbol if spread else "",
        "long": spread.long.symbol if spread else "",
        "short_delta": spread.short.delta if spread else "",
        "credit_mid": spread.credit_mid if spread else "",
        "limit_prices": list(spread.limits) if spread else "",
        "order": order or "",
    }
    if blocking or broker.dry_run:
        ledger.log_decision(row, root)
        return row
    assert spread is not None and order is not None
    filled = _work_order(broker, order, list(spread.limits), sleep)
    row["action"] = "placed" if filled else "skip"
    row["reason"] = "filled" if filled else "not filled at mid or mid - 0.05: skipped"
    ledger.log_decision(row, root)
    if filled:
        credit = abs(float(filled["filled_avg_price"]))
        ledger.log_trade({
            "trade_id": ledger.next_trade_id(today, root), "event": "open", "mode": mode,
            "open_ts": filled.get("filled_at") or local.isoformat(timespec="seconds"),
            "expiry": spread.expiry.isoformat(), "legs": legs_json(spread),
            "qty": RULES["qty"], "credit": credit, "nbbo_mid_at_entry": spread.credit_mid,
            "fill_slippage": round(spread.credit_mid - credit, 4), "vix_pct": row["vix_pct"],
        }, root)  # fmt: skip
    return row


def _work_order(
    broker: PaperBroker, order: dict[str, Any], limits: list[float], sleep: Sleep, sign: int = -1
) -> dict[str, Any] | None:
    """Send at limits[0]; after 5 min re-price once to limits[1]; then cancel. Paper only."""

    placed = broker.submit_order(order)
    oid = str(placed["id"])
    for k, price in enumerate(limits):
        if k > 0:
            broker.replace_order(oid, f"{sign * price:.2f}")
        sleep(RULES["reprice_wait_s"])
        state = broker.get_order(oid)
        if state.get("status") == "filled":
            return state
    broker.cancel_order(oid)
    return None


def manage(
    now: datetime, broker: PaperBroker, root: Path = ledger.ROOT, sleep: Sleep = time.sleep
) -> list[dict[str, Any]]:
    """Check every open spread against the exit rules; close it (paper) or log it (dry run)."""

    out = []
    local = now.astimezone(NY)
    for m in open_marks(broker, root):
        row = m["row"]
        credit, qty = float(row["credit"]), int(row["qty"])
        why = exit_reason(credit, m["cost_mid"], now, date.fromisoformat(row["expiry"]))
        if why is None:
            continue
        debit = math.ceil(max(m["cost_mid"], 0.01) * 100 - 1e-9) / 100
        prices = [debit, round(debit + RULES["reprice_step"], 2)]
        if why.startswith("time_exit"):
            prices.append(round(max(m["cost_natural"], prices[-1]), 2))  # never hold to expiry
        order = close_order(m["short"], m["long"], prices[0], qty)
        rec = {"trade_id": row["trade_id"], "reason": why, "order": order, "prices": prices}
        if broker.dry_run:
            ledger.log_decision({"ts": local.isoformat(timespec="seconds"), "mode": "dry_run",
                                 "action": "would_close", "reason": f"{row['trade_id']}: {why}",
                                 "order": order, "limit_prices": prices}, root)  # fmt: skip
        else:
            filled = _work_order(broker, order, prices, sleep, sign=1)
            if filled:
                paid = abs(float(filled["filled_avg_price"]))
                ledger.log_trade({
                    "trade_id": row["trade_id"], "event": "close", "mode": "paper",
                    "open_ts": row["open_ts"], "expiry": row["expiry"], "legs": row["legs"],
                    "qty": qty, "credit": credit,
                    "exit_ts": filled.get("filled_at") or local.isoformat(timespec="seconds"),
                    "exit_reason": why, "exit_debit": paid,
                    "pnl": round((credit - paid) * 100 * qty, 2), "vix_pct": row["vix_pct"],
                }, root)  # fmt: skip
            rec["filled"] = bool(filled)
        out.append(rec)
    return out


def next_monday(day: date) -> date:
    return day + timedelta(days=(7 - day.weekday()) % 7 or 7)


def report(now: datetime, broker: PaperBroker | None, root: Path = ledger.ROOT) -> str:
    """The daily text for Maven/David. Written to reports/YYYY-MM-DD.txt and latest.txt."""

    local = now.astimezone(NY)
    today = local.date()
    marks = open_marks(broker, root) if broker is not None and ledger.open_trades(root) else []
    realized = ledger.realized_pnl(root)
    unreal = sum(m["unrealized"] for m in marks)
    spot = broker.latest_price(RULES["underlying"]) if broker is not None else float("nan")
    mode = "DRY RUN (no orders)" if (broker is None or broker.dry_run) else "PAPER (Alpaca paper)"
    lines = [
        f"VPS-1 daily report {today} (generated {local:%H:%M} ET) - {mode}",
        f"Pilot P&L: realized ${realized:.2f}, open ${unreal:.2f}, total ${realized + unreal:.2f} "
        f"(pilot stops at -$150)",
        f"Open spreads: {len(marks)} of max 2",
    ]
    for m in marks:
        dist = spot - float(m["short_strike"])
        lines.append(
            f"  {m['row']['trade_id']}: {m['short']} / {m['long']} exp {m['row']['expiry']}, "
            f"credit ${float(m['row']['credit']):.2f}, close cost ${m['cost_mid']:.2f}, "
            f"P&L ${m['unrealized']:.2f}, short delta {m['short_delta']}, "
            f"SPY {spot:.2f} is {dist:.2f} ({dist / spot:.1%}) above the short strike"
        )
    last = ledger.decisions(root)
    if last:
        d = last[-1]
        lines.append(f"Last decision {d['ts']}: {d['action']} - {d['reason']}")
    nxt = next_monday(today) if local.weekday() != 0 or local.hour >= 10 else today
    window = events_between(nxt, nxt + timedelta(days=RULES["dte_max"]))
    ev = ", ".join(f"{n} {d}" for d, n in window) or "none"
    lines.append(f"Next entry check: {nxt} 10:00 ET; FOMC/CPI within 14 days of it: {ev}")
    text = "\n".join(lines) + "\n"
    out = root / "reports"
    out.mkdir(parents=True, exist_ok=True)
    for name in (f"{today}.txt", "latest.txt"):
        tmp = out / (name + ".tmp")
        tmp.write_text(text, encoding="utf-8")
        tmp.replace(out / name)
    return text

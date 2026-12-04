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
from datetime import time as time_of_day
from pathlib import Path
from typing import Any

import pandas as pd

from flow_signals.calendar import is_trading_day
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
CANCEL_CONFIRM_READS = 5
CANCEL_CONFIRM_WAIT_S = 2.0


class OrderStateUnresolved(RuntimeError):
    """Loud failure: we can't tell whether a paper position exists. A human must check."""


MARKET_OPEN = time_of_day(9, 35)
MARKET_CLOSE = time_of_day(15, 55)


def _side(q: dict[str, Any], key: str) -> float:
    try:
        return float(q.get(key) or 0.0)
    except (TypeError, ValueError):
        return 0.0


def _quote(snap: dict[str, Any] | None) -> tuple[float, float, float | None]:
    """(bid, ask, delta). A missing snapshot gives (0, 0, None)."""

    snap = snap or {}
    q = snap.get("latestQuote") or {}
    delta = (snap.get("greeks") or {}).get("delta")
    return _side(q, "bp"), _side(q, "ap"), (float(delta) if delta is not None else None)


def _two_sided(bid: float, ask: float) -> bool:
    return bid > 0 and ask > 0 and ask >= bid


def open_marks(broker: PaperBroker, root: Path) -> list[dict[str, Any]]:
    """Mark every open spread.

    A spread is markable only if both legs have a valid two-sided quote. Otherwise `cost_mid`
    and `unrealized` are None: no take-profit or stop is judged on it, and it is left out of
    the pilot-stop total. `time_exit_debit` is the best close price available from whatever
    valid quotes exist (short ask minus long bid, the long counted at 0 without a bid, capped
    at the $2 width), or None when the short leg has no ask at all.
    """

    out = []
    for row in ledger.open_trades(root):
        legs = json.loads(row["legs"])
        short, long_ = legs[0]["symbol"], legs[1]["symbol"]
        snaps = broker.option_snapshots([short, long_])
        sb, sa, sd = _quote(snaps.get(short))
        lb, la, _ = _quote(snaps.get(long_))
        credit, qty = float(row["credit"]), int(row["qty"])
        markable = _two_sided(sb, sa) and _two_sided(lb, la)
        cost = ((sb + sa) / 2.0 - (lb + la) / 2.0) if markable else None
        exit_debit = min(sa - max(lb, 0.0), RULES["width"]) if sa > 0 else None
        out.append(
            {
                "row": row,
                "short": short,
                "long": long_,
                "short_strike": legs[0]["strike"],
                "markable": markable,
                "cost_mid": cost,
                "time_exit_debit": exit_debit,
                "short_delta": sd,
                "unrealized": (credit - cost) * 100 * qty if cost is not None else None,
            }
        )
    return out


def in_market_hours(now: datetime) -> bool:
    local = now.astimezone(NY)
    return is_trading_day(local.date().isoformat()) and MARKET_OPEN <= local.time() <= MARKET_CLOSE


def _known_unrealized(marks: list[dict[str, Any]]) -> float:
    return sum(m["unrealized"] for m in marks if m["unrealized"] is not None)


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
    pilot = ledger.realized_pnl(root) + _known_unrealized(marks)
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
        ledger.log_trade(
            {
                "trade_id": ledger.next_trade_id(today, root),
                "event": "open",
                "mode": mode,
                "open_ts": filled.get("filled_at") or local.isoformat(timespec="seconds"),
                "expiry": spread.expiry.isoformat(),
                "legs": legs_json(spread),
                "qty": RULES["qty"],
                "credit": credit,
                "nbbo_mid_at_entry": spread.credit_mid,
                "fill_slippage": round(spread.credit_mid - credit, 4),
                "vix_pct": row["vix_pct"],
            },
            root,
        )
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
    # A fill can land between the last status read and the cancel. Re-read before giving up:
    # a filled order is a position and must be recorded; only a confirmed cancel is a skip.
    for _ in range(CANCEL_CONFIRM_READS):
        state = broker.get_order(oid)
        status = state.get("status")
        if status == "filled":
            return state
        if status in ("canceled", "expired", "rejected"):
            return None
        sleep(CANCEL_CONFIRM_WAIT_S)
    raise OrderStateUnresolved(f"order {oid} neither filled nor canceled after cancel: {status}")


def manage(
    now: datetime, broker: PaperBroker, root: Path = ledger.ROOT, sleep: Sleep = time.sleep
) -> list[dict[str, Any]]:
    """Check every open spread against the exit rules; close it (paper) or log it (dry run).

    No order is sent outside 09:35-15:55 ET on a trading day. An unmarkable spread is judged
    only on the time exit, which uses `time_exit_debit`; if even that is unavailable, a loud
    decision row is written and nothing is sent.
    """

    local = now.astimezone(NY)
    stamp = local.isoformat(timespec="seconds")
    if not in_market_hours(now):
        return [{"skipped": "outside regular market hours (09:35-15:55 ET)", "ts": stamp}]
    out = []
    for m in open_marks(broker, root):
        row = m["row"]
        credit, qty = float(row["credit"]), int(row["qty"])
        why = exit_reason(credit, m["cost_mid"], now, date.fromisoformat(row["expiry"]))
        if why is None:
            continue
        if m["cost_mid"] is not None:
            debit = math.ceil(max(m["cost_mid"], 0.01) * 100 - 1e-9) / 100
            prices = [debit, round(debit + RULES["reprice_step"], 2)]
        elif m["time_exit_debit"] is not None:
            prices = [math.ceil(max(m["time_exit_debit"], 0.01) * 100 - 1e-9) / 100]
        else:
            note = (
                f"LOUD: {row['trade_id']} must close ({why}) but has no valid quote on the "
                "short leg; nothing sent - check the position by hand"
            )
            ledger.log_decision(
                {
                    "ts": stamp,
                    "mode": "dry_run" if broker.dry_run else "paper",
                    "action": "close_unpriceable",
                    "reason": note,
                },
                root,
            )
            out.append({"trade_id": row["trade_id"], "reason": why, "unpriceable": True})
            continue
        if why.startswith("time_exit") and m["time_exit_debit"] is not None:
            prices.append(round(max(m["time_exit_debit"], prices[-1]), 2))
        order = close_order(m["short"], m["long"], prices[0], qty)
        rec = {"trade_id": row["trade_id"], "reason": why, "order": order, "prices": prices}
        if broker.dry_run:
            ledger.log_decision(
                {
                    "ts": stamp,
                    "mode": "dry_run",
                    "action": "would_close",
                    "reason": f"{row['trade_id']}: {why}",
                    "order": order,
                    "limit_prices": prices,
                },
                root,
            )
        else:
            filled = _work_order(broker, order, prices, sleep, sign=1)
            if filled:
                paid = abs(float(filled["filled_avg_price"]))
                ledger.log_trade(
                    {
                        "trade_id": row["trade_id"],
                        "event": "close",
                        "mode": "paper",
                        "open_ts": row["open_ts"],
                        "expiry": row["expiry"],
                        "legs": row["legs"],
                        "qty": qty,
                        "credit": credit,
                        "exit_ts": filled.get("filled_at") or stamp,
                        "exit_reason": why,
                        "exit_debit": paid,
                        "pnl": round((credit - paid) * 100 * qty, 2),
                        "vix_pct": row["vix_pct"],
                    },
                    root,
                )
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
    unreal = _known_unrealized(marks)
    unmarked = sum(1 for m in marks if not m["markable"])
    spot = broker.latest_price(RULES["underlying"]) if broker is not None else float("nan")
    mode = "DRY RUN (no orders)" if (broker is None or broker.dry_run) else "PAPER (Alpaca paper)"
    lines = [
        f"VPS-1 daily report {today} (generated {local:%H:%M} ET) - {mode}",
        f"Pilot P&L: realized ${realized:.2f}, open ${unreal:.2f}, total ${realized + unreal:.2f} "
        f"(pilot stops at -$150)"
        + (f"; {unmarked} spread(s) mark unavailable, not counted" if unmarked else ""),
        f"Open spreads: {len(marks)} of max 2",
    ]
    for m in marks:
        dist = spot - float(m["short_strike"])
        if not m["markable"]:
            lines.append(
                f"  {m['row']['trade_id']}: {m['short']} / {m['long']} exp {m['row']['expiry']}, "
                f"credit ${float(m['row']['credit']):.2f}, mark unavailable (no two-sided quote), "
                f"SPY {spot:.2f} is {dist:.2f} above the short strike"
            )
            continue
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

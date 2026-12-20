"""VPS-1 orchestration (rules v1.1): entry (Mondays 10:00 ET), manage (exits), daily report.

Every function takes its clock, broker and market context as arguments, so tests drive it
offline. Dry run is the default everywhere. In dry run the broker refuses order endpoints, and
only decisions_v11.csv and the report are written.
"""

from __future__ import annotations

import json
import math
import time
import urllib.error
from collections.abc import Callable
from datetime import date, datetime, timedelta
from datetime import time as time_of_day
from pathlib import Path
from typing import Any

from flow_signals.calendar import is_trading_day
from flow_signals.greeks import bsm
from flow_signals.vps1 import context, exits, ledger
from flow_signals.vps1.broker import PaperBroker
from flow_signals.vps1.events import events_between
from flow_signals.vps1.gates import Market, gates, is_opex_thu_fri
from flow_signals.vps1.rules import (
    NY,
    RULES,
    close_order,
    entry_blockers,
    legs_json,
    open_order,
)
from flow_signals.vps1.select import greek_limit_breaches, select, spread_greeks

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
                "short_bid": sb,
                "short_ask": sa,
                "long_bid": lb,
                "long_ask": la,
                "unrealized": (credit - cost) * 100 * qty if cost is not None else None,
            }
        )
    return out


def in_market_hours(now: datetime) -> bool:
    local = now.astimezone(NY)
    return is_trading_day(local.date().isoformat()) and MARKET_OPEN <= local.time() <= MARKET_CLOSE


def _known_unrealized(marks: list[dict[str, Any]]) -> float:
    return sum(m["unrealized"] for m in marks if m["unrealized"] is not None)


BuildContext = Callable[[datetime, PaperBroker], context.Context]
RiskCheck = Callable[[dict[str, Any]], list[str]]


def _default_context(now: datetime, broker: PaperBroker) -> context.Context:
    return context.build(now, broker)


def entry(
    now: datetime,
    broker: PaperBroker,
    root: Path = ledger.ROOT,
    *,
    any_day: bool = False,
    ignore_events: bool = False,
    sleep: Sleep = time.sleep,
    build_context: BuildContext = _default_context,
    risk_check: RiskCheck | None = None,
) -> dict[str, Any]:
    """Decide (and in paper mode place) this week's spread under rules v1.1."""

    mode = "dry_run" if broker.dry_run else "paper"
    if ignore_events and not broker.dry_run:
        raise ValueError("--ignore-events is a dry-run diagnostic only")
    local = now.astimezone(NY)
    today = local.date()
    reasons: list[str] = []
    frozen = ledger.freeze_run(root)
    if frozen:
        reasons.append(frozen)
    marks = open_marks(broker, root) if ledger.open_trades(root) else []
    pilot = ledger.realized_pnl(root) + _known_unrealized(marks)
    blocker = entry_blockers(now, len(marks), pilot, (root / "STOP").exists(), any_day)
    if blocker:
        reasons.append(blocker)
    opened = ledger.opened_on(today, root)
    if opened:
        reasons.append(f"a spread was already opened this Monday ({opened}); one entry per week")
    ctx = build_context(now, broker)
    m = ctx.market
    spot = m.spot or 0.0
    spread, why, legs = select(ctx.contracts, today, spot, m.low20, m.put_wall)
    if why != "ok":
        reasons.append(why)
    gate_rows = gates(m, spread.expiry if spread else None)
    for name, ok, detail in gate_rows:
        if ok:
            continue
        if name == "events" and ignore_events:
            reasons.append(f"[diagnostic: event filter ignored] {detail}")
        else:
            reasons.append(detail)
    sg = spread_greeks(*legs) if legs else None
    if sg is not None and spread is not None and spread.limits:
        reasons += greek_limit_breaches(
            sg, [ledger.entry_greeks(r) for r in ledger.open_trades(root)]
        )
    order = open_order(spread, spread.limits[0]) if spread and spread.limits else None
    if order is not None:
        order["client_order_id"] = ledger.next_trade_id(today, root)
    if order is not None and risk_check is not None:
        reasons += risk_check({"sleeve": "VPS1", "spread": spread, "greeks": sg, "market": m})
    blocking = [r for r in reasons if not r.startswith("[diagnostic")]
    short_c, long_c = legs if legs else (None, None)
    row: dict[str, Any] = {
        "ts": local.isoformat(timespec="seconds"),
        "rules": ledger.RULES_VERSION,
        "mode": mode,
        "action": "skip" if blocking else ("would_place" if broker.dry_run else "placing"),
        "reason": "; ".join(reasons) if reasons else "all v1.1 rules pass",
        "gates": {name: {"ok": ok, "detail": detail} for name, ok, detail in gate_rows},
        "vix": m.vix,
        "vix_pct": m.vix_pct,
        "vix_ratio": round(m.vix_ratio, 4) if m.vix_ratio is not None else None,
        "vrp": round(m.vrp, 3) if m.vrp is not None else None,
        "gex": m.gex,
        "spot": m.spot,
        "low20": m.low20,
        "put_wall": m.put_wall,
        "flip": round(m.flip, 2) if m.flip is not None else None,
        "expiry": spread.expiry.isoformat() if spread else "",
        "short": spread.short.symbol if spread else "",
        "long": spread.long.symbol if spread else "",
        "short_delta_own": round(short_c.delta, 4)
        if short_c and short_c.delta is not None
        else None,
        "short_delta_vendor": short_c.vendor_delta if short_c else None,
        "short_iv": round(short_c.iv, 4) if short_c and short_c.iv is not None else None,
        "credit_mid": spread.credit_mid if spread else "",
        "limit_prices": list(spread.limits) if spread else "",
        "position_greeks": sg.__dict__ if sg else None,
        "notes": list(m.notes),
        "order": order or "",
    }
    if blocking or broker.dry_run:
        ledger.log_decision(row, root)
        return row
    assert spread is not None and order is not None and short_c is not None and sg is not None
    try:
        filled, reason = _work_order(broker, order, list(spread.limits), sleep)
    except OrderStateUnresolved as exc:
        row["action"] = "error"
        row["reason"] = f"LOUD: {exc}"
        ledger.log_decision(row, root)
        raise
    row["action"] = "placed" if filled else "skip"
    row["reason"] = reason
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
                "vix_pct": m.vix_pct,
                "entry_delta": round(sg.delta_shares, 4),
                "entry_gamma": round(sg.gamma_shares_per_usd, 6),
                "entry_theta": round(sg.theta_usd_per_day, 4),
                "entry_vega": round(sg.vega_usd_per_pt, 4),
                "entry_iv": row["short_iv"],
                "entry_vix": m.vix,
                "put_wall": m.put_wall,
                "flip": row["flip"],
                "gates_json": row["gates"],
            },
            root,
        )
    return row


def _error_detail(exc: BaseException) -> str:
    if isinstance(exc, urllib.error.HTTPError):
        try:
            raw = exc.read() or b""
        except OSError:
            raw = b""
        text = raw.decode("utf-8", "replace").strip()[:200]
        return f"HTTP {exc.code} {exc.reason}" + (f": {text}" if text else "")
    return str(exc)


def _cancel_and_confirm(
    broker: PaperBroker, oid: str, sleep: Sleep, *, prefix: str = ""
) -> dict[str, Any] | None:
    """Cancel a working order and confirm the result. A fill during cancel is returned.

    A confirmed cancel/expire/reject is None. Anything else raises OrderStateUnresolved.
    """

    cancel_err: BaseException | None = None
    try:
        broker.cancel_order(oid)
    except (urllib.error.HTTPError, urllib.error.URLError) as exc:
        cancel_err = exc
    status = "unknown"
    for _ in range(CANCEL_CONFIRM_READS):
        try:
            state = broker.get_order(oid)
        except (urllib.error.HTTPError, urllib.error.URLError) as exc:
            detail = f"order {oid} unreadable after cancel: {_error_detail(exc)}"
            raise OrderStateUnresolved(f"{prefix}: {detail}" if prefix else detail) from exc
        status = state.get("status")
        if status == "filled":
            return state
        if status in ("canceled", "expired", "rejected"):
            return None
        sleep(CANCEL_CONFIRM_WAIT_S)
    detail = f"order {oid} neither filled nor canceled after cancel: {status}"
    if cancel_err is not None:
        detail += f" (cancel failed: {_error_detail(cancel_err)})"
    raise OrderStateUnresolved(f"{prefix}: {detail}" if prefix else detail)


def _after_replace_rejected(
    broker: PaperBroker, oid: str, sleep: Sleep, detail: str
) -> tuple[dict[str, Any] | None, str]:
    filled = _cancel_and_confirm(broker, oid, sleep, prefix=f"replace rejected ({detail})")
    if filled:
        return filled, "filled"
    return None, f"replace rejected ({detail}): working order canceled"


def _work_order(
    broker: PaperBroker, order: dict[str, Any], limits: list[float], sleep: Sleep, sign: int = -1
) -> tuple[dict[str, Any] | None, str]:
    """Send at limits[0]; after 5 min re-price once to limits[1]; then cancel. Paper only.

    If the reprice is rejected, cancel the working order immediately and confirm the
    cancel. A confirmed cancel is a skip; a fill during cancel is recorded; anything
    else raises OrderStateUnresolved so a working order is never left untracked.
    """

    placed = broker.submit_order(order)
    oid = str(placed["id"])
    for k, price in enumerate(limits):
        if k > 0:
            try:
                replaced = broker.replace_order(oid, f"{sign * price:.2f}")
            except (urllib.error.HTTPError, urllib.error.URLError) as exc:
                return _after_replace_rejected(broker, oid, sleep, _error_detail(exc))
            if replaced.get("status") in {"rejected", "canceled", "expired"}:
                return _after_replace_rejected(
                    broker, oid, sleep, f"status {replaced.get('status')}"
                )
        sleep(RULES["reprice_wait_s"])
        state = broker.get_order(oid)
        if state.get("status") == "filled":
            return state, "filled"
    # A fill can land between the last status read and the cancel. Re-read before giving up:
    # a filled order is a position and must be recorded; only a confirmed cancel is a skip.
    filled = _cancel_and_confirm(broker, oid, sleep)
    if filled:
        return filled, "filled"
    return None, "not filled at mid or mid - 0.05: skipped"


def manage(
    now: datetime,
    broker: PaperBroker,
    root: Path = ledger.ROOT,
    sleep: Sleep = time.sleep,
    market: Market | None = None,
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
        pos = exits.OpenSpread(
            credit,
            date.fromisoformat(row["expiry"]),
            float(m["short_strike"]),
            float(row["entry_vix"]) if row.get("entry_vix") else None,
        )
        short_delta = _own_short_delta(m, market, now)
        why = exits.early_close(pos, m["cost_mid"], short_delta, market, now)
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
            try:
                filled, work_reason = _work_order(broker, order, prices, sleep, sign=1)
            except OrderStateUnresolved as exc:
                note = f"LOUD: {row['trade_id']}: {exc}"
                ledger.log_decision(
                    {
                        "ts": stamp,
                        "mode": "paper",
                        "action": "error",
                        "reason": note,
                        "order": order,
                    },
                    root,
                )
                rec["error"] = str(exc)
                out.append(rec)
                raise
            if not filled and work_reason.startswith("replace rejected"):
                ledger.log_decision(
                    {
                        "ts": stamp,
                        "mode": "paper",
                        "action": "skip",
                        "reason": f"{row['trade_id']}: {work_reason}",
                        "order": order,
                    },
                    root,
                )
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
                        "exit_rule": why,
                    },
                    root,
                )
            rec["filled"] = bool(filled)
        out.append(rec)
    return out


def _own_short_delta(m: dict[str, Any], market: Market | None, now: datetime) -> float | None:
    """Own BSM delta of the short put from its current two-sided mid; None if not computable."""

    if market is None or market.spot is None or market.r is None or not m["markable"]:
        return None
    bid, ask = m["short_bid"], m["short_ask"]
    expiry = date.fromisoformat(m["row"]["expiry"])
    t = bsm.year_fraction(now, expiry)
    strike = float(m["short_strike"])
    iv = bsm.implied_vol((bid + ask) / 2.0, market.spot, strike, t, market.r, market.q, "P")
    return bsm.greeks(market.spot, strike, t, market.r, market.q, iv, "P").delta if iv else None


def next_monday(day: date) -> date:
    return day + timedelta(days=(7 - day.weekday()) % 7 or 7)


GREEK_COLS = ("trade_id", "date", "spot", "value", "delta", "gamma", "theta", "vega", "iv")


def _position_snap(m: dict[str, Any], market: Market, now: datetime) -> exits.Snap | None:
    if not m["markable"] or market.spot is None or market.r is None:
        return None
    expiry = date.fromisoformat(m["row"]["expiry"])
    t = bsm.year_fraction(now, expiry)
    legs = []
    for side, bid, ask in (
        ("short", m["short_bid"], m["short_ask"]),
        ("long", m["long_bid"], m["long_ask"]),
    ):
        strike = float(m["short_strike"]) - (RULES["width"] if side == "long" else 0.0)
        iv = bsm.implied_vol((bid + ask) / 2.0, market.spot, strike, t, market.r, market.q, "P")
        if iv is None:
            return None
        legs.append((iv, bsm.greeks(market.spot, strike, t, market.r, market.q, iv, "P")))
    (iv_s, gs), (_, gl) = legs
    qty = int(m["row"]["qty"])
    n = 100.0 * qty
    return exits.Snap(
        spot=market.spot,
        value=float(m["cost_mid"]),
        delta=n * (-gs.delta + gl.delta),
        gamma=n * (-gs.gamma + gl.gamma),
        theta=n * (-gs.theta + gl.theta) / 365.0,
        vega=n * (-gs.vega + gl.vega) / 100.0,
        iv=iv_s,
    )


def sleeve_lines(
    now: datetime, broker: PaperBroker | None, root: Path, market: Market | None
) -> tuple[list[str], dict[str, float]]:
    """VPS-1 lines for the daily report, plus totals used by the combined book."""

    local = now.astimezone(NY)
    today = local.date()
    marks = open_marks(broker, root) if broker is not None and ledger.open_trades(root) else []
    realized = ledger.realized_pnl(root)
    unreal = _known_unrealized(marks)
    unmarked = sum(1 for m in marks if not m["markable"])
    spot = market.spot if market and market.spot else float("nan")
    lines = [
        f"VPS-1 ({ledger.RULES_VERSION}): pilot P&L realized ${realized:.2f}, open ${unreal:.2f}, "
        f"total ${realized + unreal:.2f} (stops at -$150); open {len(marks)}/2"
        + (f"; {unmarked} mark unavailable, not counted" if unmarked else "")
    ]
    max_loss = 0.0
    for m in marks:
        row = m["row"]
        max_loss += (RULES["width"] - float(row["credit"])) * 100 * int(row["qty"])
        dist = spot - float(m["short_strike"])
        head = (
            f"  {row['trade_id']}: {m['short']} / {m['long']} exp {row['expiry']}, "
            f"credit ${float(row['credit']):.2f}"
        )
        if not m["markable"]:
            lines.append(
                f"{head}, mark unavailable (no two-sided quote), SPY {dist:+.2f} vs short strike"
            )
            continue
        snap = _position_snap(m, market, now) if market else None
        text = (
            f"{head}, close cost ${m['cost_mid']:.2f}, P&L ${m['unrealized']:.2f}, "
            f"SPY {dist:+.2f} ({dist / spot:.1%}) vs short strike"
        )
        if snap is not None:
            text += (
                f", delta {snap.delta:+.1f} sh, theta {snap.theta:+.2f} $/d, "
                f"vega {snap.vega:+.2f} $/pt"
            )
            prev = _last_greeks(root, row["trade_id"])
            _record_greeks(root, row["trade_id"], today, snap)
            if prev is not None and prev[0] < today:
                a = exits.attribution(prev[1], snap, (today - prev[0]).days, int(row["qty"]))
                text += (
                    f"; P&L since {prev[0]}: {a['actual']:+.2f} (delta {a['delta']:+.2f}, gamma "
                    f"{a['gamma']:+.2f}, theta {a['theta']:+.2f}, vega {a['vega']:+.2f}, "
                    f"residual {a['residual']:+.2f})"
                )
        lines.append(text)
    last = ledger.decisions(root)
    if last:
        d = last[-1]
        lines.append(f"  Last VPS-1 decision {d['ts']}: {d['action']} - {d['reason']}")
    nxt = next_monday(today) if local.weekday() != 0 or local.hour >= 10 else today
    window = events_between(nxt, nxt + timedelta(days=RULES["dte_max"]))
    ev = ", ".join(f"{n} {d}" for d, n in window) or "none"
    lines.append(f"  Next VPS-1 entry check: {nxt} 10:00 ET; FOMC/CPI within 14 days: {ev}")
    totals = {
        "realized": realized,
        "open_pnl": unreal,
        "max_loss": max_loss,
        "open": float(len(marks)),
    }
    return lines, totals


def _last_greeks(root: Path, trade_id: str) -> tuple[date, exits.Snap] | None:
    rows = [r for r in ledger.read_csv(root / "greeks_daily.csv") if r["trade_id"] == trade_id]
    if not rows:
        return None
    r = rows[-1]
    snap = exits.Snap(
        *(float(r[k]) for k in ("spot", "value", "delta", "gamma", "theta", "vega", "iv"))
    )
    return date.fromisoformat(r["date"]), snap


def _record_greeks(root: Path, trade_id: str, day: date, snap: exits.Snap) -> None:
    rows = ledger.read_csv(root / "greeks_daily.csv")
    if any(r["trade_id"] == trade_id and r["date"] == day.isoformat() for r in rows):
        return
    ledger.append_rows(
        root / "greeks_daily.csv",
        GREEK_COLS,
        [{"trade_id": trade_id, "date": day.isoformat(), **snap.__dict__}],
    )


def regime_line(market: Market | None) -> str:
    if market is None:
        return "Regime: market data unavailable"

    def f(x: float | None, fmt: str) -> str:
        return format(x, fmt) if x is not None else "NA"

    return (
        f"Regime: VIX {f(market.vix, '.2f')} (pct {f(market.vix_pct, '.2f')}) | VIX/VIX3M "
        f"{f(market.vix_ratio, '.3f')} | VRP {f(market.vrp, '+.2f')} | "
        f"GEX {f(market.gex, ',.0f')} | "
        f"20d low {f(market.low20, '.2f')} | put wall {f(market.put_wall, '.0f')} | OPEX Thu/Fri "
        f"{'yes' if is_opex_thu_fri(market.day) else 'no'}"
    )


def report(
    now: datetime,
    broker: PaperBroker | None,
    root: Path = ledger.ROOT,
    market: Market | None = None,
) -> str:
    """VPS-1-only daily text (reports/YYYY-MM-DD.txt and latest.txt). The combined book report
    (book/report.py, TPC-1 branch) reuses sleeve_lines."""

    local = now.astimezone(NY)
    mode = "DRY RUN (no orders)" if (broker is None or broker.dry_run) else "PAPER (Alpaca paper)"
    body, _ = sleeve_lines(now, broker, root, market)
    text = (
        "\n".join(
            [
                f"VPS-1 daily report {local.date()} ({local:%H:%M} ET) - {mode}",
                regime_line(market),
                *body,
            ]
        )
        + "\n"
    )
    write_report(root / "reports", local.date(), text)
    return text


def write_report(folder: Path, day: date, text: str) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    for name in (f"{day}.txt", "latest.txt"):
        tmp = folder / (name + ".tmp")
        tmp.write_text(text, encoding="utf-8")
        tmp.replace(folder / name)

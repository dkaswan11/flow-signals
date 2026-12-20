"""TPC-1 orchestration: scan (weekdays ~16:20 ET), enter (09:25 ET), manage (09:35 / 15:55 ET).

Dry run is the default. In dry run the broker refuses every order endpoint before any network
call, and only setups/outcomes/decisions and the report are written. Paper mode needs
--paper-orders plus the approval file (scripts/tpc1.py).
"""

from __future__ import annotations

import time
from collections.abc import Callable
from datetime import date, datetime
from datetime import time as time_of_day
from pathlib import Path
from typing import Any

import pandas as pd

from flow_signals.book import risk as brisk
from flow_signals.book import state as bstate
from flow_signals.calendar import is_trading_day
from flow_signals.greeks.vol import GetText, http_text
from flow_signals.tpc1 import data, greektags, ledger
from flow_signals.tpc1.calendar import ny_date
from flow_signals.tpc1.outcomes import outcome
from flow_signals.tpc1.portfolio import BookState, select_trades
from flow_signals.tpc1.rules import RULES, UNIVERSE, cost_bp
from flow_signals.tpc1.scan import Regime, Setup, scan_day
from flow_signals.tpc1.signals import beta, features
from flow_signals.vps1 import ledger as vledger
from flow_signals.vps1.broker import PaperBroker
from flow_signals.vps1.rules import NY

Sleep = Callable[[float], None]
FetchChain = Callable[[str, float, bool], greektags.ChainData | None]
FILL_READS = 5
FILL_WAIT_S = 3.0
LATE_MANAGE = (15, 50)
OPG_WINDOW = (time_of_day(4, 0), time_of_day(9, 28))


def _stamp(now: datetime) -> str:
    return now.astimezone(NY).isoformat(timespec="seconds")


def _mode(broker: PaperBroker) -> str:
    return "dry_run" if broker.dry_run else "paper"


def load_features(broker: PaperBroker, now: datetime, day: date) -> dict[str, pd.DataFrame]:
    bars = data.load_bars(broker, now, UNIVERSE, day)
    return {s: features(b) for s, b in bars.items() if len(b)}


def betas_of(feats: dict[str, pd.DataFrame]) -> dict[str, float | None]:
    spy = feats.get("SPY")
    if spy is None:
        return {}
    return {s: (1.0 if s == "SPY" else beta(f["ret"], spy["ret"])) for s, f in feats.items()}


def last_prices(feats: dict[str, pd.DataFrame]) -> dict[str, float]:
    return {s: float(f["close"].iloc[-1]) for s, f in feats.items() if len(f)}


def greek_tags(
    fetch: FetchChain | None,
    feats: dict[str, pd.DataFrame],
    day: date,
    root: Path,
) -> dict[str, dict[str, Any]]:
    """Logged-only tags for every universe symbol; NA everywhere on an outage."""

    if fetch is None:
        return {}
    prices = last_prices(feats)
    spy_ref = fetch("SPY", prices["SPY"], True) if "SPY" in prices else None
    out: dict[str, dict[str, Any]] = {}
    archive = []
    for sym in UNIVERSE:
        if sym not in prices:
            continue
        own = spy_ref if sym == "SPY" else fetch(sym, prices[sym], sym == "QQQ")
        ref_sym = sym if sym in ("SPY", "QQQ") else "SPY"
        ref = own if ref_sym == sym else spy_ref
        atr = feats[ref_sym]["atr14"].iloc[-1]
        hist = pd.Series(ledger.iv_history(sym, day.isoformat(), root), dtype=float)
        out[sym] = greektags.tags_for(own, day, hist, ref, None if pd.isna(atr) else float(atr))
        archive.append({"date": day.isoformat(), "symbol": sym, "atm_iv": out[sym]["atm_iv"]})
    greektags.add_skew_rank(out)
    ledger.archive_iv(archive, root)
    return out


def _risk_check(
    book: brisk.Book, feats: dict[str, pd.DataFrame], betas: dict[str, float | None]
) -> Callable[[Setup, int], list[str]]:
    added: list[brisk.Position] = []

    def check(s: Setup, shares: int) -> list[str]:
        sym, close = s.row["symbol"], float(s.row["close"])
        stop = close - RULES["stop_atr"] * float(s.row["atr14"])
        pos = brisk.tpc_position(sym, shares, close, stop, close, betas.get(sym))
        now_book = brisk.Book(book.positions + tuple(added), book.equity, book.peak, book.day_pnl)
        why = brisk.breaches(now_book, pos)
        if not why:
            added.append(pos)
        return why

    return check


def scan(
    now: datetime,
    broker: PaperBroker,
    root: Path = ledger.ROOT,
    *,
    vps_root: Path = vledger.ROOT,
    combined: Path = bstate.COMBINED,
    get: GetText = http_text,
    fetch: FetchChain | None = None,
    feats: dict[str, pd.DataFrame] | None = None,
) -> dict[str, Any]:
    """Grade every symbol for the last completed session; plan A entries for the next open."""

    day = data.scan_day(now)
    ds = day.isoformat()
    notes = [n for n in [ledger.freeze_run(root)] if n]
    feats = feats if feats is not None else load_features(broker, now, day)
    filled = ledger.write_outcomes(
        [
            o
            for r in ledger.setups(root)
            if r["setup_id"] not in {x["setup_id"] for x in ledger.read_csv(root / "outcomes.csv")}
            and r["symbol"] in feats
            and (o := outcome(r, feats[r["symbol"]])) is not None
        ],
        root,
    )
    existing = ledger.setups_on(ds, root)
    if existing:
        return _summary(day, existing, notes + ["already scanned: rows unchanged"], None, filled)
    if "SPY" not in feats or feats["SPY"]["date"].iloc[-1] != ds:
        notes.append(f"no final SPY bar for {ds}: nothing graded")
        ledger.log_decision(
            {
                "ts": _stamp(now),
                "mode": _mode(broker),
                "command": "scan",
                "action": "skip",
                "reason": notes[-1],
            },
            root,
        )
        return _summary(day, [], notes, None, filled)
    reg, reg_notes = data.regime(day, feats["SPY"], get)
    notes += reg_notes
    tags = greek_tags(fetch, feats, day, root)
    found = scan_day(feats, day, reg, tags)
    for s in found:
        for k in greektags.TAG_COLS:
            s.row.setdefault(k, greektags.NA)
    betas = betas_of(feats)
    prices = last_prices(feats)
    book = bstate.current_book(root, vps_root, prices, betas, prices["SPY"], combined)
    vps_on, mult = brisk.regime_switch(reg.iv_stress, reg.gex_neg)
    block = brisk.session_block(book)
    state = BookState(
        tuple(r["symbol"] for r in ledger.latest_by_trade(root).values() if r["event"] != "close"),
        RULES["equity"] + ledger.realized_pnl(root),
        max(RULES["equity"], RULES["equity"] + ledger.realized_pnl(root)),
        _last_sleeve_day_pnl(root),
    )
    select_trades(found, state, _risk_check(book, feats, betas), mult)
    if block:
        for s in found:
            if s.taken:
                s.taken, s.skip_reason = 0, f"combined: {block}"
    rows = []
    for s in found:
        rows.append(
            {
                **s.row,
                "taken": s.taken,
                "skip_reason": s.skip_reason,
                "shares": s.extra.get("shares", ""),
                "size_mult": s.extra.get("size_mult", ""),
            }
        )
        if s.taken:
            ledger.log_decision(
                {
                    "ts": _stamp(now),
                    "mode": _mode(broker),
                    "command": "scan",
                    "action": "plan_entry",
                    "symbol": s.row["symbol"],
                    "reason": f"A {s.score}/6, {s.extra['shares']} sh at the next open "
                    f"(size x{s.extra['size_mult']})",
                },
                root,
            )
    ledger.append_new(root / "setups.csv", ledger.SETUP_COLS, rows, "setup_id")
    regime_note = f"VPS-1 entries {'ON' if vps_on else 'OFF'}, TPC-1 size x{mult}"
    return _summary(day, rows, notes, (reg, regime_note), filled)


def _last_sleeve_day_pnl(root: Path) -> float:
    rows = ledger.read_csv(root / "daily.csv")
    return float(rows[-1]["day_pnl"]) if rows else 0.0


def _summary(
    day: date,
    rows: list[dict[str, Any]],
    notes: list[str],
    regime: tuple[Regime, str] | None,
    outcomes_filled: int,
) -> dict[str, Any]:
    def view(r: dict[str, Any]) -> str:
        tail = "TAKE" if str(r.get("taken")) == "1" else r.get("skip_reason", "")
        return f"{r['symbol']} {r['grade']} {r['score']}/6 rsi2={r['rsi2']} -> {tail}"

    out: dict[str, Any] = {"scan_day": day.isoformat(), "rules": ledger.RULES_VERSION}
    if regime is not None:
        reg, note = regime
        out["regime"] = {
            "vix": reg.vix,
            "vix_median": reg.vix_median,
            "vix_pct": reg.vix_pct,
            "vix_ratio": reg.vix_ratio,
            "vrp": reg.vrp,
            "gex": reg.gex,
            "iv_stress": reg.iv_stress,
            "gex_neg": reg.gex_neg,
            "switch": note,
        }
    counts = {g: sum(1 for r in rows if r["grade"] == g) for g in ("A", "B", "N")}
    out["counts"] = counts
    out["setups"] = [view(r) for r in rows if r["grade"] in ("A", "B")]
    out["near_miss"] = [r["symbol"] for r in rows if r["grade"] == "N"]
    out["planned_entries"] = [
        f"{r['symbol']} {r['shares']} sh" for r in rows if str(r.get("taken")) == "1"
    ]
    out["outcomes_filled"] = outcomes_filled
    out["notes"] = notes
    return out


def entry_order(symbol: str, shares: int, client_id: str, side: str = "buy") -> dict[str, Any]:
    return {
        "symbol": symbol,
        "qty": str(shares),
        "side": side,
        "type": "market",
        "time_in_force": "opg",
        "client_order_id": client_id,
    }


def exit_oco(symbol: str, shares: int, stop: float, target: float, client_id: str) -> dict:
    return {
        "symbol": symbol,
        "qty": str(shares),
        "side": "sell",
        "type": "limit",
        "time_in_force": "gtc",
        "order_class": "oco",
        "take_profit": {"limit_price": f"{target:.2f}"},
        "stop_loss": {"stop_price": f"{stop:.2f}"},
        "client_order_id": client_id,
    }


def opg_window_open(now: datetime) -> bool:
    """Market-on-open orders are accepted 04:00 to before 09:28 ET on a trading day. Outside that,
    Alpaca rejects them or (after 19:00) queues them for the NEXT open, a stale entry."""

    local = now.astimezone(NY)
    start, end = OPG_WINDOW
    return is_trading_day(local.date().isoformat()) and start <= local.time() < end


def enter(
    now: datetime,
    broker: PaperBroker,
    root: Path = ledger.ROOT,
    *,
    combined: Path = bstate.COMBINED,
) -> list[dict[str, Any]]:
    """09:25 ET: market-on-open buys for the last scan's taken A setups; opg sells for exits
    flagged at the prior close (close > SMA5)."""

    local = now.astimezone(NY)
    today = local.date()
    stamp, mode = _stamp(now), _mode(broker)
    if not opg_window_open(now):
        row = {
            "ts": stamp,
            "mode": mode,
            "command": "enter",
            "action": "skip",
            "reason": "outside the opg order window (04:00-09:28 ET on a trading day): "
            f"{local:%a %Y-%m-%d %H:%M} ET; skipped, nothing sent",
        }
        ledger.log_decision(row, root)
        return [row]
    out: list[dict[str, Any]] = []
    for r in [p for p in ledger.open_positions(root) if p["event"] == "exit_pending"]:
        order = entry_order(r["symbol"], int(float(r["shares"])), f"{r['trade_id']}-S", "sell")
        out.append(_send(broker, root, stamp, "exit_sma5", r["symbol"], order, r))
    prior = [s for s in ledger.setups(root) if s["date"] < today.isoformat()]
    if not prior or not is_trading_day(today.isoformat()):
        return out or [{"ts": stamp, "action": "none", "reason": "no trading day or no scan"}]
    last = max(s["date"] for s in prior)
    block = ledger.freeze_run(root) or brisk.session_block(_history_book(combined))
    have = {t["setup_id"] for t in ledger.trades(root)}
    for s in ledger.setups_on(last, root):
        if s["taken"] != "1" or s["setup_id"] in have:
            continue
        tid = ledger.trade_id(today, s["symbol"])
        order = entry_order(s["symbol"], int(float(s["shares"])), tid)
        if block:
            row = {
                "ts": stamp,
                "mode": mode,
                "command": "enter",
                "action": "skip",
                "symbol": s["symbol"],
                "reason": block,
                "order": order,
            }
            ledger.log_decision(row, root)
            out.append(row)
            continue
        out.append(_send(broker, root, stamp, "entry", s["symbol"], order, s))
    return out


def _history_book(combined: Path) -> brisk.Book:
    h = bstate.history(combined)
    if not h:
        return brisk.Book()
    eq = [float(x["equity"]) for x in h]
    return brisk.Book((), eq[-1], max([brisk.BOOK["equity"], *eq]), float(h[-1]["day_pnl"]))


def _send(
    broker: PaperBroker,
    root: Path,
    stamp: str,
    kind: str,
    symbol: str,
    order: dict[str, Any],
    src: dict[str, str],
) -> dict[str, Any]:
    row = {
        "ts": stamp,
        "mode": _mode(broker),
        "command": "enter",
        "action": f"would_{kind}" if broker.dry_run else kind,
        "symbol": symbol,
        "reason": "dry run: order not sent" if broker.dry_run else "sent",
        "order": order,
    }
    if broker.dry_run:
        ledger.log_decision(row, root)
        return row
    if kind == "exit_sma5" and src.get("order_id"):
        broker.cancel_order(src["order_id"])
    placed = broker.submit_order(order)
    ledger.log_decision(row, root)
    if kind == "entry":
        ledger.log_trade(
            {
                "trade_id": order["client_order_id"],
                "setup_id": src["setup_id"],
                "event": "submitted",
                "mode": "paper",
                "order_id": placed.get("id", ""),
                "symbol": symbol,
                "shares": order["qty"],
                "entry_ts": stamp,
                "stop": "",
                "target": "",
            },
            root,
        )
    else:
        ledger.log_trade({**src, "event": "exit_sent", "order_id": placed.get("id", "")}, root)
    return {**row, "order_id": placed.get("id", "")}


def sessions_held(entry_day: str, today: date) -> int:
    days = pd.bdate_range(entry_day, today.isoformat())
    return sum(1 for d in days if is_trading_day(d.date().isoformat()))


def manage(
    now: datetime,
    broker: PaperBroker,
    root: Path = ledger.ROOT,
    *,
    sleep: Sleep = time.sleep,
    sma5_of: Callable[[str, float], float | None] | None = None,
) -> list[dict[str, Any]]:
    """Fills -> OCO stop/target; OCO fills -> close; 15:55 checks: 7-session time stop (market
    sell now) and close > SMA5 (exit at the next open). Nothing is sent in dry run."""

    local = now.astimezone(NY)
    stamp = _stamp(now)
    out: list[dict[str, Any]] = []
    latest = ledger.latest_by_trade(root)
    if not latest:
        return [{"ts": stamp, "action": "none", "reason": "no TPC-1 paper trades"}]
    if broker.dry_run:
        return [{"ts": stamp, "action": "none", "reason": "dry run: no order reads or sends"}]
    late = (local.hour, local.minute) >= LATE_MANAGE
    for tid, r in latest.items():
        if r["event"] == "submitted":
            out.append(_on_entry_fill(broker, root, stamp, r))
        elif r["event"] in ("open", "exit_pending", "exit_sent"):
            st = broker.get_order(r["order_id"]) if r["order_id"] else {}
            if st.get("status") == "filled":
                out.append(_close(root, stamp, r, st, _exit_reason(st, r)))
                continue
            if r["event"] != "open" or not late:
                continue
            held = sessions_held(ny_date(r["entry_ts"]), local.date())
            price = broker.latest_price(r["symbol"])
            if held >= RULES["time_stop"]:
                broker.cancel_order(r["order_id"])
                sell = entry_order(r["symbol"], int(float(r["shares"])), f"{tid}-T", "sell")
                sell["time_in_force"] = "day"
                placed = broker.submit_order(sell)
                done = _await_fill(broker, str(placed["id"]), sleep)
                out.append(_close(root, stamp, r, done, "time") if done else {"loud": tid})
            elif sma5_of is not None:
                sma5 = sma5_of(r["symbol"], price)
                if sma5 is not None and price > sma5:
                    ledger.log_trade({**r, "event": "exit_pending"}, root)
                    out.append({"trade_id": tid, "action": "exit_pending", "reason": "close>SMA5"})
    return out


def _exit_reason(state: dict[str, Any], r: dict[str, str]) -> str:
    if r["event"] == "exit_sent":
        return "sma5"
    px = float(state.get("filled_avg_price") or 0.0)
    return "target" if px >= float(r["target"] or 0.0) else "stop"


def _await_fill(broker: PaperBroker, oid: str, sleep: Sleep) -> dict[str, Any] | None:
    for _ in range(FILL_READS):
        st = broker.get_order(oid)
        if st.get("status") == "filled":
            return st
        sleep(FILL_WAIT_S)
    return None


def _on_entry_fill(
    broker: PaperBroker, root: Path, stamp: str, r: dict[str, str]
) -> dict[str, Any]:
    st = broker.get_order(r["order_id"])
    status = st.get("status")
    if status in ("canceled", "expired", "rejected"):
        ledger.log_trade(
            {**r, "event": "close", "exit_ts": stamp, "exit_reason": status, "pnl": 0}, root
        )
        return {"trade_id": r["trade_id"], "action": "void", "reason": status}
    if status != "filled":
        return {"trade_id": r["trade_id"], "action": "waiting", "reason": str(status)}
    setup = next(s for s in ledger.setups(root) if s["setup_id"] == r["setup_id"])
    px = float(st["filled_avg_price"])
    risk = RULES["stop_atr"] * float(setup["atr14"])
    stop, target = round(px - risk, 2), round(px + RULES["target_r"] * risk, 2)
    oco = exit_oco(r["symbol"], int(float(r["shares"])), stop, target, f"{r['trade_id']}-X")
    placed = broker.submit_order(oco)
    ledger.log_trade(
        {
            **r,
            "event": "open",
            "order_id": placed.get("id", ""),
            "entry_ts": st.get("filled_at") or stamp,
            "entry_px": px,
            "stop": stop,
            "target": target,
        },
        root,
    )
    return {"trade_id": r["trade_id"], "action": "opened", "entry_px": px, "oco": oco}


def _close(
    root: Path, stamp: str, r: dict[str, str], st: dict[str, Any], reason: str
) -> dict[str, Any]:
    px = float(st["filled_avg_price"])
    entry, n = float(r["entry_px"]), float(r["shares"])
    risk_ps = entry - float(r["stop"])
    cost = 2 * cost_bp(r["symbol"]) / 1e4 * entry
    pnl = (px - entry) * n
    ledger.log_trade(
        {
            **r,
            "event": "close",
            "exit_ts": st.get("filled_at") or stamp,
            "exit_px": px,
            "exit_reason": reason,
            "R_net": round((px - entry - cost) / risk_ps, 4) if risk_ps > 0 else "",
            "pnl": round(pnl, 2),
        },
        root,
    )
    return {"trade_id": r["trade_id"], "action": "closed", "reason": reason, "pnl": round(pnl, 2)}

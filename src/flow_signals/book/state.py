"""Current combined book from the two sleeve ledgers plus ledgers/combined/daily.csv."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

from flow_signals.book.risk import (
    BOOK,
    Book,
    Position,
    breaches,
    regime_switch,
    tpc_position,
    vps_delta_breach,
    vps_position,
)
from flow_signals.tpc1 import ledger as tledger
from flow_signals.tpc1.scan import Regime
from flow_signals.vps1 import ledger as vledger
from flow_signals.vps1.rules import RULES as VRULES

COMBINED = Path("ledgers/combined")
DAILY_COLS = (
    "date",
    "equity",
    "peak",
    "day_pnl",
    "dd",
    "open_risk",
    "beta_delta",
    "gap_loss",
    "tpc_realized",
    "tpc_open_pnl",
    "vps_realized",
    "vps_open_pnl",
    "limits_hit",
)


def tpc_positions(
    root: Path, prices: dict[str, float], betas: dict[str, float | None]
) -> list[Position]:
    out = []
    for r in tledger.open_positions(root):
        sym = r["symbol"]
        entry, stop, n = float(r["entry_px"]), float(r["stop"]), float(r["shares"])
        out.append(tpc_position(sym, n, entry, stop, prices.get(sym, entry), betas.get(sym)))
    return out


def tpc_open_pnl(root: Path, prices: dict[str, float]) -> float:
    return sum(
        (prices.get(r["symbol"], float(r["entry_px"])) - float(r["entry_px"])) * float(r["shares"])
        for r in tledger.open_positions(root)
    )


def vps_positions(root: Path, spy: float) -> list[Position]:
    out = []
    for r in vledger.open_trades(root):
        max_loss = (VRULES["width"] - float(r["credit"])) * 100 * int(r["qty"])
        out.append(vps_position(max_loss, vledger.entry_greeks(r).delta_shares, spy))
    return out


def history(combined: Path = COMBINED) -> list[dict[str, str]]:
    return vledger.read_csv(combined / "daily.csv")


def current_book(
    tpc_root: Path,
    vps_root: Path,
    prices: dict[str, float],
    betas: dict[str, float | None],
    spy: float,
    combined: Path = COMBINED,
) -> Book:
    rows = history(combined)
    equity = float(rows[-1]["equity"]) if rows else BOOK["equity"]
    peak = max([BOOK["equity"], *(float(r["equity"]) for r in rows)])
    day_pnl = float(rows[-1]["day_pnl"]) if rows else 0.0
    positions = tpc_positions(tpc_root, prices, betas) + vps_positions(vps_root, spy)
    return Book(tuple(positions), equity, peak, day_pnl)


def vps_check(
    tpc_root: Path, vps_root: Path, combined: Path = COMBINED
) -> Callable[[dict[str, Any]], list[str]]:
    """risk_check for vps1.runner.entry: combined caps, the joint regime switch and the VPS-1
    delta cap including TPC-1 index ETFs (open TPC-1 positions valued at entry, beta 1)."""

    def check(info: dict[str, Any]) -> list[str]:
        m, spread, greeks = info["market"], info["spread"], info["greeks"]
        spy = m.spot or 0.0
        if not spy or greeks is None:
            return ["combined book: no SPY price or position greeks"]
        reg = Regime(m.vix, None, m.vix_pct, m.vix3m, m.rv20, m.gex)
        out = []
        vps_on, _ = regime_switch(reg.iv_stress, reg.gex_neg)
        if not vps_on:
            out.append("joint regime switch: iv_stress or gex_neg (or unknown) -> VPS-1 off")
        book = current_book(tpc_root, vps_root, {}, {}, spy, combined)
        max_loss = (VRULES["width"] - spread.credit_mid) * 100 * VRULES["qty"]
        new = vps_position(max_loss, greeks.delta_shares, spy)
        out += breaches(book, new)
        delta = vps_delta_breach(book, new, spy)
        return out + ([delta] if delta else [])

    return check

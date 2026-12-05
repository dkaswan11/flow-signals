"""One combined daily report (~18:30 ET) for the paper book: TPC-1 and VPS-1 sleeves.

Format follows the v1.1 note. Writes reports/combined/YYYY-MM-DD.txt (+ latest.txt) and one
ledgers/combined/daily.csv row per date (a rerun the same day keeps the first row).
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any

import pandas as pd

from flow_signals.book import risk as brisk
from flow_signals.book import state as bstate
from flow_signals.tpc1 import ledger as tledger
from flow_signals.tpc1.calendar import events_on, next_sessions
from flow_signals.tpc1.rules import RULES_VERSION as TPC_RULES
from flow_signals.tpc1.scan import Regime
from flow_signals.vps1 import ledger as vledger
from flow_signals.vps1 import runner as vrunner
from flow_signals.vps1.broker import PaperBroker
from flow_signals.vps1.gates import V11, Market, opex_day
from flow_signals.vps1.rules import NY

PILOT_DAYS = 60
MIN_N = 30


def _f(x: float | None, fmt: str) -> str:
    return "NA" if x is None else format(x, fmt)


def regime_line(reg: Regime | None, day: Any) -> str:
    if reg is None:
        return "Regime: market data unavailable -> VPS OFF, TPC half size (fail closed)"
    vps_on, mult = brisk.regime_switch(reg.iv_stress, reg.gex_neg)
    off = vps_regime_fails(reg)
    pct = None if reg.vix_pct is None else reg.vix_pct * 100
    gex = "NA" if reg.gex is None else ("+" if reg.gex > 0 else "-")
    opex = opex_day(day.year, day.month)
    wk = "yes" if 0 <= (opex - day).days <= 4 else "no"
    return (
        f"Regime: VIX {_f(reg.vix, '.1f')} (pct {_f(pct, '.0f')}) | VIX/VIX3M "
        f"{_f(reg.vix_ratio, '.2f')} | VRP {_f(reg.vrp, '+.1f')} | GEX {gex} | OPEX wk {wk} -> "
        f"VPS {'ON' if vps_on and not off else 'OFF'}"
        + (f" ({', '.join(off)})" if off else "")
        + f", TPC {'full' if mult == 1.0 else 'half'} size"
    )


def vps_regime_fails(reg: Regime) -> list[str]:
    """VPS-1 v1.1 regime gates that fail on this regime (missing values fail closed)."""

    checks = (
        ("VIX pct", reg.vix_pct, lambda x: x <= V11["vix_pct_max"]),
        ("VRP", reg.vrp, lambda x: x >= V11["vrp_min"]),
        ("VIX/VIX3M", reg.vix_ratio, lambda x: x < V11["vix_ratio_max"]),
        ("GEX", reg.gex, lambda x: x >= V11["gex_min"]),
    )
    return [name for name, x, ok in checks if x is None or not ok(x)]


def tpc_line(day: str, root: Path, prices: dict[str, float]) -> str:
    rows = tledger.setups_on(day, root)
    if not rows:
        return f"TPC-1: no scan rows for {day}"
    a = [r for r in rows if r["grade"] == "A"]
    taken = [f"{r['symbol']} {r['score']}/6" for r in a if r["taken"] == "1"]
    opened = []
    for p in tledger.open_positions(root):
        entry, stop = float(p["entry_px"]), float(p["stop"])
        px = prices.get(p["symbol"], entry)
        opened.append(f"{p['symbol']} {(px - entry) / (entry - stop):+.1f}R")
    skips = sorted({r["skip_reason"] for r in a if r["taken"] != "1" and r["skip_reason"]})
    a_txt = f"A {len(a)}" + (f" (taken {', '.join(taken)})" if taken else "")
    if skips:
        a_txt += f" (skipped: {'; '.join(skips)})"
    return (
        f"TPC-1: {a_txt} | B {sum(r['grade'] == 'B' for r in rows)} | near "
        f"{sum(r['grade'] == 'N' for r in rows)} | open {len(opened)}"
        + (f" ({', '.join(opened)})" if opened else "")
    )


def learning_line(root: Path) -> str:
    out = pd.DataFrame(tledger.read_csv(root / "outcomes.csv"))
    if out.empty:
        return "Learning: no completed outcomes yet (n=0) -- no conclusions"
    out["r"] = pd.to_numeric(out["sim_R_net"], errors="coerce")
    parts = []
    for g in ("A", "B"):
        s = out.loc[out["grade"] == g, "r"].dropna()
        parts.append(f"{g} {s.mean():+.2f}R (n={len(s)})" if len(s) else f"{g} n=0")
    small = min((out["grade"] == g).sum() for g in ("A", "B")) < MIN_N
    return f"Learning: {' vs '.join(parts)}" + (" -- n<30, no conclusions" if small else "")


def watch_line(day: Any) -> str:
    nxt = next_sessions(day, 5)
    ev = events_on(nxt)
    return f"Watch (next 5 sessions): {', '.join(ev) if ev else 'no FOMC/CPI/NFP'}"


def build(
    now: datetime,
    broker: PaperBroker | None,
    reg: Regime | None,
    market: Market | None,
    prices: dict[str, float],
    betas: dict[str, float | None],
    *,
    tpc_root: Path = tledger.ROOT,
    vps_root: Path = vledger.ROOT,
    combined: Path = bstate.COMBINED,
    reports: Path = Path("reports/combined"),
    scan_day: str | None = None,
) -> str:
    local = now.astimezone(NY)
    day = local.date()
    mode = "DRY RUN (no orders)" if broker is None or broker.dry_run else "PAPER"
    spy = prices.get("SPY") or (market.spot if market and market.spot else 0.0)
    vps_body, vps_tot = vrunner.sleeve_lines(now, broker, vps_root, market)
    tpc_real = tledger.realized_pnl(tpc_root)
    tpc_open = bstate.tpc_open_pnl(tpc_root, prices)
    equity = brisk.BOOK["equity"] + tpc_real + tpc_open + vps_tot["realized"] + vps_tot["open_pnl"]
    hist = [r for r in bstate.history(combined) if r["date"] < day.isoformat()]
    prev = float(hist[-1]["equity"]) if hist else brisk.BOOK["equity"]
    peak = max([brisk.BOOK["equity"], equity, *(float(r["equity"]) for r in hist)])
    book = bstate.current_book(tpc_root, vps_root, prices, betas, spy or 1.0, combined)
    t = book.totals()
    dd = equity / peak - 1.0
    frozen = all((r / "run.json").exists() for r in (tpc_root, vps_root))
    limits = brisk.session_block(brisk.Book((), equity, peak, equity - prev)) or "none"
    n_day = len({r["date"] for r in hist}) + 1
    lines = [
        f"PAPER BOOK day {n_day}/{PILOT_DAYS} ({local:%a %b %d}) | rules {TPC_RULES}, "
        f"{vledger.RULES_VERSION} ({'frozen' if frozen else 'not yet frozen'}) | {mode}",
        f"Equity ${equity:,.0f} ({equity / prev - 1:+.1%}) | DD {dd:+.1%} | open risk "
        f"${t['open_risk']:,.0f}/500 | beta-delta ${t['beta_delta'] / 1000:,.1f}k/10k | -5% gap "
        f"test -${t['gap_loss']:,.0f}/600 | limits: {limits}",
        regime_line(reg, day),
        tpc_line(scan_day or day.isoformat(), tpc_root, prices),
        *vps_body,
        learning_line(tpc_root),
        watch_line(day),
    ]
    tledger.append_new(
        combined / "daily.csv",
        bstate.DAILY_COLS,
        [
            {
                "date": day.isoformat(),
                "equity": round(equity, 2),
                "peak": round(peak, 2),
                "day_pnl": round(equity - prev, 2),
                "dd": round(dd, 5),
                "open_risk": round(t["open_risk"], 2),
                "beta_delta": round(t["beta_delta"], 2),
                "gap_loss": round(t["gap_loss"], 2),
                "tpc_realized": round(tpc_real, 2),
                "tpc_open_pnl": round(tpc_open, 2),
                "vps_realized": round(vps_tot["realized"], 2),
                "vps_open_pnl": round(vps_tot["open_pnl"], 2),
                "limits_hit": limits,
            }
        ],
        "date",
    )
    _sleeve_daily(tpc_root, day.isoformat(), scan_day or day.isoformat(), tpc_real + tpc_open)
    text = "\n".join(lines) + "\n"
    vrunner.write_report(reports, day, text)
    return text


def _sleeve_daily(root: Path, day: str, scanned: str, pnl: float) -> None:
    rows = tledger.setups_on(scanned, root)
    hist = [r for r in tledger.read_csv(root / "daily.csv") if r["date"] < day]
    equity = tledger.RULES["equity"] + pnl
    prev = float(hist[-1]["equity"]) if hist else tledger.RULES["equity"]
    peak = max([tledger.RULES["equity"], equity, *(float(r["equity"]) for r in hist)])
    tledger.write_daily(
        {
            "date": day,
            "equity": round(equity, 2),
            "open_positions": len(tledger.open_positions(root)),
            "new_A": sum(r["grade"] == "A" for r in rows),
            "new_B": sum(r["grade"] == "B" for r in rows),
            "new_N": sum(r["grade"] == "N" for r in rows),
            "day_pnl": round(equity - prev, 2),
            "dd": round(equity / peak - 1.0, 5),
            "limits_hit": "",
        },
        root,
    )

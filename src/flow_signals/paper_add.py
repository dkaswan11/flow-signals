"""Forward paper ledger for Axum ADD v4.0 (preregister_add.FORWARD, docs/ADR.md).

Paper only: a local CSV, no broker, no orders, no keys. For each finished UTC day and each
symbol it logs that day's `add_v4_tv` signals with their paper fills, as the backtest would
have taken them: next-open entry, the script's stop and 2R target, stop first, time exit at
the session end. Costs are the lowcost venue's. A day with no signal still gets one row
(side 0), so the record shows the rule was run every day.

Pure logic here; scripts/paper_add.py does the downloads. Differences from the backtest,
both documented in docs/ADR.md:
- The script's internal trade state is rebuilt by running the previous UTC day first, so a
  trade the script still holds from two days back is not seen. This is rare: a trade that
  survives a whole session is unusual.
- A trade still open at the day's last bar exits at that bar's close. The backtest uses the
  next bar's open, the first bar of the next day, which is within a tick.
"""

from __future__ import annotations

import io
import os
import zipfile
from collections.abc import Callable, Iterable
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from flow_signals.preregister_add import ADD, COSTS, FORWARD, TICK, VARIANTS
from flow_signals.signals import add
from flow_signals.signals.adr import in_session, utc_day
from flow_signals.studies import adr_trades as at

LEDGER = Path("data/paper/add_ledger.csv")
START_DAY = date(2026, 12, 1)  # the first UTC day after the 2026-12-01 freeze
CATCH_UP_DAYS = 10  # how far back a run fills missing days
COLUMNS = (
    "day",
    "symbol",
    "variant",
    "logged_at_utc",
    "primaries",
    "secondaries",
    "sweeps",
    "signals",
    "signal_ts",
    "side",
    "band",
    "entry_ts",
    "entry_px",
    "stop",
    "target",
    "exit_ts",
    "exit_px",
    "reason",
    "gross_bp",
    "net_bp",
)
KLINE_COLS = (
    "open_time",
    "open",
    "high",
    "low",
    "close",
    "volume",
    "close_time",
    "quote_volume",
    "count",
    "taker_buy_volume",
    "taker_buy_quote",
    "ignore",
)

Fetch = Callable[[str, date], pd.DataFrame]


def parse_kline_zip(blob: bytes) -> pd.DataFrame:
    """A data.binance.vision kline zip -> ts (epoch ms UTC), OHLCV, taker buy volume."""

    with zipfile.ZipFile(io.BytesIO(blob)) as zf:
        raw = zf.read(zf.namelist()[0])
    header = 0 if raw[:20].decode(errors="ignore").startswith("open_time") else None
    frame = pd.read_csv(io.BytesIO(raw), header=header, names=None if header == 0 else KLINE_COLS)
    frame.columns = list(KLINE_COLS)
    ts = pd.to_numeric(frame["open_time"]).astype("int64")
    if len(ts) and int(ts.iloc[0]) > 10**14:  # microseconds
        ts = ts // 1000
    out = pd.DataFrame({"ts": ts})
    for col in ("open", "high", "low", "close", "volume", "taker_buy_volume"):
        out[col] = pd.to_numeric(frame[col], errors="coerce").astype("float64")
    return out.dropna().drop_duplicates("ts").sort_values("ts").reset_index(drop=True)


def _arrays(frame: pd.DataFrame) -> tuple[np.ndarray, ...]:
    ts = frame["ts"].to_numpy(dtype="int64")
    cols = ("open", "high", "low", "close", "volume")
    return (ts, *(frame[k].to_numpy(dtype=float) for k in cols))


def _signals(frame: pd.DataFrame, tick: float, carry: add.Carry | None) -> add.AddOutput:
    ts, o, h, lo, c, v = _arrays(frame)
    spec = VARIANTS[str(FORWARD["variant"])]
    params = {**ADD, "use_sd1": spec["use_sd1"], "use_sd2": spec["use_sd2"]}
    delta = (
        add.tv_delta(o, c, v)
        if spec["delta"] == "tv"
        else add.taker_delta(v, frame["taker_buy_volume"].to_numpy(dtype=float))
    )
    return add.compute(ts, o, h, lo, c, v, delta, tick, params, carry=carry)


def _bars_with_close_bar(frame: pd.DataFrame) -> at.Bars:
    """The day's bars plus one synthetic out-of-session bar at the last close, so a trade
    still open at the end exits at that close."""

    ts, o, h, lo, c, _ = _arrays(frame)
    ts = np.append(ts, ts[-1] + 60_000)
    o, h, lo, c = (np.append(x, c[-1]) for x in (o, h, lo, c))
    sess = np.append(in_session(ts[:-1]), False)
    return at.Bars(ts, o, h, lo, c, utc_day(ts), sess)


def day_rows(
    day: date, symbol: str, prev: pd.DataFrame | None, cur: pd.DataFrame, logged_at: str
) -> list[dict[str, Any]]:
    """The ledger rows for one UTC day of one symbol."""

    tick = float(TICK[symbol])
    carry = _signals(prev, tick, None).carry if prev is not None and len(prev) else None
    out = _signals(cur, tick, carry)
    bars = _bars_with_close_bar(cur)
    pad = lambda x, fill: np.append(x, fill)  # noqa: E731
    trades = at.simulate(
        bars,
        pad(out.signal, 0),
        pad(out.target, np.nan),
        pad(out.stop, np.nan),
        COSTS[str(FORWARD["cost"])],
    )
    base = {
        "day": day.isoformat(),
        "symbol": symbol,
        "variant": str(FORWARD["variant"]),
        "logged_at_utc": logged_at,
        "primaries": out.n_primary,
        "secondaries": out.n_secondary,
        "sweeps": out.n_sweeps,
        "signals": int((out.signal != 0).sum()),
    }
    if not trades:
        return [{**base, "side": 0}]
    return [
        {
            **base,
            "signal_ts": _iso(bars.ts[t["signal_bar"]]),
            "side": t["side"],
            "band": int(out.band[t["signal_bar"]]),
            "entry_ts": _iso(t["entry_ts"]),
            "entry_px": round(t["entry_px"], 8),
            "stop": round(t["stop"], 8),
            "target": round(t["target"], 8),
            "exit_ts": _iso(t["exit_ts"]),
            "exit_px": round(t["exit_px"], 8),
            "reason": t["reason"],
            "gross_bp": round(t["gross_ret"] * 1e4, 3),
            "net_bp": round(t["net_ret"] * 1e4, 3),
        }
        for t in trades
    ]


def _iso(ms: int) -> str:
    return pd.Timestamp(int(ms), unit="ms", tz="UTC").isoformat()


def due_days(today_utc: date, start: date = START_DAY, back: int = CATCH_UP_DAYS) -> list[date]:
    """Finished UTC days to consider: yesterday and up to `back` days before, from `start`."""

    first = max(start, today_utc - timedelta(days=back))
    n = (today_utc - first).days
    return [first + timedelta(days=k) for k in range(n)]


def load_ledger(path: Path = LEDGER) -> pd.DataFrame:
    if path.exists():
        return pd.read_csv(path, dtype={"day": str, "symbol": str})
    return pd.DataFrame(columns=list(COLUMNS))


def save_ledger(ledger: pd.DataFrame, path: Path = LEDGER) -> None:
    """Write a temp file, then replace, so a crash never truncates the forward record."""

    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".csv.tmp")
    ledger.reindex(columns=list(COLUMNS)).to_csv(tmp, index=False)
    os.replace(tmp, path)


def logged_keys(ledger: pd.DataFrame) -> set[tuple[str, str]]:
    return set(zip(ledger["day"].astype(str), ledger["symbol"].astype(str), strict=True))


def run_once(
    now_utc: datetime,
    ledger: pd.DataFrame,
    fetch: Fetch,
    symbols: Iterable[str] = tuple(FORWARD["symbols"]),
) -> tuple[pd.DataFrame, list[str]]:
    """Log every missing (day, symbol). Rows already in the ledger are never rewritten. A
    day whose file isn't published yet is skipped with a note and retried next run."""

    done = logged_keys(ledger)
    notes: list[str] = []
    new: list[dict[str, Any]] = []
    stamp = now_utc.isoformat(timespec="seconds")
    for day in due_days(now_utc.date()):
        for sym in symbols:
            if (day.isoformat(), sym) in done:
                continue
            try:
                cur = fetch(sym, day)
            except (OSError, ValueError) as exc:
                notes.append(f"DUE BUT SKIPPED {day} {sym}: {exc}")
                continue
            try:
                prev = fetch(sym, day - timedelta(days=1))
            except (OSError, ValueError) as exc:
                notes.append(f"{day} {sym}: previous day unavailable ({exc}); no carry")
                prev = None
            rows = day_rows(day, sym, prev, cur, stamp)
            new.extend(rows)
            notes.append(f"logged {day} {sym}: {sum(r['side'] != 0 for r in rows)} trade(s)")
    if not new:
        return ledger, notes or ["nothing due"]
    frame = pd.DataFrame(new, columns=list(COLUMNS))
    merged = frame if ledger.empty else pd.concat([ledger, frame], ignore_index=True)
    return merged.sort_values(["day", "symbol"], kind="stable").reset_index(drop=True), notes


def summary(ledger: pd.DataFrame) -> dict[str, Any]:
    trades = ledger[pd.to_numeric(ledger["side"], errors="coerce").fillna(0) != 0]
    net = pd.to_numeric(trades["net_bp"], errors="coerce").dropna()
    return {
        "days_logged": int(ledger[["day", "symbol"]].drop_duplicates().shape[0]),
        "trades": len(net),
        "avg_net_bp": round(float(net.mean()), 2) if len(net) else None,
        "sum_net_bp": round(float(net.sum()), 2),
    }

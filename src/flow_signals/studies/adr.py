"""ADR V7 standalone study on Binance perps (preregister_adr, docs/ADR.md).

    python -m flow_signals.studies.adr   ->  reports/adr.json

One symbol at a time to keep memory low. Each variant is simulated at the lowcost venue
(1x and 2x slippage), the US-retail venue and gross; the naive +/-2SD fade is the baseline.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from flow_signals.preregister_adr import (
    ADR,
    COSTS,
    GO,
    N_TRIALS,
    PRIMARY_VARIANT,
    SLIPPAGE_STRESS,
    SPLITS,
    SYMBOLS,
    VARIANTS,
)
from flow_signals.signals import adr
from flow_signals.studies import adr_trades as at

DATA = Path("data/processed")
ANN = float(GO["ann"])
# Session blocks for reporting, by entry time in Los Angeles (minutes after midnight).
BLOCKS = {"pt_00_0630": (0, 390), "pt_0630_1300_us_cash": (390, 780), "pt_1300_1600": (780, 960)}


def load(symbol: str, root: Path = DATA) -> pd.DataFrame:
    return pd.read_parquet(root / f"adr_{symbol.lower()}_1m.parquet")


def baseline_signals(out: adr.AdrOutput, bars: at.Bars) -> tuple[np.ndarray, ...]:
    """Naive fade: in-session close beyond +/-2SD; target +/-1SD; stop the bar's low/high."""

    c = bars.close
    long_ = bars.session & (c < out.lower2)
    short = bars.session & (c > out.upper2)
    sig = np.where(long_, 1, np.where(short, -1, 0)).astype(np.int8)
    target = np.where(long_, out.lower1, np.where(short, out.upper1, np.nan))
    stop = np.where(long_, bars.low, np.where(short, bars.high, np.nan))
    return sig, target, stop


def run_book(bars: at.Bars, sig, target, stop) -> dict[str, list[dict[str, Any]]]:  # noqa: ANN001
    books = {
        "lowcost": at.simulate(bars, sig, target, stop, COSTS["lowcost"]),
        "lowcost_2x": at.simulate(bars, sig, target, stop, COSTS["lowcost"], SLIPPAGE_STRESS),
        "us_retail": at.simulate(bars, sig, target, stop, COSTS["us_retail"]),
        "gross": at.simulate(bars, sig, target, stop, COSTS["gross"]),
    }
    return books


def slices(trades: list[dict[str, Any]], go: Mapping[str, Any] = GO) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for name, (lo, hi) in SPLITS.items():
        part = at.in_window(trades, lo, hi)
        r = at.daily_returns(part, lo, hi)
        out[name] = {**at.trade_stats(part), **at.series_stats(r, ANN, go)}
    return out


def by_year(trades: list[dict[str, Any]]) -> dict[str, Any]:
    lo, hi = SPLITS["full"]
    out = {}
    for year in range(int(lo[:4]), int(hi[:4]) + 1):
        a, b = max(f"{year}-01-01", lo), min(f"{year}-12-31", hi)
        part = at.in_window(trades, a, b)
        r = at.daily_returns(part, a, b)
        out[str(year)] = {
            "trades": len(part),
            "ret": round(float(r.sum()), 4),
            "sharpe": round(at.sharpe(r.to_numpy(), ANN), 3),
        }
    return out


def by_block(trades: list[dict[str, Any]]) -> dict[str, Any]:
    if not trades:
        return {}
    local = pd.to_datetime([t["entry_ts"] for t in trades], unit="ms", utc=True).tz_convert(
        str(ADR["session_tz"])
    )
    minute = np.asarray(local.hour * 60 + local.minute)
    out = {}
    for name, (lo, hi) in BLOCKS.items():
        part = [t for t, m in zip(trades, minute, strict=True) if lo <= m < hi]
        out[name] = at.trade_stats(part)
    return out


def by_band(trades: list[dict[str, Any]]) -> dict[str, Any]:
    return {f"sd{b}": at.trade_stats([t for t in trades if t["band"] == b]) for b in (1, 2)}


def load_year(symbol: str, year: int, root: Path = DATA) -> pd.DataFrame:
    """One calendar year (UTC). The first in-session bar of a year is 08:00 or 07:00 UTC, so
    the 50-bar percentile windows it needs are inside the same year: no warm-up is lost."""

    a = int(pd.Timestamp(f"{year}-01-01", tz="UTC").value // 10**6)
    b = int(pd.Timestamp(f"{year + 1}-01-01", tz="UTC").value // 10**6)
    path = root / f"adr_{symbol.lower()}_1m.parquet"
    return pd.read_parquet(path, filters=[("ts", ">=", a), ("ts", "<", b)])


def year_trades(frame: pd.DataFrame) -> dict[str, dict[str, list[dict[str, Any]]]]:
    ts = frame["ts"].to_numpy(dtype="int64")
    o, h, lo, c, v = (
        frame[k].to_numpy(dtype=float) for k in ("open", "high", "low", "close", "volume")
    )
    tb = frame["taker_buy_volume"].to_numpy(dtype=float)
    bars = at.Bars(ts, o, h, lo, c, adr.utc_day(ts), adr.in_session(ts))
    out: dict[str, dict[str, list[dict[str, Any]]]] = {}
    res = None
    for name, spec in VARIANTS.items():
        params = {**ADR, "use_sd1": spec["use_sd1"], "use_sd2": spec["use_sd2"]}
        delta = adr.tv_delta(o, c, v) if spec["delta"] == "tv" else adr.taker_delta(v, tb)
        res = adr.compute(ts, o, h, lo, c, v, delta, params, day=bars.day, session=bars.session)
        books = run_book(bars, res.signal, res.target, res.stop)
        for trades in books.values():
            for t in trades:
                t["band"] = int(res.band[t["signal_bar"]])
        out[name] = books
        out[name]["_counts"] = [
            {
                "signals": int((res.signal != 0).sum()),
                "primaries": res.n_primary,
                "secondaries": res.n_secondary,
            }
        ]
    assert res is not None
    books = run_book(bars, *baseline_signals(res, bars))
    for trades in books.values():
        for t in trades:
            t["band"] = 2
    out["baseline"] = books
    return out


def symbol_run(symbol: str, root: Path = DATA) -> dict[str, Any]:
    lo_s, hi_s = SPLITS["full"]
    merged: dict[str, dict[str, list[dict[str, Any]]]] = {}
    for year in range(int(lo_s[:4]), int(hi_s[:4]) + 1):
        part = year_trades(load_year(symbol, year, root))
        for name, books in part.items():
            for key, trades in books.items():
                merged.setdefault(name, {}).setdefault(key, []).extend(trades)
    result: dict[str, Any] = {"symbol": symbol, "variants": {}}
    daily: dict[str, pd.Series] = {}
    for name in (*VARIANTS, "baseline"):
        books = merged[name]
        counts = books.pop("_counts", [])
        daily[name] = at.daily_returns(at.in_window(books["lowcost"], lo_s, hi_s), lo_s, hi_s)
        entry: dict[str, Any] = {
            **{k: sum(c[k] for c in counts) for k in ("signals", "primaries", "secondaries")},
            "costs": {k: slices(t) for k, t in books.items()},
            "by_year_lowcost": by_year(books["lowcost"]),
            "by_session_block_lowcost": by_block(books["lowcost"]),
        }
        if name == "baseline":
            result["baseline_naive_fade"] = entry
        else:
            entry["by_band_lowcost"] = by_band(books["lowcost"])
            result["variants"][name] = entry
    result["_daily"] = daily
    return result


def verdicts(results: list[dict[str, Any]]) -> dict[str, Any]:
    """Trial Sharpes, DSR over N_TRIALS, and the frozen GO checks for the primary variant."""

    family = [at.per_period_sharpe(r["_daily"][v]) for r in results for v in VARIANTS]
    out: dict[str, Any] = {"n_trials": N_TRIALS, "family_per_day_sharpes": family}
    for r in results:
        sym = r["symbol"]
        for v in VARIANTS:
            r["variants"][v]["dsr_lowcost_full"] = at.dsr(r["_daily"][v], family, N_TRIALS)
            r["variants"][v]["edge_vs_baseline"] = at.edge(
                r["_daily"][v], r["_daily"]["baseline"], ANN, GO
            )
        p = r["variants"][PRIMARY_VARIANT]
        full, base = p["costs"]["lowcost"]["full"], r["baseline_naive_fade"]["costs"]
        checks = {
            "min_trades": full.get("trades", 0) >= GO["min_trades"],
            "min_sharpe": full["sharpe"] >= GO["min_sharpe"],
            "ci_excludes_zero": full["mean_ci95_bp"][0] > 0,
            "both_halves_positive": all(
                p["costs"]["lowcost"][h]["total_ret"] > 0 for h in ("half_1", "half_2")
            ),
            "min_dsr": (p["dsr_lowcost_full"] or 0.0) >= GO["min_dsr"],
            "beats_baseline": full["sharpe"] > base["lowcost"]["full"]["sharpe"],
            "positive_at_2x_slippage": p["costs"]["lowcost_2x"]["full"]["total_ret"] > 0,
        }
        out[sym] = {
            "checks": checks,
            "go": all(checks.values()),
            "us_retail_positive": p["costs"]["us_retail"]["full"]["total_ret"] > 0,
        }
    go_all = all(out[r["symbol"]]["go"] for r in results)
    retail = all(out[r["symbol"]]["us_retail_positive"] for r in results)
    out["standalone"] = "KEEP" if go_all and retail else "FAIL"
    return out


def run(root: Path = DATA) -> dict[str, Any]:
    results = [symbol_run(s, root) for s in SYMBOLS]
    verdict = verdicts(results)
    for r in results:
        r.pop("_daily")
    return {
        "study": "adr_v7",
        "prereg": "flow_signals.preregister_adr",
        "verdict": verdict,
        "results": results,
    }


def main() -> None:
    report = run()
    Path("reports").mkdir(exist_ok=True)
    Path("reports/adr.json").write_text(
        json.dumps(report, indent=1, default=float), encoding="utf-8"
    )
    print(json.dumps(report["verdict"], indent=1, default=float))


if __name__ == "__main__":
    main()

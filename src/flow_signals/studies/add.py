"""ADD v4.0 standalone study on Binance perps (preregister_add, docs/ADR.md).

    python -m flow_signals.studies.add   ->  reports/add.json

The ADR study's method and code path (studies/adr.py, studies/adr_trades.py), with the ADD
indicator and its stop/target. One symbol and one year at a time; the script's internal
trade state carries across years.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pandas as pd

from flow_signals.preregister_add import (
    ADD,
    GO,
    N_TRIALS,
    PRIMARY_VARIANT,
    SPLITS,
    SYMBOLS,
    TICK,
    VARIANTS,
)
from flow_signals.signals import add
from flow_signals.signals.adr import in_session, utc_day
from flow_signals.studies import adr_trades as at
from flow_signals.studies.adr import (
    ANN,
    DATA,
    baseline_signals,
    by_band,
    by_block,
    by_year,
    load_year,
    run_book,
    slices,
)


def year_trades(
    frame: pd.DataFrame, tick: float, carry: dict[str, add.Carry]
) -> dict[str, dict[str, list[dict[str, Any]]]]:
    ts = frame["ts"].to_numpy(dtype="int64")
    o, h, lo, c, v = (
        frame[k].to_numpy(dtype=float) for k in ("open", "high", "low", "close", "volume")
    )
    tb = frame["taker_buy_volume"].to_numpy(dtype=float)
    bars = at.Bars(ts, o, h, lo, c, utc_day(ts), in_session(ts))
    out: dict[str, dict[str, list[dict[str, Any]]]] = {}
    res = None
    for name, spec in VARIANTS.items():
        params = {**ADD, "use_sd1": spec["use_sd1"], "use_sd2": spec["use_sd2"]}
        delta = add.tv_delta(o, c, v) if spec["delta"] == "tv" else add.taker_delta(v, tb)
        res = add.compute(
            ts,
            o,
            h,
            lo,
            c,
            v,
            delta,
            tick,
            params,
            day=bars.day,
            session=bars.session,
            carry=carry.get(name),
        )
        carry[name] = res.carry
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
                "sweeps": res.n_sweeps,
            }
        ]
    assert res is not None
    books = run_book(bars, *baseline_signals(res, bars))  # type: ignore[arg-type]
    for trades in books.values():
        for t in trades:
            t["band"] = 2
    out["baseline"] = books
    return out


def symbol_run(symbol: str, root: Path = DATA) -> dict[str, Any]:
    lo_s, hi_s = SPLITS["full"]
    merged: dict[str, dict[str, list[dict[str, Any]]]] = {}
    carry: dict[str, add.Carry] = {}
    for year in range(int(lo_s[:4]), int(hi_s[:4]) + 1):
        part = year_trades(load_year(symbol, year, root), TICK[symbol], carry)
        for name, books in part.items():
            for key, trades in books.items():
                merged.setdefault(name, {}).setdefault(key, []).extend(trades)
    result: dict[str, Any] = {"symbol": symbol, "variants": {}}
    daily: dict[str, pd.Series] = {}
    keys = ("signals", "primaries", "secondaries", "sweeps")
    for name in (*VARIANTS, "baseline"):
        books = merged[name]
        counts = books.pop("_counts", [])
        daily[name] = at.daily_returns(at.in_window(books["lowcost"], lo_s, hi_s), lo_s, hi_s)
        entry: dict[str, Any] = {
            **({k: sum(c[k] for c in counts) for k in keys} if counts else {}),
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
    """Trial Sharpes, DSR over N_TRIALS and the frozen GO checks (as for ADR)."""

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
        "study": "add_v4",
        "prereg": "flow_signals.preregister_add",
        "verdict": verdict,
        "results": results,
    }


def main() -> None:
    report = run()
    Path("reports").mkdir(exist_ok=True)
    Path("reports/add.json").write_text(
        json.dumps(report, indent=1, default=float), encoding="utf-8"
    )
    print(json.dumps(report["verdict"], indent=1, default=float))


if __name__ == "__main__":
    main()

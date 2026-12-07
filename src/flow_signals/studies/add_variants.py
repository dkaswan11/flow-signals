"""ADD improvement round: 8 frozen variants, walk-forward pick, holdout once.

    python -m flow_signals.studies.add_variants   ->  reports/add_variants.json

preregister_add_variants has the rules. Plain ADD v4.0 (add_v4_tv) is recomputed here as
the reference (it is not a trial; it was scored in studies/add.py).
"""

from __future__ import annotations

import hashlib
import io
import json
import time
import urllib.request
import zipfile
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from flow_signals.features import srhtf
from flow_signals.preregister_add import ADD, COSTS, SLIPPAGE_STRESS, SYMBOLS, TICK
from flow_signals.preregister_add_variants import (
    BAR_MINUTES,
    FUNDING,
    FUNDING_SOURCE,
    GO,
    MAKER,
    MIN_STOP,
    N_TRIALS,
    SPLITS,
    VARIANTS,
    WALK_FORWARD,
)
from flow_signals.signals import add
from flow_signals.signals.adr import in_session, utc_day
from flow_signals.studies import add_variant_engine as eng
from flow_signals.studies import adr_trades as at

DATA = Path("data/processed")
RAW_FUNDING = Path("data/raw/funding")
ANN = 365.0
FULL = (SPLITS["pre_holdout"][0], SPLITS["holdout"][1])
Trades = list[dict[str, Any]]


# ---------------------------------------------------------------- data


def load_symbol(symbol: str, root: Path = DATA) -> dict[str, np.ndarray]:
    cols = ["ts", "open", "high", "low", "close", "volume"]
    f = pd.read_parquet(root / f"adr_{symbol.lower()}_1m.parquet", columns=cols)
    out = {k: f[k].to_numpy(dtype="int64" if k == "ts" else float) for k in cols}
    out["delta"] = add.tv_delta(out["open"], out["close"], out["volume"])
    return out


def _get(url: str) -> bytes:
    for attempt in range(3):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "research-client/1.0"})
            with urllib.request.urlopen(req, timeout=60) as resp:
                return bytes(resp.read())
        except OSError:
            if attempt == 2:
                raise
            time.sleep(5 * (attempt + 1))
    raise AssertionError("unreachable")


def funding(symbol: str, first: str = "2019-12", last: str = "2026-10") -> pd.DataFrame:
    """Binance USD-M funding settlements (public monthly zips, SHA-256 checked, cached)."""

    parts = []
    for p in pd.period_range(first, last, freq="M"):
        name = f"{symbol}-fundingRate-{p.strftime('%Y-%m')}.zip"
        path = RAW_FUNDING / symbol / name
        url = FUNDING_SOURCE.format(sym=symbol) + name
        if not path.exists():
            try:
                blob = _get(url)
            except OSError:
                continue  # months before the contract listed
            want = _get(url + ".CHECKSUM").decode().split()[0].lower()
            if hashlib.sha256(blob).hexdigest() != want:
                raise ValueError(f"checksum mismatch {name}")
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(blob)
        with zipfile.ZipFile(path) as zf:
            raw = zf.read(zf.namelist()[0])
        head = raw[:9].decode(errors="ignore") == "calc_time"
        names = None if head else ["calc_time", "funding_interval_hours", "last_funding_rate"]
        parts.append(pd.read_csv(io.BytesIO(raw), header=0 if head else None, names=names))
    out = pd.concat(parts, ignore_index=True)
    return out.drop_duplicates("calc_time").sort_values("calc_time").reset_index(drop=True)


# ---------------------------------------------------------------- signals


def signals_1m(x: dict[str, np.ndarray], tick: float) -> dict[str, np.ndarray]:
    """Plain add_v4_tv over the whole series, one year at a time with the script's carry."""

    ts = x["ts"]
    n = len(ts)
    sig, band = np.zeros(n, dtype=np.int8), np.zeros(n, dtype=np.int8)
    stop, target = np.full(n, np.nan), np.full(n, np.nan)
    years = pd.to_datetime(ts, unit="ms", utc=True).year.to_numpy()
    carry = None
    for y in np.unique(years):
        idx = np.flatnonzero(years == y)
        a, b = idx[0], idx[-1] + 1
        s = slice(a, b)
        out = add.compute(
            ts[s],
            x["open"][s],
            x["high"][s],
            x["low"][s],
            x["close"][s],
            x["volume"][s],
            x["delta"][s],
            tick,
            ADD,
            carry=carry,
        )
        carry = out.carry
        sig[s], band[s], stop[s], target[s] = out.signal, out.band, out.stop, out.target
    return {"signal": sig, "band": band, "stop": stop, "target": target}


def bars_of(x: dict[str, np.ndarray]) -> at.Bars:
    ts = x["ts"]
    return at.Bars(ts, x["open"], x["high"], x["low"], x["close"], utc_day(ts), in_session(ts))


def books(bars: at.Bars, sig, target, stop) -> dict[str, Trades]:  # noqa: ANN001
    return {
        "lowcost": at.simulate(bars, sig, target, stop, COSTS["lowcost"]),
        "lowcost_2x": at.simulate(bars, sig, target, stop, COSTS["lowcost"], SLIPPAGE_STRESS),
    }


def maker_books(bars: at.Bars, sig, target, stop) -> dict[str, Trades]:  # noqa: ANN001
    fee, live = float(MAKER["fee"]), int(MAKER["live_bars"])
    return {
        "lowcost": eng.simulate_maker(bars, sig, target, stop, COSTS["lowcost"], fee, live),
        "lowcost_2x": eng.simulate_maker(
            bars, sig, target, stop, COSTS["lowcost"], fee, live, SLIPPAGE_STRESS
        ),
    }


def run_symbol(symbol: str, root: Path = DATA) -> dict[str, dict[str, Trades]]:
    tick = float(TICK[symbol])
    x = load_symbol(symbol, root)
    bars = bars_of(x)
    s1 = signals_1m(x, tick)
    sig, stop, target, close = s1["signal"], s1["stop"], s1["target"], x["close"]
    out: dict[str, dict[str, Trades]] = {"plain": books(bars, sig, target, stop)}

    floor = float(MIN_STOP["round_trip_multiple"]) * float(MIN_STOP["round_trip_cost"])
    w_stop, w_tgt = eng.widen_stops(sig, close, stop, target, floor, float(ADD["rr"]))
    out["add_minstop"] = books(bars, sig, w_tgt, w_stop)
    out["add_maker"] = maker_books(bars, sig, target, stop)

    idx = np.flatnonzero(sig)
    ts_sig = x["ts"][idx]
    ctx = eng.prior_day_levels(eng.daily_table(x["ts"], x["open"], x["high"], x["low"], close))
    weeks, signs = srhtf.crypto_week_trend(x["ts"], close)
    trend = srhtf.trend_at(ts_sig, weeks, signs)
    look = {
        k: eng.day_lookup(ctx, ts_sig, k) for k in ("pdl", "pdh", "brk_up", "brk_dn", "balance")
    }
    as_bool = {
        k: np.asarray(pd.Series(look[k]).fillna(False), dtype=bool)
        for k in ("brk_up", "brk_dn", "balance")
    }
    sweep_ext = stop[idx] + sig[idx] * tick  # the script's stop is 1 tick beyond it
    c = close[idx]
    gates = {
        "add_trend_breakout": ((trend > 0) & as_bool["brk_up"], (trend < 0) & as_bool["brk_dn"]),
        "add_sweep_pd": (
            (sweep_ext < look["pdl"]) & (c > look["pdl"]),
            (sweep_ext > look["pdh"]) & (c < look["pdh"]),
        ),
        "add_balance": (as_bool["balance"], as_bool["balance"]),
    }
    fund = funding(symbol)
    last, med = eng.funding_median_gate(
        ts_sig + 60_000,
        fund["calc_time"].to_numpy(),
        fund["last_funding_rate"].to_numpy(),
        int(FUNDING["lookback_settlements"]),
    )
    with np.errstate(invalid="ignore"):
        gates["add_funding"] = (last <= med, last >= med)
    for name, (lok, sok) in gates.items():
        kept = np.zeros_like(sig)
        kept[idx] = eng.keep_labels(sig[idx], np.asarray(lok, bool), np.asarray(sok, bool))
        out[name] = books(bars, kept, target, stop)

    for name, minutes in BAR_MINUTES.items():
        agg = eng.aggregate_bars(
            x["ts"], x["open"], x["high"], x["low"], close, x["volume"], x["delta"], minutes
        )
        res = add.compute(
            agg["ts"],
            agg["open"],
            agg["high"],
            agg["low"],
            agg["close"],
            agg["volume"],
            agg["delta"],
            tick,
            ADD,
        )
        b = at.Bars(
            agg["ts"],
            agg["open"],
            agg["high"],
            agg["low"],
            agg["close"],
            utc_day(agg["ts"]),
            in_session(agg["ts"]),
        )
        out[name] = books(b, res.signal, res.target, res.stop)
    return out


# ---------------------------------------------------------------- statistics


def daily(trades: Trades, key: str = "net_ret") -> pd.Series:
    lo, hi = FULL
    days = pd.date_range(lo, hi, freq="D").strftime("%Y-%m-%d")
    out = pd.Series(0.0, index=days)
    if trades:
        ex = pd.to_datetime([t["exit_ts"] for t in trades], unit="ms", utc=True).strftime(
            "%Y-%m-%d"
        )
        s = pd.Series([t[key] for t in trades], index=ex).groupby(level=0).sum()
        out = out.add(s.reindex(days).fillna(0.0), fill_value=0.0)
    return out


def window(s: pd.Series, lo: str, hi: str) -> pd.Series:
    return s[(s.index >= lo) & (s.index <= hi)]


def wf_blocks() -> list[tuple[str, str]]:
    start = pd.Timestamp(WALK_FORWARD["first_test"])
    end = pd.Timestamp(SPLITS["pre_holdout"][1])
    out = []
    while start <= end:
        stop = min(
            start + pd.DateOffset(months=int(WALK_FORWARD["step_months"])),
            end + pd.Timedelta(days=1),
        )
        out.append((start.strftime("%Y-%m-%d"), (stop - pd.Timedelta(days=1)).strftime("%Y-%m-%d")))
        start = stop
    return out


def pick(pooled: dict[str, pd.Series], lo: str, hi: str) -> tuple[str | None, float]:
    best, best_sr = None, -np.inf
    for v in VARIANTS:
        sr = at.sharpe(window(pooled[v], lo, hi).to_numpy(), ANN)
        if sr > best_sr:
            best, best_sr = v, sr
    return (best if best_sr > 0 else None), float(best_sr)


def symbol_stats(trades: Trades, lo: str, hi: str) -> dict[str, Any]:
    part = at.in_window(trades, lo, hi)
    base = at.trade_stats(part)
    return {
        k: base.get(k)
        for k in (
            "trades",
            "win_rate",
            "avg_gross_bp",
            "avg_net_bp",
            "median_risk_bp",
            "profit_factor",
            "exits",
        )
    }


def evaluate(by_sym: dict[str, dict[str, dict[str, Trades]]]) -> dict[str, Any]:
    pre_lo, pre_hi = SPLITS["pre_holdout"]
    h_lo, h_hi = SPLITS["holdout"]
    names = ("plain", *VARIANTS)
    pooled = {v: 0.5 * sum(daily(by_sym[s][v]["lowcost"]) for s in SYMBOLS) for v in names}
    pooled_2x = {v: 0.5 * sum(daily(by_sym[s][v]["lowcost_2x"]) for s in SYMBOLS) for v in names}
    pooled_g = {
        v: 0.5 * sum(daily(by_sym[s][v]["lowcost"], "gross_ret") for s in SYMBOLS) for v in names
    }
    go = {"block": 5, "reps": 2000, "seed": 38}
    table: dict[str, Any] = {}
    for v in names:
        pre, hold = window(pooled[v], pre_lo, pre_hi), window(pooled[v], h_lo, h_hi)
        table[v] = {
            "pre_holdout": {
                "net_sharpe": round(at.sharpe(pre.to_numpy(), ANN), 3),
                "gross_sharpe": round(
                    at.sharpe(window(pooled_g[v], pre_lo, pre_hi).to_numpy(), ANN), 3
                ),
                "mean_ci95_bp": [round(z * 1e4, 3) for z in at.mean_ci(pre.to_numpy(), **go)],
                "total_ret": round(float(pre.sum()), 4),
            },
            "holdout": {
                "net_sharpe": round(at.sharpe(hold.to_numpy(), ANN), 3),
                "total_ret": round(float(hold.sum()), 4),
                "total_ret_2x": round(float(window(pooled_2x[v], h_lo, h_hi).sum()), 4),
            },
            "symbols": {
                s: {
                    "pre_holdout": symbol_stats(by_sym[s][v]["lowcost"], pre_lo, pre_hi),
                    "holdout": symbol_stats(by_sym[s][v]["lowcost"], h_lo, h_hi),
                }
                for s in SYMBOLS
            },
        }
    family = [at.per_period_sharpe(window(pooled[v], pre_lo, pre_hi)) for v in VARIANTS]
    for v in VARIANTS:
        table[v]["dsr_pre_holdout"] = at.dsr(window(pooled[v], pre_lo, pre_hi), family, N_TRIALS)
    # Walk-forward.
    wf_parts, picks, wf_trades = [], [], 0
    for lo, hi in wf_blocks():
        choice, train_sr = pick(
            pooled,
            WALK_FORWARD["train_start"],
            (pd.Timestamp(lo) - pd.Timedelta(days=1)).strftime("%Y-%m-%d"),
        )
        picks.append({"block": [lo, hi], "pick": choice, "train_sharpe": round(train_sr, 3)})
        part = window(pooled[choice], lo, hi) if choice else window(pooled["plain"], lo, hi) * 0.0
        wf_parts.append(part)
        if choice:
            wf_trades += sum(
                len(at.in_window(by_sym[s][choice]["lowcost"], lo, hi)) for s in SYMBOLS
            )
    wf = pd.concat(wf_parts)
    wf_sr = at.sharpe(wf.to_numpy(), ANN)
    ci = at.mean_ci(wf.to_numpy(), **go)
    wf_dsr = at.dsr(wf, family, N_TRIALS) if wf.abs().sum() > 0 else None
    final, final_sr = pick(pooled, pre_lo, pre_hi)
    hold_pick = (
        table[final]["holdout"]
        if final
        else {"net_sharpe": 0.0, "total_ret": 0.0, "total_ret_2x": 0.0}
    )
    checks = {
        "wf_sharpe": wf_sr >= GO["min_wf_sharpe"] and ci[0] > 0,
        "wf_dsr": (wf_dsr or 0.0) >= GO["min_dsr"],
        "wf_trades": wf_trades >= GO["min_wf_trades"],
        "holdout": final is not None
        and hold_pick["net_sharpe"] > 0
        and hold_pick["total_ret_2x"] > 0,
    }
    ranked = sorted(VARIANTS, key=lambda v: table[v]["pre_holdout"]["net_sharpe"], reverse=True)
    return {
        "n_trials": N_TRIALS,
        "variants": table,
        "family_per_day_sharpes": family,
        "walk_forward": {
            "picks": picks,
            "net_sharpe": round(wf_sr, 3),
            "mean_ci95_bp": [round(z * 1e4, 3) for z in ci],
            "trades": wf_trades,
            "dsr": wf_dsr,
            "total_ret": round(float(wf.sum()), 4),
        },
        "holdout_pick": {"variant": final, "pre_holdout_sharpe": round(final_sr, 3), **hold_pick},
        "checks": checks,
        "verdict": "KEEP" if all(checks.values()) else "DROP",
        "forward_test": ranked[:2],
    }


def run(root: Path = DATA) -> dict[str, Any]:
    by_sym = {s: run_symbol(s, root) for s in SYMBOLS}
    return {
        "study": "add_variants",
        "prereg": "flow_signals.preregister_add_variants",
        **evaluate(by_sym),
    }


def main() -> None:
    report = run()
    Path("reports").mkdir(exist_ok=True)
    Path("reports/add_variants.json").write_text(
        json.dumps(report, indent=1, default=float), encoding="utf-8"
    )
    print(
        json.dumps(
            {
                k: report[k]
                for k in ("walk_forward", "holdout_pick", "checks", "verdict", "forward_test")
            },
            indent=1,
            default=float,
        )
    )


if __name__ == "__main__":
    main()

"""The exits round: one harness for all 475 frozen configs (preregister_exits, docs/EXPECTANCY.md).

    python -m flow_signals.studies.exit_sweep   ->  reports/exit_sweep.json

Entries come from each base strategy's frozen rule. Exits, timeframes and cost tiers come from
the frozen grid. Every config becomes a daily calendar return series. Then: walk-forward pick,
one-shot holdout, DSR over 580 trials, the fresh month 2026-11 for the pick, and the strictness
study (DSR bars 0.80 / 0.90 / 0.95 with sign-flip nulls).
"""

from __future__ import annotations

import hashlib
import json
import math
import time
import urllib.request
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from flow_signals.costs import us_equity
from flow_signals.paper_add import parse_kline_zip
from flow_signals.preregister_add import ADD, TICK
from flow_signals.preregister_adr import ADR
from flow_signals.preregister_exits import (
    ATR_BARS,
    COST_TIERS,
    EXITS,
    FRESH_MONTH,
    GO,
    MAKER,
    MAKER_LIVE_BARS,
    MAX_HOLD,
    N_TRIALS,
    NULL_SIMS,
    SPLITS,
    SPY_COST,
    SPY_PB_TR_K,
    STRATEGIES,
    STRICTNESS_BARS,
    TAKER,
    TIME_STOP_ATR,
    TIMEFRAMES,
    TSMOM_LOOKBACK_DAYS,
    WALK_FORWARD,
)
from flow_signals.signals import add, adr
from flow_signals.signals.adr import in_session, utc_day
from flow_signals.studies import add_variant_engine as eng
from flow_signals.studies import adr_trades as at
from flow_signals.validation import deflated_sharpe, return_moments

DATA = Path("data/processed")
RAW_FRESH = Path("data/raw/fresh")
SYMBOLS = ("BTCUSDT", "ETHUSDT")
ANN = 365.0
DAY_MS = 86_400_000
DAYS = pd.date_range(SPLITS["pre_holdout"][0], FRESH_MONTH[1], freq="D").strftime("%Y-%m-%d")


@dataclass(frozen=True)
class Bars:
    ts: np.ndarray  # bar open, epoch ms UTC
    o: np.ndarray
    h: np.ndarray
    lo: np.ndarray
    c: np.ndarray
    atr: np.ndarray
    day_key: np.ndarray  # "YYYY-MM-DD" label for each bar's date (UTC; SPY: session)


@dataclass(frozen=True)
class Entries:
    signal_bar: np.ndarray  # i: the bar whose close confirms the entry
    side: np.ndarray  # +1 / -1
    end: np.ndarray  # last bar a trade from i may still be open (exit at its close)


# ---------------------------------------------------------------- data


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


def fresh_month_1m(symbol: str) -> pd.DataFrame:
    """2026-11 1m klines from data.binance.vision daily zips (SHA-256 checked, cached)."""

    lo, hi = (date.fromisoformat(d) for d in FRESH_MONTH)
    parts, day = [], lo
    base = "https://data.binance.vision/data/futures/um/daily/klines/{s}/1m/{s}-1m-{d}.zip"
    while day <= hi:
        path = RAW_FRESH / symbol / f"{day.isoformat()}.zip"
        if not path.exists():
            url = base.format(s=symbol, d=day.isoformat())
            blob = _get(url)
            want = _get(url + ".CHECKSUM").decode().split()[0].lower()
            if hashlib.sha256(blob).hexdigest() != want:
                raise ValueError(f"checksum mismatch {symbol} {day}")
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(blob)
        parts.append(parse_kline_zip(path.read_bytes()))
        day += timedelta(days=1)
    return pd.concat(parts, ignore_index=True)


def load_1m(symbol: str, root: Path) -> dict[str, np.ndarray]:
    cols = ["ts", "open", "high", "low", "close", "volume"]
    f = pd.read_parquet(root / f"adr_{symbol.lower()}_1m.parquet", columns=cols)
    f = pd.concat([f, fresh_month_1m(symbol)[cols]], ignore_index=True)
    f = f.drop_duplicates("ts").sort_values("ts")
    return {k: f[k].to_numpy(dtype="int64" if k == "ts" else float) for k in cols}


def atr(h: np.ndarray, lo: np.ndarray, c: np.ndarray, n: int = ATR_BARS) -> np.ndarray:
    prev = np.concatenate(([c[0]], c[:-1]))
    tr = np.maximum(h - lo, np.maximum(np.abs(h - prev), np.abs(lo - prev)))
    return pd.Series(tr).rolling(n, min_periods=n).mean().to_numpy()


def crypto_bars(x: dict[str, np.ndarray], minutes: int) -> tuple[Bars, dict[str, np.ndarray]]:
    delta = add.tv_delta(x["open"], x["close"], x["volume"])
    a = eng.aggregate_bars(
        x["ts"], x["open"], x["high"], x["low"], x["close"], x["volume"], delta, minutes
    )
    days = pd.to_datetime(a["ts"], unit="ms", utc=True).strftime("%Y-%m-%d").to_numpy()
    bars = Bars(
        a["ts"],
        a["open"],
        a["high"],
        a["low"],
        a["close"],
        atr(a["high"], a["low"], a["close"]),
        days,
    )
    return bars, a


# ---------------------------------------------------------------- entries


def _labels(sig: np.ndarray, n: int) -> Entries:
    idx = np.flatnonzero(sig)
    return Entries(idx, sig[idx].astype(int), np.minimum(idx + MAX_HOLD, n - 1))


def add_entries(a: dict[str, np.ndarray], tick: float) -> Entries:
    out = add.compute(
        a["ts"], a["open"], a["high"], a["low"], a["close"], a["volume"], a["delta"], tick, ADD
    )
    return _labels(out.signal, len(a["ts"]))


def adr_entries(a: dict[str, np.ndarray]) -> Entries:
    ts = a["ts"]
    out = adr.compute(
        ts,
        a["open"],
        a["high"],
        a["low"],
        a["close"],
        a["volume"],
        a["delta"],
        ADR,
        day=utc_day(ts),
        session=in_session(ts),
    )
    return _labels(out.signal, len(ts))


def tsmom_entries(a: dict[str, np.ndarray]) -> Entries:
    """Decision at each Sunday UTC close: long if the 28-day return > 0. Entry on the first bar
    of Monday (signal bar = the bar before it); a decision with the signal off ends the trade."""

    ts = a["ts"]
    day = ts // DAY_MS
    daily = pd.Series(a["close"]).groupby(day).last()
    full = daily.reindex(np.arange(daily.index.min(), daily.index.max() + 1)).ffill()
    ret = full / full.shift(TSMOM_LOOKBACK_DAYS) - 1.0
    sundays = [d for d in full.index if (d + 3) % 7 == 6]  # epoch day 0 = Thursday (Mon=0)
    first_bar = {}
    for d in sundays:
        j = int(np.searchsorted(ts, (d + 1) * DAY_MS))  # first bar of Monday
        if 0 < j < len(ts):
            first_bar[d] = j
    on = [(first_bar[d], bool(ret.get(d, np.nan) > 0)) for d in sundays if d in first_bar]
    off_bars = np.array([j for j, s in on if not s] + [len(ts)])
    off_bars.sort()
    sig_i, ends = [], []
    for j, s in on:
        if s:
            nxt = off_bars[np.searchsorted(off_bars, j, side="right")]
            sig_i.append(j - 1)
            ends.append(min(nxt - 1, len(ts) - 1))
    i = np.array(sig_i, dtype=int)
    return Entries(i, np.ones(len(i), dtype=int), np.array(ends, dtype=int))


# ---------------------------------------------------------------- exits


def _exit(
    b: Bars, side: int, e: float, j0: int, end: int, a: float, cfg: tuple, maker_fill: bool
) -> tuple[float, str, int]:
    """Exit price, reason and bar for one trade entered at bar j0 at price e."""

    sl = slice(j0, end + 1)
    if side == 1:
        o, h, lo, c, ent = b.o[sl], b.h[sl], b.lo[sl], b.c[sl], e
    else:  # mirror shorts so one long rule serves both
        o, h, lo, c, ent = -b.o[sl], -b.lo[sl], -b.h[sl], -b.c[sl], -e
    kind, p1, p2 = cfg
    n = len(o)
    if kind == "bracket":
        stop, tgt = ent - p1 * a, ent + p2 * p1 * a
        hit_s = lo <= stop
        hit_t = (h > tgt) if maker_fill else (h >= tgt)
        hit_t[0] = False  # conservative: never take profit on the entry bar (order unknown)
        return _first(hit_s, hit_t, o, c, stop, tgt, j0, n, side)
    if kind == "trail":
        prev_max = np.maximum.accumulate(np.concatenate(([ent], h[:-1])))
        level = np.maximum(prev_max, ent) - p1 * a
        hit = lo <= level
        if hit.any():
            k = int(np.argmax(hit))
            px = min(level[k], o[k]) if k > 0 else level[k]
            return side * px, "stop", j0 + k
        return side * c[-1], "time", j0 + n - 1
    # time stop with a protective stop
    m = min(n, int(p1))
    stop = ent - TIME_STOP_ATR * a
    hit = lo[:m] <= stop
    if hit.any():
        k = int(np.argmax(hit))
        px = min(stop, o[k]) if k > 0 else stop
        return side * px, "stop", j0 + k
    return side * c[m - 1], "time", j0 + m - 1


def _first(hit_s, hit_t, o, c, stop, tgt, j0, n, side) -> tuple[float, str, int]:  # noqa: ANN001
    s = int(np.argmax(hit_s)) if hit_s.any() else n
    t = int(np.argmax(hit_t)) if hit_t.any() else n
    if s == n and t == n:
        return side * c[-1], "time", j0 + n - 1
    if s <= t:
        px = min(stop, o[s]) if s > 0 else stop
        return side * px, "stop", j0 + s
    return side * tgt, "target", j0 + t


def simulate(
    b: Bars, ent: Entries, cfg: tuple, tier: str, cost: dict[str, float], slip: float = 1.0
) -> list[tuple[str, float, float]]:
    """(exit day, net return, gross return) per trade; one position at a time."""

    out: list[tuple[str, float, float]] = []
    busy = -1
    for i, side, end in zip(ent.signal_bar, ent.side, ent.end, strict=True):
        if i <= busy or i + 1 >= len(b.o) or not math.isfinite(b.atr[i]) or b.atr[i] <= 0:
            continue
        maker = tier == "maker_in"
        if maker:
            limit = b.c[i]
            stop_j = min(i + MAKER_LIVE_BARS, end, len(b.o) - 1)
            window = (
                b.lo[i + 1 : stop_j + 1] < limit if side == 1 else b.h[i + 1 : stop_j + 1] > limit
            )
            if not window.any():
                busy = stop_j
                continue
            j0, e = i + 1 + int(np.argmax(window)), float(limit)
        else:
            j0, e = i + 1, float(b.o[i + 1])
        if j0 > end:
            continue
        x, reason, j = _exit(b, int(side), e, j0, int(end), float(b.atr[i]), cfg, maker)
        busy = j
        gross = side * (x - e) / e
        taker_side = cost["fee"] + cost["half_spread"]
        c_in = MAKER["fee"] if maker else taker_side + cost["slippage"] * slip
        if reason == "target":
            c_out = MAKER["fee"] if maker else taker_side
        else:
            c_out = taker_side + cost["slippage"] * slip
        out.append((str(b.day_key[j]), gross - c_in - c_out * x / e, gross))
    return out


def daily(trades: Iterable[tuple[str, float, float]], col: int = 1) -> pd.Series:
    s = pd.Series(0.0, index=DAYS)
    rows = list(trades)
    if rows:
        add_ = pd.Series([r[col] for r in rows], index=[r[0] for r in rows]).groupby(level=0).sum()
        s = s.add(add_.reindex(DAYS).fillna(0.0), fill_value=0.0)
    return s


def daily_count(trades: Iterable[tuple[str, float, float]]) -> pd.Series:
    rows = list(trades)
    s = pd.Series(0.0, index=DAYS)
    if rows:
        cnt = pd.Series(1.0, index=[r[0] for r in rows]).groupby(level=0).sum()
        s = s.add(cnt.reindex(DAYS).fillna(0.0), fill_value=0.0)
    return s


# ---------------------------------------------------------------- SPY


def epoch_ms(col: pd.Series) -> np.ndarray:
    """Epoch milliseconds whatever the column's stored unit (pandas may keep s or us)."""

    return np.asarray(pd.to_datetime(col, utc=True).dt.as_unit("ms").astype("int64"))


def spy_case(root: Path) -> tuple[Bars, Entries]:
    from flow_signals.features.intraday import aggregate, prepare_1m
    from flow_signals.intraday_backtest import run_backtest
    from flow_signals.studies.srhtf import htf_playbook, spy_prepared

    prepared, _ = spy_prepared(root)
    res = run_backtest(
        prepared, htf_playbook("tr", SPY_PB_TR_K), us_equity("SPY").at("1x"), gate_name="nogate"
    )
    m1 = prepare_1m(pd.read_parquet(root / "spy_1m.parquet"))
    m5 = aggregate(m1, 5)
    ts = epoch_ms(m5["ts"])
    o, h, lo, c = (m5[k].to_numpy(dtype=float) for k in ("open", "high", "low", "close"))
    sess = m5["session"].astype(str).to_numpy()
    bars = Bars(ts, o, h, lo, c, atr(h, lo, c), sess)
    last = pd.Series(np.arange(len(sess))).groupby(sess).transform("max").to_numpy()
    sig, ends = [], []
    for t in res.trades:
        ets = int(pd.Timestamp(t["entry_ts"]).value // 10**6)
        j = int(np.searchsorted(ts, ets, side="right")) - 1  # the 5m bar holding the entry
        if j >= 1:
            sig.append(j - 1)
            ends.append(int(last[j]))
    i = np.array(sig, dtype=int)
    return bars, Entries(i, np.ones(len(i), dtype=int), np.array(ends, dtype=int))


# ---------------------------------------------------------------- the sweep


def config_id(strategy: str, tf: str, cfg: tuple, tier: str) -> str:
    return f"{strategy}|{tf}|{cfg[0]}:{cfg[1]}:{cfg[2]}|{tier}"


def sweep(root: Path = DATA) -> dict[str, dict[str, Any]]:
    """config id -> {daily, daily_2x, daily_gross, trades by window}."""

    per_sym: dict[str, dict[str, list[pd.Series]]] = {}
    counts: dict[str, dict[str, int]] = {}
    for sym in SYMBOLS:
        x = load_1m(sym, root)
        for tf, minutes in TIMEFRAMES.items():
            bars, agg = crypto_bars(x, minutes)
            ents = {
                "add": add_entries(agg, float(TICK[sym])),
                "adr": adr_entries(agg),
                "tsmom": tsmom_entries(agg),
            }
            for strat in STRATEGIES:
                for cfg in EXITS:
                    for tier in COST_TIERS:
                        cid = config_id(strat, tf, cfg, tier)
                        tr = simulate(bars, ents[strat], cfg, tier, TAKER)
                        tr2 = simulate(bars, ents[strat], cfg, tier, TAKER, 2.0)
                        d = per_sym.setdefault(
                            cid, {"net": [], "net2": [], "gross": [], "count": []}
                        )
                        d["count"].append(daily_count(tr))
                        d["net"].append(daily(tr))
                        d["net2"].append(daily(tr2))
                        d["gross"].append(daily(tr, 2))
                        cnt = counts.setdefault(cid, {})
                        for k, v in _window_counts(tr).items():
                            cnt[k] = cnt.get(k, 0) + v
        del x
    out: dict[str, dict[str, Any]] = {}
    for cid, d in per_sym.items():
        out[cid] = {
            "net": 0.5 * sum(d["net"]),
            "net2": 0.5 * sum(d["net2"]),
            "gross": 0.5 * sum(d["gross"]),
            "count": sum(d["count"]),
            "trades": counts[cid],
        }
    bars, ents = spy_case(root)
    for cfg in EXITS:
        cid = config_id("spy_tr_htf", "5m", cfg, "taker")
        tr = simulate(bars, ents, cfg, "taker", SPY_COST)
        tr2 = simulate(bars, ents, cfg, "taker", SPY_COST, 2.0)
        out[cid] = {
            "net": daily(tr),
            "net2": daily(tr2),
            "gross": daily(tr, 2),
            "count": daily_count(tr),
            "trades": _window_counts(tr),
        }
    return out


def _window_counts(trades: list[tuple[str, float, float]]) -> dict[str, int]:
    days = np.array([t[0] for t in trades])
    out = {}
    for name, (lo, hi) in {**SPLITS, "fresh": FRESH_MONTH}.items():
        out[name] = int(((days >= lo) & (days <= hi)).sum()) if len(days) else 0
    out["all"] = len(days)
    return out


# ---------------------------------------------------------------- evaluation


def win(s: pd.Series, lo: str, hi: str) -> np.ndarray:
    return s[(s.index >= lo) & (s.index <= hi)].to_numpy()


def sharpe(x: np.ndarray) -> float:
    return at.sharpe(x, ANN)


def wf_blocks() -> list[tuple[str, str]]:
    start, end = pd.Timestamp(WALK_FORWARD["first_test"]), pd.Timestamp(SPLITS["pre_holdout"][1])
    out = []
    while start <= end:
        stop = min(
            start + pd.DateOffset(months=int(WALK_FORWARD["step_months"])),
            end + pd.Timedelta(days=1),
        )
        out.append((start.strftime("%Y-%m-%d"), (stop - pd.Timedelta(days=1)).strftime("%Y-%m-%d")))
        start = stop
    return out


def _dsr(x: np.ndarray, family_var: float) -> float:
    m = return_moments(x)
    if not np.isfinite(m["sr"]):
        return 0.0
    var = max(family_var, 1.0 / m["n"])
    return float(deflated_sharpe(m["sr"], N_TRIALS, var, m["skew"], m["kurtosis"], int(m["n"])))


def evaluate(res: dict[str, dict[str, Any]], seed: int = 11) -> dict[str, Any]:
    pre_lo, pre_hi = SPLITS["pre_holdout"]
    h_lo, h_hi = SPLITS["holdout"]
    ids = sorted(res)
    pre = {c: win(res[c]["net"], pre_lo, pre_hi) for c in ids}
    per_day = np.array(
        [np.mean(v) / np.std(v, ddof=1) if np.std(v) > 0 else 0.0 for v in pre.values()]
    )
    fam_var = float(np.var(per_day, ddof=1))
    table = {}
    for c in ids:
        r = res[c]
        tr = r["trades"]
        g = win(r["gross"], pre_lo, pre_hi)
        n_pre = max(tr.get("pre_holdout", 0), 1)
        table[c] = {
            "pre_sharpe": round(sharpe(pre[c]), 3),
            "pre_gross_sharpe": round(sharpe(g), 3),
            "pre_net_bp_per_trade": round(float(pre[c].sum()) * 2e4 / n_pre, 2)
            if not c.startswith("spy")
            else round(float(pre[c].sum()) * 1e4 / n_pre, 2),
            "pre_gross_bp_per_trade": round(float(g.sum()) * 2e4 / n_pre, 2)
            if not c.startswith("spy")
            else round(float(g.sum()) * 1e4 / n_pre, 2),
            "pre_dsr": round(_dsr(pre[c], fam_var), 4),
            "hold_sharpe": round(sharpe(win(r["net"], h_lo, h_hi)), 3),
            "hold_ret": round(float(win(r["net"], h_lo, h_hi).sum()), 4),
            "hold_ret_2x": round(float(win(r["net2"], h_lo, h_hi).sum()), 4),
            "fresh_ret": round(float(win(r["net"], *FRESH_MONTH).sum()), 4),
            "trades": tr,
        }
    # walk-forward
    parts, picks, wf_trades = [], [], 0
    for lo, hi in wf_blocks():
        train_hi = (pd.Timestamp(lo) - pd.Timedelta(days=1)).strftime("%Y-%m-%d")
        srs = {c: sharpe(win(res[c]["net"], WALK_FORWARD["train_start"], train_hi)) for c in ids}
        best = max(srs, key=lambda c: srs[c])
        choice = best if srs[best] > 0 else None
        picks.append({"block": [lo, hi], "pick": choice, "train_sharpe": round(srs[best], 3)})
        seg = (
            win(res[choice]["net"], lo, hi)
            if choice
            else np.zeros(len(win(res[ids[0]]["net"], lo, hi)))
        )
        parts.append(seg)
        if choice:
            wf_trades += _trades_between(res[choice], lo, hi)
    wf = np.concatenate(parts)
    ci = at.mean_ci(wf, 5, 2000, 38)
    wf_dsr = _dsr(wf, fam_var) if np.abs(wf).sum() > 0 else 0.0
    best_pre = max(ids, key=lambda c: table[c]["pre_sharpe"])
    pick = best_pre if table[best_pre]["pre_sharpe"] > 0 else None
    hp = table[pick] if pick else {"hold_sharpe": 0.0, "hold_ret_2x": 0.0}
    checks = {
        "wf_sharpe": sharpe(wf) >= GO["min_wf_sharpe"] and ci[0] > 0,
        "wf_dsr": wf_dsr >= GO["min_dsr"],
        "wf_trades": wf_trades >= GO["min_wf_trades"],
        "holdout": pick is not None and hp["hold_sharpe"] > 0 and hp["hold_ret_2x"] > 0,
    }
    lenient = {c: round(_dsr(pre[c], 0.0), 4) for c in ids}  # var floored at 1/n only
    for c in ids:
        table[c]["pre_dsr_lenient"] = lenient[c]
    strict = strictness(
        np.column_stack([pre[c] for c in ids]), [table[c]["pre_dsr"] for c in ids], seed
    )
    return {
        "n_configs": len(ids),
        "n_trials": N_TRIALS,
        "configs": table,
        "walk_forward": {
            "picks": picks,
            "sharpe": round(sharpe(wf), 3),
            "mean_ci95_bp": [round(v * 1e4, 3) for v in ci],
            "dsr": round(wf_dsr, 4),
            "trades": wf_trades,
        },
        "best_pre_holdout": {"config": best_pre, **table[best_pre]},
        "holdout_pick": pick,
        "checks": checks,
        "verdict": "GO" if all(checks.values()) else "DROP",
        "best_by_strategy": _best_by_strategy(table),
        "strictness": strict,
    }


def _trades_between(r: dict[str, Any], lo: str, hi: str) -> int:
    s = r["count"]
    return int(s[(s.index >= lo) & (s.index <= hi)].sum())


def _best_by_strategy(table: dict[str, dict[str, Any]]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for c, row in table.items():
        strat = c.split("|", 1)[0]
        if strat not in out or row["pre_sharpe"] > out[strat]["pre_sharpe"]:
            out[strat] = {"config": c, **row}
    return out


def strictness(mat: np.ndarray, dsrs: list[float], seed: int) -> dict[str, Any]:
    """Configs passing each DSR bar, and the family false-positive rate under sign-flip nulls
    (the same random sign for every config on a day: correlation kept, true means zero)."""

    rng = np.random.default_rng(seed)
    n_days, n_cfg = mat.shape
    passing = {f"{b:.2f}": int(sum(d >= b for d in dsrs)) for b in STRICTNESS_BARS}
    lenient = [_dsr(mat[:, j], 0.0) for j in range(n_cfg)]
    passing_lenient = {f"{b:.2f}": int(sum(d >= b for d in lenient)) for b in STRICTNESS_BARS}
    max_null = np.empty(NULL_SIMS)
    any_cfg_rate = {f"{b:.2f}": 0.0 for b in STRICTNESS_BARS}
    for k in range(NULL_SIMS):
        flipped = mat * rng.choice([-1.0, 1.0], size=n_days)[:, None]
        sd = flipped.std(axis=0, ddof=1)
        per_day = np.where(sd > 0, flipped.mean(axis=0) / np.where(sd > 0, sd, 1), 0.0)
        var = float(np.var(per_day, ddof=1))
        ds = np.array([_dsr(flipped[:, j], var) for j in range(n_cfg)])
        max_null[k] = ds.max()
        for b in STRICTNESS_BARS:
            any_cfg_rate[f"{b:.2f}"] += float((ds >= b).mean()) / NULL_SIMS
    fpr = {f"{b:.2f}": round(float((max_null >= b).mean()), 4) for b in STRICTNESS_BARS}
    return {
        "configs_passing_pre_holdout_dsr": passing,
        "diagnostic_added_after_first_run": {
            "note": "lenient DSR: trial-Sharpe variance = 1/n (independent zero-mean trials)",
            "configs_passing_pre_holdout_dsr_lenient": passing_lenient,
            "max_lenient_dsr": round(max(lenient), 4),
        },
        "family_false_positive_rate": fpr,
        "per_config_false_positive_rate": {k: round(v, 5) for k, v in any_cfg_rate.items()},
        "null_max_dsr_quantiles": [
            round(float(q), 4) for q in np.quantile(max_null, [0.5, 0.9, 0.99])
        ],
        "null_sims": NULL_SIMS,
    }


def run(root: Path = DATA) -> dict[str, Any]:
    res = sweep(root)
    return {"study": "exit_sweep", "prereg": "flow_signals.preregister_exits", **evaluate(res)}


def main() -> None:
    report = run()
    Path("reports").mkdir(exist_ok=True)
    Path("reports/exit_sweep.json").write_text(
        json.dumps(report, indent=1, default=float), encoding="utf-8"
    )
    keys = ("walk_forward", "best_pre_holdout", "holdout_pick", "checks", "verdict", "strictness")
    print(json.dumps({k: report[k] for k in keys}, indent=1, default=float))


if __name__ == "__main__":
    main()

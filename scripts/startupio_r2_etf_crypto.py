"""Round 2 on the round-1 instruments (IN-SAMPLE-INFORMED: round-1 holdouts are burned).

    python scripts/startupio_r2_etf_crypto.py   ->  data\\startupio\\results_r2\\H7.json, H1e.json

H7: crypto daily author rules. H1e: 60m trigger + 1D gate (ETF long/short, crypto long) and a
weekly-from-daily -> 1D sensitivity (ETF long). Periods follow round 1's splits; the round-1
holdout window is reported as "burned holdout".
"""

from __future__ import annotations

import json
import sys
from typing import Any

import numpy as np
import pandas as pd

from flow_signals import preregister_startupio as P1
from flow_signals.startupio import atoms, load, r2, r2book, r2entry
from flow_signals.startupio import r2score as S

OUT = load.DATA_DIR / "results_r2"
H7_ROWS = {
    "R1 W3 both pinks": (("R1", 3), "r1_both"),
    "R2 W3 T3 both pinks": (("R2", 3, 3), "r1_both"),
    "R4 square invalidation": (("R4",), "r1_both"),
    "R5 X0.5% top third": (("R5", 0.005, 2 / 3), "r1_both"),
    "R5 X0.25% top half, first pink (round-1 best, SELECTED)": (("R5", 0.0025, 0.5), "r1b_first"),
}


def bars(sym: str, tf: str) -> atoms.Bars:
    return atoms.from_export(load.load(sym, tf))


def weekly_from_daily(sym: str) -> atoms.Bars:
    f = load.load(sym, "1D").frame.copy()
    wk = f["time"].dt.to_period("W-FRI")
    agg = {"open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"}
    agg |= {k: "max" for k in load.FLAGS}
    agg |= {
        "dyn_support": "last",
        "dyn_resistance": "last",
        "flow_value": "last",
        "flow_level": "last",
    }
    g = f.groupby(wk).agg(agg)
    g["time"] = g.index.start_time
    g["session"] = g["time"].dt.strftime("%Y-%m-%d")
    g = g.reset_index(drop=True)
    for k in (*load.FLAGS, "flow_level"):
        g[k] = g[k].astype(np.int8)
    return atoms.from_export(load.Export(sym, "1W", g))


def periods(key: str) -> dict[str, tuple[str | None, str | None]]:
    sp = P1.SPLITS[key]
    wf = P1.WALK_FORWARD.get(key)
    first = wf[0][0] if wf else None
    pre_hi = (
        (pd.Timestamp(first) - pd.Timedelta(days=1)).strftime("%Y-%m-%d")
        if first
        else sp["discovery_end"]
    )
    out = {"in_sample": (sp["start"], pre_hi), "burned_holdout": sp["holdout"]}
    if first:
        out["walk_forward"] = (first, sp["discovery_end"])
    return out


def start_index(b: atoms.Bars, key: str) -> int:
    s = P1.SPLITS[key]["start"]
    i = int(np.searchsorted(b.day, s)) if s else 0
    return max(i, P1.WARMUP_BARS)


def score(
    name: str,
    results: list[r2.Result],
    universe: dict[str, atoms.Bars],
    side: int,
    key: str,
    ann: float,
    costs: dict,
    extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    daily = r2.pooled(results)
    trades = [t for r in results for t in r.trades]
    per = periods(key)
    row: dict[str, Any] = {"name": name, "side": side}
    for label, (lo, hi) in per.items():
        row[label] = S.stats(daily, trades, lo, hi, ann)
        row[f"{label}_universe_bh"] = S.universe_bh(universe, lo, hi, ann)
    lo, hi = per.get("walk_forward", per["in_sample"])
    row["random_baseline_wf"] = S.random_baseline(universe, trades, side, lo, hi, costs)
    row["dsr"] = S.dsr_pair(S.window(daily, None, P1.SPLITS[key]["discovery_end"]), True)
    row.update(extra or {})
    return row


def h7() -> list[dict[str, Any]]:
    universe = {s: bars(s, "1D") for s in P1.CRYPTO}
    rows = []
    for name, (spec, ex) in H7_ROWS.items():
        res = {}
        for label, kw in (
            ("1x", {}),
            ("2x", {"cost_mult": 2.0}),
            ("us_retail", {"retail": True}),
            ("lag1", {"delay": 1}),
            ("lag2", {"delay": 2}),
        ):
            res[label] = [
                r2.run(
                    b,
                    atoms.author_signal(b, spec),
                    1,
                    "E1",
                    start=start_index(b, "cr_1D"),
                    exit_override=("signal", ex),
                    **kw,
                )
                for b in universe.values()
            ]
        costs = {s: r2.costs(b, 1) for s, b in universe.items()}
        row = score(name, res["1x"], universe, 1, "cr_1D", 365.0, costs)
        for label in ("2x", "us_retail", "lag1", "lag2"):
            d = r2.pooled(res[label])
            tr = [t for r in res[label] for t in r.trades]
            row[f"walk_forward_{label}"] = S.stats(d, tr, *periods("cr_1D")["walk_forward"], 365.0)
            row[f"burned_holdout_{label}"] = S.stats(
                d, tr, *periods("cr_1D")["burned_holdout"], 365.0
            )
        rows.append(row)
        print(
            "H7",
            name,
            row["walk_forward"]["net_bp_per_trade"],
            row["burned_holdout"]["net_bp_per_trade"],
            flush=True,
        )
    return rows


def mtf_rows(
    label: str,
    syms: tuple[str, ...],
    key: str,
    ann: float,
    sides: tuple[int, ...],
    weekly: bool = False,
) -> list[dict[str, Any]]:
    rows = []
    trig_tf = "1D" if weekly else "1H"
    ltf = {s: bars(s, trig_tf) for s in syms}
    htf = {s: (weekly_from_daily(s) if weekly else bars(s, "1D")) for s in syms}
    for side in sides:
        st = "S" if side == 1 else "S_bear"
        for ex in ("E1", "E2"):
            res = {}
            for lab, kw, lag in (
                ("1x", {}, 0),
                ("2x", {"cost_mult": 2.0}, 0),
                ("lag1", {"delay": 1}, 0),
                ("lag2", {"delay": 2}, 0),
                ("htf_lag1", {}, 1),
            ):
                out = []
                for s in syms:
                    b = ltf[s]
                    sig = r2.trigger(b, st, side) & r2.gate(b, htf[s], st, extra_lag=lag)
                    out.append(r2.run(b, sig, side, ex, start=start_index(b, key), **kw))
                res[lab] = out
            alone = [
                r2.run(
                    ltf[s], r2.trigger(ltf[s], st, side), side, ex, start=start_index(ltf[s], key)
                )
                for s in syms
            ]
            costs = {s: r2.costs(b, side) for s, b in ltf.items()}
            name = f"{label} {'long' if side == 1 else 'short'} {ex}"
            row = score(name, res["1x"], ltf, side, key, ann, costs)
            per = periods(key)
            wl = per.get("walk_forward", per["in_sample"])
            for lab in ("2x", "lag1", "lag2", "htf_lag1"):
                d = r2.pooled(res[lab])
                row[f"wf_{lab}"] = S.stats(d, [t for r in res[lab] for t in r.trades], *wl, ann)
            row["wf_trigger_alone"] = S.stats(
                r2.pooled(alone), [t for r in alone for t in r.trades], *wl, ann
            )
            rows.append(row)
            print(
                "H1e",
                name,
                row.get("walk_forward", row["in_sample"])["net_bp_per_trade"],
                row["wf_trigger_alone"]["net_bp_per_trade"],
                flush=True,
            )
    return rows


def sma_trend_weights(bars_: dict[str, atoms.Bars]) -> pd.DataFrame:
    trend = {
        s: (b.c > pd.Series(b.c).rolling(200).mean().to_numpy()).astype(float)
        for s, b in bars_.items()
    }
    w = r2book.panel(bars_, trend)
    return w.fillna(0.0).div(w.notna().sum(axis=1).clip(lower=1), axis=0)


def h4_rows(label: str, syms: tuple[str, ...], key: str, ann: float) -> list[dict[str, Any]]:
    bars_ = {s: bars(s, "1D") for s in syms}
    rets = pd.DataFrame({s: r2book.open_to_open(b) for s, b in bars_.items()}).sort_index()
    costs = {s: r2.costs(b, 1) for s, b in bars_.items()}
    start = max(b.day[start_index(b, key)] for b in bars_.values())
    ew = r2book.book(r2book.equal_weight(bars_), rets, costs)
    out = []
    for name, w in (
        ("EW buy-and-hold (baseline)", None),
        ("F1 hold while S", "F1"),
        ("F2 size by Mountain", "F2"),
        ("F3 hold while Bravo live", "F3"),
        ("SMA200 trend hold (baseline)", "SMA"),
    ):
        if w is None:
            x = ew
        elif w == "SMA":
            x = r2book.book(sma_trend_weights(bars_), rets, costs)
        else:
            x = r2book.book(
                r2book.filter_weights(bars_, w, lambda b: r2.state(b, "S")), rets, costs
            )
        x = x[x.index >= start]
        row: dict[str, Any] = {"name": f"H4 {label} {name}"}
        for lab, (lo, hi) in periods(key).items():
            row[lab] = S.stats(x, [], lo, hi, ann)
            row[f"{lab}_excess_vs_ew_bp"] = round(
                (S.window(x, lo, hi).mean() - S.window(ew, lo, hi).mean()) * 1e4, 3
            )
        out.append(row)
        print(row["name"], {k: row[k]["sharpe"] for k in periods(key)}, flush=True)
    return out


def h5_rows() -> list[dict[str, Any]]:
    out = []
    universe = [bars(s, "1D") for s in (*P1.EQUITIES, *P1.CRYPTO)]
    for group in r2book.EVENT_GROUPS:
        for h in (5, 20):
            df = pd.concat(
                [
                    r2book.magnitude(b, r2book.event_mask(b, group), h).iloc[P1.WARMUP_BARS :]
                    for b in universe
                ]
            )
            row = {
                "name": f"H5 ETF+crypto {group} h={h}",
                "move_atr": r2book.clustered_diff(df, "move_atr"),
                "rv_ratio": r2book.clustered_diff(df, "rv_ratio"),
            }
            out.append(row)
            print(
                row["name"],
                row["move_atr"]["event_minus_other"],
                row["move_atr"]["ci95"],
                flush=True,
            )
    return out


def h9_rows() -> list[dict[str, Any]]:
    daily = {s: bars(s, "1D") for s in P1.EQUITIES}
    hourly = {s: bars(s, "1H") for s in P1.EQUITIES}
    out = []
    for trig in r2entry.TRIGGERS:
        for w in (1,) if trig == "open" else (1, 3):
            fills = []
            for s, b in daily.items():
                sig = atoms.author_signal(b, ("R1", 3)).copy()
                sig[
                    : max(
                        P1.WARMUP_BARS, int(np.searchsorted(b.day, hourly[s].day[P1.WARMUP_BARS]))
                    )
                ] = False
                fills += r2entry.simulate(b, hourly[s], sig, trig, w, r2.costs(b, 1))
            got = [f for f in fills if f.filled]
            row = {
                "name": f"H9 ETF {trig} window {w}d",
                "signals": len(fills),
                "fill_rate": round(len(got) / len(fills), 3) if fills else None,
                "net_bp_per_trade": round(float(np.mean([f.pnl for f in got])) * 1e4, 2)
                if got
                else None,
                "R_per_trade": round(float(np.mean([f.r for f in got])), 3) if got else None,
                "stop_dist_pct": round(
                    float(np.mean([(f.entry - f.stop) / f.entry for f in got])) * 100, 3
                )
                if got
                else None,
                "_fills": [(f.signal_day, f.filled, f.pnl) for f in fills],
            }
            out.append(row)
    base = {d: pnl for d, ok, pnl in out[0]["_fills"]}
    for row in out:
        if row is not out[0]:
            row["missed_winners_vs_open"] = sum(
                1 for d, ok, _ in row["_fills"] if not ok and base.get(d, 0) > 0
            )
        row.pop("_fills")
        print(
            row["name"],
            row["fill_rate"],
            row["net_bp_per_trade"],
            row.get("missed_winners_vs_open"),
            flush=True,
        )
    return out


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    if not (OUT / "H7.json").exists():
        (OUT / "H7.json").write_text(json.dumps(h7(), indent=1, default=str), encoding="utf-8")
    if not (OUT / "H1e.json").exists():
        rows = mtf_rows("ETF 60m+1D", P1.EQUITIES, "eq_1H", 252.0, (1, -1))
        rows += mtf_rows("crypto 60m+1D (exploratory)", P1.CRYPTO, "cr_1H", 365.0, (1,))
        rows += mtf_rows("ETF 1D+weekly-from-daily", P1.EQUITIES, "eq_1D", 252.0, (1,), weekly=True)
        (OUT / "H1e.json").write_text(json.dumps(rows, indent=1, default=str), encoding="utf-8")
    if not (OUT / "H4_H5_H9_etf_crypto.json").exists():
        res = {
            "H4": h4_rows("ETF", P1.EQUITIES, "eq_1D", 252.0)
            + h4_rows("crypto", P1.CRYPTO, "cr_1D", 365.0),
            "H5": h5_rows(),
            "H9": h9_rows(),
        }
        (OUT / "H4_H5_H9_etf_crypto.json").write_text(
            json.dumps(res, indent=1, default=str), encoding="utf-8"
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())

"""Close-confirmed S/R and a weekly trend filter: the 11 frozen trials (preregister_srhtf).

    python -m flow_signals.studies.srhtf   ->  reports/srhtf.json

SPY: PB-MR / PB-TR with the weekly trend filter, PB-MR with item 2 swapped for the close-
confirmed S/R test (k in {4, 5} picked per walk-forward train window, holdout run once),
and a standalone S/R bounce vs the VWAP-fade baseline. Crypto: ADR V7 and ADD v4.0 labels
kept only when they agree with the weekly trend, with ADR's GO checks.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from flow_signals.costs import us_equity
from flow_signals.features import srhtf
from flow_signals.features.intraday import build_features
from flow_signals.intraday_backtest import Prepared, prepare, run_backtest
from flow_signals.intraday_playbooks import Playbook, confluence_playbook, vwap_fade_playbook
from flow_signals.preregister import CONFLUENCE, STARTING_EQUITY
from flow_signals.preregister_add import ADD, TICK
from flow_signals.preregister_add import VARIANTS as ADD_VARIANTS
from flow_signals.preregister_adr import ADR, CONFLUENCE_ADR, GO, SPLITS, SYMBOLS
from flow_signals.preregister_adr import VARIANTS as ADR_VARIANTS
from flow_signals.preregister_srhtf import CRYPTO_RULES, GATE, K_GRID, N_TRIALS
from flow_signals.preregister_srhtf import GO as SR_GO
from flow_signals.signals import add, adr
from flow_signals.studies import adr_trades as at
from flow_signals.studies.adr import ANN, by_year, load_year, run_book, slices
from flow_signals.studies.adr_confluence import _summ, _wf
from flow_signals.studies.confluence_wf import sim_from_trades, walk_forward_blocks

DATA = Path("data/processed")
Make = Callable[[int], Playbook]


# ---------------------------------------------------------------- SPY playbooks


def htf_playbook(kind: str, k: int) -> Playbook:
    base = confluence_playbook(kind, k)

    def entry(row: Any, prev: Any) -> tuple[bool, int, dict]:
        ok, score, items = base.entry(row, prev)
        up = row.get("htf") == "up"
        return ok and up, score, {**items, "htf_up": up}

    return Playbook(f"{kind}_htf_k{k}", base.side, base.window, entry, base.exits)


def mr_sr_playbook(k: int) -> Playbook:
    base = confluence_playbook("mr", k)

    def entry(row: Any, _prev: Any) -> tuple[bool, int, dict]:
        items = {**dict(row["mr_items"])}
        items.pop("near_support")
        items["sr_close_confirm"] = bool(row.get("sr_ok", False))
        score = sum(bool(v) for v in items.values())
        return score >= k, score, items

    return Playbook(f"mr_sr_k{k}", "mr", base.window, entry, "mr")


def sr_bounce_playbook() -> Playbook:
    def entry(row: Any, _prev: Any) -> tuple[bool, int, dict]:
        ok = bool(row.get("sr_ok", False))
        return ok, int(ok), {"sr_close_confirm": ok}

    return Playbook("sr_bounce", "mr", tuple(CONFLUENCE["mr_window"]), entry, "mr")


def spy_prepared(root: Path) -> tuple[Prepared, dict[str, Any]]:
    bars = pd.read_parquet(root / "spy_1m.parquet")
    vixy_path = root / "vixy_1m.parquet"
    vixy = pd.read_parquet(vixy_path) if vixy_path.exists() else None
    feats = build_features(bars, vixy)
    feats = feats.merge(srhtf.spy_week_table(bars), on="session", how="left")
    feats["sr_ok"] = [srhtf.sr_close_confirm(r) for r in feats.to_dict("records")]
    ctx_path = root / "intraday_context.parquet"
    ctx = pd.read_parquet(ctx_path) if ctx_path.exists() else None
    notes = {
        "rows": len(feats),
        "sr_ok_rows": int(feats["sr_ok"].sum()),
        "htf_up_sessions": int((feats.groupby("session")["htf"].first() == "up").sum()),
        "sessions": int(feats["session"].nunique()),
    }
    return prepare(bars, feats, ctx), notes


def _daily_ret(sim: Any) -> pd.Series:
    return pd.Series(np.asarray(sim.daily_net) / STARTING_EQUITY)


def spy_trials(root: Path = DATA) -> tuple[dict[str, Any], dict[str, pd.Series], list[float]]:
    prepared, notes = spy_prepared(root)
    sessions = [sd.session for sd in prepared.sessions]
    blocks = walk_forward_blocks(sessions, CONFLUENCE)
    lo, hi = str(CONFLUENCE["walk_forward_train_start"]), str(CONFLUENCE["walk_forward_end"])
    span = [s for s in sessions if lo <= s <= hi]
    h_lo, h_hi = CONFLUENCE["holdout"]
    holdout = [s for s in sessions if h_lo <= s <= h_hi]
    oos = [s for b in blocks for s in b["test"]]
    addons: dict[str, tuple[Make, Make]] = {
        "mr_htf": (lambda k: htf_playbook("mr", k), lambda k: confluence_playbook("mr", k)),
        "tr_htf": (lambda k: htf_playbook("tr", k), lambda k: confluence_playbook("tr", k)),
        "mr_sr": (mr_sr_playbook, lambda k: confluence_playbook("mr", k)),
    }
    # _wf reads its gate and k grid from CONFLUENCE_ADR; they must be the frozen ones here.
    assert GATE == CONFLUENCE_ADR["gate"] and tuple(K_GRID) == tuple(CONFLUENCE_ADR["k_grid"])
    out: dict[str, Any] = {"notes": notes}
    wf_series: dict[str, pd.Series] = {}
    family: list[float] = []
    for slip in ("1x", "2x"):
        cost = us_equity("SPY").at(slip)
        res: dict[str, Any] = {}
        for name, (make, make_without) in addons.items():
            w = _wf(prepared, make, blocks, span, holdout, cost)
            wo = _wf(prepared, make_without, blocks, span, holdout, cost)
            res[name] = {
                "with": {
                    "wf_oos": _summ(w["wf"]),
                    "picks": w["picks"],
                    "final_k": w["final_k"],
                    "holdout": _summ(w["holdout"]),
                    "fixed_k_oos": {k: _summ(s) for k, s in w["fixed"].items()},
                },
                "without": {
                    "wf_oos": _summ(wo["wf"]),
                    "final_k": wo["final_k"],
                    "holdout": _summ(wo["holdout"]),
                },
            }
            if slip == "1x":
                wf_series[name] = _daily_ret(w["wf"])
                family += [at.per_period_sharpe(_daily_ret(s)) for s in w["fixed"].values()]
        sr_oos = run_backtest(prepared, sr_bounce_playbook(), cost, gate_name=GATE, sessions=oos)
        sr_hold = run_backtest(
            prepared, sr_bounce_playbook(), cost, gate_name=GATE, sessions=holdout
        )
        fade_hold = run_backtest(
            prepared, vwap_fade_playbook(), cost, gate_name=GATE, sessions=holdout
        )
        fade_oos = run_backtest(prepared, vwap_fade_playbook(), cost, gate_name=GATE, sessions=oos)
        sims = {
            "oos": sim_from_trades(sr_oos.trades, oos, STARTING_EQUITY),
            "holdout": sim_from_trades(sr_hold.trades, holdout, STARTING_EQUITY),
            "fade_oos": sim_from_trades(fade_oos.trades, oos, STARTING_EQUITY),
            "fade_holdout": sim_from_trades(fade_hold.trades, holdout, STARTING_EQUITY),
        }
        res["sr_bounce"] = {k: _summ(s) for k, s in sims.items()}
        if slip == "1x":
            wf_series["sr_bounce"] = _daily_ret(sims["oos"])
            family.append(at.per_period_sharpe(wf_series["sr_bounce"]))
        out[slip] = res
    return out, wf_series, family


def spy_verdicts(out: dict[str, Any], wf: dict[str, pd.Series], family: list[float]) -> None:
    x = out["1x"]
    for name in ("mr_htf", "tr_htf", "mr_sr"):
        r = x[name]
        dsr = at.dsr(wf[name], family, N_TRIALS)
        ha, hb = r["with"]["holdout"]["sharpe"], r["without"]["holdout"]["sharpe"]
        r["dsr_wf_oos"] = dsr
        r["checks"] = {
            "holdout_sharpe_above_without": ha is not None and hb is not None and ha > hb,
            "holdout_sharpe_positive": ha is not None and ha > 0,
            "wf_dsr": (dsr or 0.0) >= SR_GO["min_dsr"],
        }
        r["pass"] = all(r["checks"].values())
    s = x["sr_bounce"]
    dsr = at.dsr(wf["sr_bounce"], family, N_TRIALS)
    hs, fs = s["holdout"]["sharpe"], s["fade_holdout"]["sharpe"]
    s["dsr_oos"] = dsr
    s["checks"] = {
        "min_trades": s["oos"]["trades"] >= SR_GO["sr_min_trades"],
        "holdout_sharpe_positive": hs is not None and hs > 0,
        "holdout_above_vwap_fade": hs is not None and fs is not None and hs > fs,
        "oos_dsr": (dsr or 0.0) >= SR_GO["min_dsr"],
    }
    s["pass"] = all(s["checks"].values())


# ---------------------------------------------------------------- crypto filters


def _crypto_year(
    frame: pd.DataFrame, tick: float, weeks: np.ndarray, signs: np.ndarray, carry: Any
) -> tuple[dict[str, dict[str, list[dict[str, Any]]]], Any]:
    ts = frame["ts"].to_numpy(dtype="int64")
    o, h, lo, c, v = (
        frame[k].to_numpy(dtype=float) for k in ("open", "high", "low", "close", "volume")
    )
    bars = at.Bars(ts, o, h, lo, c, adr.utc_day(ts), adr.in_session(ts))
    delta = adr.tv_delta(o, c, v)
    assert ADR_VARIANTS[CRYPTO_RULES["adr"]]["delta"] == "tv"
    assert ADD_VARIANTS[CRYPTO_RULES["add"]] == {"delta": "tv", "use_sd1": True, "use_sd2": True}
    adr_out = adr.compute(ts, o, h, lo, c, v, delta, ADR, day=bars.day, session=bars.session)
    add_out = add.compute(
        ts, o, h, lo, c, v, delta, tick, ADD, day=bars.day, session=bars.session, carry=carry
    )
    trend = srhtf.trend_at(ts, weeks, signs)
    books: dict[str, dict[str, list[dict[str, Any]]]] = {}
    for name, out in (("adr", adr_out), ("add", add_out)):
        books[f"{name}_htf"] = run_book(
            bars, srhtf.filter_labels(out.signal, trend), out.target, out.stop
        )
        books[f"{name}_raw"] = run_book(bars, out.signal, out.target, out.stop)
    return books, add_out.carry


def crypto_symbol(symbol: str, root: Path = DATA) -> dict[str, Any]:
    path = root / f"adr_{symbol.lower()}_1m.parquet"
    tc = pd.read_parquet(path, columns=["ts", "close"])
    weeks, signs = srhtf.crypto_week_trend(tc["ts"].to_numpy(dtype="int64"), tc["close"].to_numpy())
    del tc
    lo_s, hi_s = SPLITS["full"]
    merged: dict[str, dict[str, list[dict[str, Any]]]] = {}
    carry = None
    for year in range(int(lo_s[:4]), int(hi_s[:4]) + 1):
        books, carry = _crypto_year(
            load_year(symbol, year, root), TICK[symbol], weeks, signs, carry
        )
        for name, book in books.items():
            for key, trades in book.items():
                merged.setdefault(name, {}).setdefault(key, []).extend(trades)
    result: dict[str, Any] = {"symbol": symbol}
    daily: dict[str, pd.Series] = {}
    for name, book in merged.items():
        daily[name] = at.daily_returns(at.in_window(book["lowcost"], lo_s, hi_s), lo_s, hi_s)
        result[name] = {
            "costs": {k: slices(t) for k, t in book.items()},
            "by_year_lowcost": by_year(book["lowcost"]),
        }
    result["_daily"] = daily
    return result


def crypto_verdicts(results: list[dict[str, Any]]) -> dict[str, Any]:
    names = ("adr_htf", "add_htf")
    family = [at.per_period_sharpe(r["_daily"][n]) for r in results for n in names]
    out: dict[str, Any] = {"family_per_day_sharpes": family}
    for r in results:
        for n in names:
            raw = n.replace("_htf", "_raw")
            p, base = r[n]["costs"], r[raw]["costs"]
            full = p["lowcost"]["full"]
            r[n]["dsr_lowcost_full"] = at.dsr(r["_daily"][n], family, N_TRIALS)
            r[n]["edge_vs_unfiltered"] = at.edge(r["_daily"][n], r["_daily"][raw], ANN, GO)
            checks = {
                "min_trades": full.get("trades", 0) >= GO["min_trades"],
                "min_sharpe": full["sharpe"] >= GO["min_sharpe"],
                "ci_excludes_zero": full["mean_ci95_bp"][0] > 0,
                "both_halves_positive": all(
                    p["lowcost"][h]["total_ret"] > 0 for h in ("half_1", "half_2")
                ),
                "min_dsr": (r[n]["dsr_lowcost_full"] or 0.0) >= GO["min_dsr"],
                "beats_unfiltered": full["sharpe"] > base["lowcost"]["full"]["sharpe"],
                "positive_at_2x_slippage": p["lowcost_2x"]["full"]["total_ret"] > 0,
            }
            out.setdefault(n, {})[r["symbol"]] = {"checks": checks, "go": all(checks.values())}
    for n in names:
        out[n]["pass"] = all(out[n][s]["go"] for s in SYMBOLS)
    return out


def run(root: Path = DATA) -> dict[str, Any]:
    spy, wf, family = spy_trials(root)
    spy_verdicts(spy, wf, family)
    crypto = [crypto_symbol(s, root) for s in SYMBOLS]
    cv = crypto_verdicts(crypto)
    for r in crypto:
        r.pop("_daily")
    x = spy["1x"]
    verdict = {
        "sr_close_confirm": "KEEP"
        if x["sr_bounce"]["pass"]
        else "KEEP-AS-FILTER"
        if x["mr_sr"]["pass"]
        else "DROP",
        "htf_trend": "KEEP-AS-FILTER"
        if any(x[n]["pass"] for n in ("mr_htf", "tr_htf"))
        or cv["adr_htf"]["pass"]
        or cv["add_htf"]["pass"]
        else "DROP",
    }
    return {
        "study": "srhtf",
        "prereg": "flow_signals.preregister_srhtf",
        "n_trials": N_TRIALS,
        "verdict": verdict,
        "spy": spy,
        "spy_family_per_day_sharpes": family,
        "crypto_verdicts": cv,
        "crypto": crypto,
    }


def main() -> None:
    report = run()
    Path("reports").mkdir(exist_ok=True)
    Path("reports/srhtf.json").write_text(
        json.dumps(report, indent=1, default=float), encoding="utf-8"
    )
    print(json.dumps(report["verdict"], indent=1))


if __name__ == "__main__":
    main()

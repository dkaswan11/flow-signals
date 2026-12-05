"""Evaluate the frozen finalists on discovery data (WF, nulls, DSR, PBO, lag, baselines, regimes).

    python scripts/startupio_evaluate.py            -> data\\startupio\\results\\evaluation.json
    python scripts/startupio_evaluate.py holdout    -> data\\startupio\\results\\holdout.json (ONCE)

The holdout command refuses to run before evaluation.json exists, and refuses a second run.
"""

from __future__ import annotations

import json
import sys
from typing import Any

import numpy as np

from flow_signals import preregister_startupio as P
from flow_signals.startupio import evaluate as ev
from flow_signals.startupio import grid, search, select
from flow_signals.validation import pbo_cscv

RESULTS = search.CACHE.parent
EVAL = RESULTS / "evaluation.json"
HOLD = RESULTS / "holdout.json"
PARTIAL = RESULTS / "eval_partial.json"


def is_stats(sm: select.ScopeMatrix, spec: tuple, k: int, ann: float) -> dict[str, Any]:
    i = select.index_of(sm, spec)
    rows = select.trades_of(sm, i)
    pn = sm.trade_pnl[rows] * k
    r = sm.trade_r[rows]
    x = sm.mat[i]
    eq = np.cumsum(x)
    wins, losses = pn[pn > 0], pn[pn <= 0]
    return {
        "trades": len(rows),
        "win_rate": round(float((pn > 0).mean()), 3) if len(pn) else 0.0,
        "net_bp_per_trade": round(float(pn.mean()) * 1e4, 2) if len(pn) else 0.0,
        "net_R_per_trade": round(float(r.mean()), 3) if len(r) else 0.0,
        "avg_win_bp": round(float(wins.mean()) * 1e4, 1) if len(wins) else 0.0,
        "avg_loss_bp": round(float(losses.mean()) * 1e4, 1) if len(losses) else 0.0,
        "profit_factor": round(float(wins.sum() / -losses.sum()), 3) if losses.sum() < 0 else None,
        "sharpe": round(select.sharpe(x, ann), 3),
        "max_dd": round(float((eq - np.maximum.accumulate(eq)).min()), 4),
        "exposure_trades_per_year": round(len(pn) / max(len(x) / ann, 1e-9), 1),
    }


def n_trials() -> int:
    man = json.loads((RESULTS / "manifest.json").read_text())
    evaluated = sum(len(search.stage_a_specs(tf, s)) * len(sy) for tf, sy, s in P.SCOPES.values())
    evaluated += man.get("stage_b_evaluated", 0) + man.get("author_evaluated", 0)
    return max(P.trial_count()["cumulative"], P.PRIOR_CUMULATIVE_TRIALS + evaluated)


def selection_decay(sa: select.ScopeMatrix, syms: tuple[str, ...], tf: str) -> dict[str, float]:
    lo, _ = ev.wf_range(syms, tf)
    pre = sa.mat[:, sa.days < lo].mean(axis=1)
    post = sa.mat[:, sa.days >= lo].mean(axis=1)
    return {
        "pos_before_wf": round(float((pre > 0).mean()), 3),
        "pos_in_wf": round(float((post > 0).mean()), 3),
        "pos_in_wf_given_pos_before": round(float((post[pre > 0] > 0).mean()), 3)
        if (pre > 0).any()
        else 0.0,
    }


def families(scope: str, sa: select.ScopeMatrix, sb: select.ScopeMatrix) -> dict[str, Any]:
    """Exit/management families on the first fold's top-K (chosen before the first WF block),
    scored over the walk-forward period: median net bp per trade, and the median increment vs
    the same entry's plain 2 ATR / 2R / 60 trade."""

    tf, syms, _ = P.SCOPES[scope]
    lo, hi = ev.wf_range(syms, tf)
    first_hi = grid.fold_ends(scope)[0]
    entries = select.top_k_entries(sa, first_hi, grid.ann_of(syms))
    base_v = ("exit", P.MGMT_BASE)
    fam: dict[str, list[float]] = {}
    inc: dict[str, list[float]] = {}
    for e in entries:
        base_spec = ("entry", tuple(e), base_v)
        if not select.has(sb, base_spec):
            continue
        _, base = ev.trade_stats(sb, base_spec, lo, hi, len(syms))
        for v in P.stage_b_variants(P.SCOPES[scope][2], grid.asset_of(syms)):
            spec = ("entry", tuple(e), v)
            if not select.has(sb, spec):
                continue
            n, mean = ev.trade_stats(sb, spec, lo, hi, len(syms))
            if n == 0:
                continue
            name = (
                v[1][0]
                if v[0] == "exit"
                else f"mgmt:{v[1][1]}:{v[1][2]}"
                if v[1][0] == "counter"
                else f"mgmt:confirm:{v[1][1]}"
            )
            fam.setdefault(name, []).append(mean)
            inc.setdefault(name, []).append(mean - base)
    return {
        k: {
            "median_bp": round(float(np.median(v)) * 1e4, 2),
            "median_vs_plain_bp": round(float(np.median(inc[k])) * 1e4, 2),
            "n": len(v),
        }
        for k, v in sorted(fam.items())
    }


def keep_checks(r: dict[str, Any], tf: str, scope_pick: bool) -> dict[str, bool]:
    lag = r["lag_bp_per_trade"]
    plateau = r.get("plateau")
    checks = {
        "train_trades": r["is"]["trades"] >= P.KEEP["min_train_trades"],
        "wf": r["wf"]["net_bp_per_trade"] > 0
        and r["wf"]["ci95_daily_bp"][0] > 0
        and r["wf"]["trades"] >= P.KEEP["min_oos_trades"],
        "dsr": r["dsr"] >= P.KEEP["min_dsr"],
        "null": r["null_p"] <= P.KEEP["max_null_p"],
        "lag": lag["1"] > 0 and lag["1"] >= P.KEEP["lag1_min_share"] * max(lag["0"], 1e-12),
        "baseline": r["baseline"]["real_total"] > r["baseline"]["random_p90"]
        and r["wf"]["net_bp_per_trade"] > r["baseline"]["trend_bp_per_trade"],
        "plateau": plateau is None or plateau >= P.KEEP["min_plateau_ratio"],
    }
    return {k: bool(v) for k, v in checks.items()}


def evaluate_row(
    row: ev.Row, sm: select.ScopeMatrix, wf: dict[str, Any], n_tr: int, var: float, null_p: float
) -> dict[str, Any]:
    ann = grid.ann_of(row.syms)
    x = select.series(sm, row.spec)
    out = {
        "name": row.name,
        "scope": row.scope,
        "spec": row.spec,
        "is": is_stats(sm, row.spec, len(row.syms), ann),
        "wf": wf,
        "dsr": round(ev.dsr(x.to_numpy(), n_tr, var), 4),
        "null_p": null_p,
        "lag_bp_per_trade": ev.lag_test(row),
        "baseline": ev.random_baseline(row),
        "plateau": ev.plateau(sm, row.spec, len(row.syms)) if row.spec[0] == "entry" else None,
        "regimes": ev.regimes(x, row.syms, row.timeframe),
    }
    out["dsr_bars"] = {str(b): out["dsr"] >= b for b in (0.80, 0.90, 0.95)}
    out["checks_pre_holdout"] = keep_checks(out, row.timeframe, row.spec[0] == "entry")
    return out


def author_rows(name: str) -> list[tuple[str, tuple]]:
    tf = grid.AUTHOR_SCOPES[name][0]
    rows = [
        ("R1 W3 (exit both pinks)", ("author", ("R1", 3), ("author_exit", "r1_both"))),
        ("R1b W3 (exit first pink)", ("author", ("R1", 3), ("author_exit", "r1b_first"))),
        ("R1 W3 his exit order", ("author", ("R1", 3), ("author_exit", "author_order"))),
        ("R2 W3 T3", ("author", ("R2", 3, 3), ("author_exit", "r1_both"))),
        ("R3 B10 D10 ER0.3", ("author", ("R3", 10, 10, 0.3), ("author_exit", "r1_both"))),
        ("R4 square invalidation", ("author", ("R4",), ("author_exit", "r1_both"))),
        ("R5 X0.5% top third", ("author", ("R5", 0.005, 2 / 3), ("author_exit", "r1_both"))),
    ]
    if tf == "1D":
        rows.append(("R1w W3 (weekly filter)", ("author", ("R1w", 3), ("author_exit", "r1_both"))))
    return rows


def author_wf(
    sm: select.ScopeMatrix, syms: tuple[str, ...], tf: str
) -> tuple[dict[str, Any], tuple | None]:
    ann = grid.ann_of(syms)
    segs, n_tr, pnl, picks = [], 0, 0.0, []
    blocks = P.WALK_FORWARD.get(ev.wf_key(syms, tf), [])
    for lo, hi in blocks:
        train_hi = (sm.days[sm.days < lo][-1]) if (sm.days < lo).any() else None
        s = select.window_sharpes(sm, None, train_hi, ann)
        c = select.trade_counts(sm, None, train_hi)
        ok = np.flatnonzero(c >= P.KEEP["min_train_trades"])
        m = select.day_mask(sm.days, lo, hi)
        if not len(ok) or s[ok].max() <= 0:
            segs.append(np.zeros(int(m.sum())))
            picks.append({"block": [lo, hi], "pick": None})
            continue
        i = ok[np.argmax(s[ok])]
        segs.append(sm.mat[i][m])
        n, mean = ev.trade_stats(sm, sm.specs[i], lo, hi, len(syms))
        n_tr += n
        pnl += mean * n
        picks.append({"block": [lo, hi], "pick": sm.specs[i], "trades": n})
    s = select.window_sharpes(sm, None, None, ann)
    c = select.trade_counts(sm, None, None)
    ok = np.flatnonzero(c >= P.KEEP["min_train_trades"])
    full = sm.specs[ok[np.argmax(s[ok])]] if len(ok) and s[ok].max() > 0 else None
    if not blocks:
        return {"picks": []}, full
    return ev.summarize(np.concatenate(segs), n_tr, pnl, ann) | {"picks": picks}, full


def main() -> int:
    n_tr = n_trials()
    report: dict[str, Any] = {"n_trials_cumulative": n_tr, "scopes": {}, "author": {}, "rows": []}
    if PARTIAL.exists():
        report = json.loads(PARTIAL.read_text(encoding="utf-8"))
    report.setdefault("finalists", [])
    finalists: list[dict[str, Any]] = report["finalists"]
    done = {r["name"] for r in report["rows"]}

    def save() -> None:
        PARTIAL.write_text(json.dumps(report, indent=1, default=str), encoding="utf-8")

    for scope, (tf, syms, side) in P.SCOPES.items():
        if scope in report["scopes"]:
            continue
        sa = grid.stage_a_matrix(scope)
        sb = grid.stage_b_matrix(scope, sa)
        ann = grid.ann_of(syms)
        var = ev.family_var([sa.mat, sb.mat])
        spec, tr_sr = select.pick(sa, sb, None, ann)
        info: dict[str, Any] = {
            "full_pick": spec,
            "full_pick_train_sharpe": round(tr_sr, 3),
            "pbo_stage_a": round(pbo_cscv(sa.mat.T, P.PBO_SPLITS)["pbo"], 3),
            "selection_decay": selection_decay(sa, syms, tf),
            "families_wf": families(scope, sa, sb),
            "n_stage_b_entries": len({select.spec_key(s[1]) for s in sb.specs}),
        }
        wf = ev.walk_forward_pick(scope, sa, sb)
        info["walk_forward"] = wf
        null = ev.best_of_n_null(
            [sa.mat, sb.mat],
            [select.trade_counts(sa, None, None), select.trade_counts(sb, None, None)],
            tr_sr,
            ann,
        )
        info["best_of_n_null"] = null
        report["scopes"][scope] = info
        print(scope, spec, tr_sr, null, flush=True)
        if spec is not None:
            row = ev.Row(f"{scope} pick", scope, syms, tf, side, tuple(spec))
            r = evaluate_row(row, sb, wf, n_tr, var, null["p"])
            report["rows"].append(r)
            finalists.append(
                {
                    "name": row.name,
                    "scope": scope,
                    "syms": syms,
                    "tf": tf,
                    "side": side,
                    "spec": spec,
                }
            )
        save()
    for name, (tf, syms) in grid.AUTHOR_SCOPES.items():
        sm = grid.author_matrix(name)
        rb = grid.author_matrix(name, central=True)
        ann = grid.ann_of(syms)
        var = ev.family_var([sm.mat, rb.mat])
        wf_r, full = author_wf(sm, syms, tf)
        report["author"][name] = {"r_family_wf": wf_r, "r_family_full_pick": full}
        named = author_rows(name) + ([("R-family pick", tuple(full))] if full is not None else [])
        for label, spec in named:
            row = ev.Row(f"{name} {label}", name, syms, tf, 1, spec)
            if row.name in done:
                continue
            real = select.sharpe(select.series(sm, spec).to_numpy(), ann)
            wf = (
                ev.fixed_oos(sm, spec, syms, tf)
                if name != "cr_1H"
                else {
                    "sharpe": 0.0,
                    "net_bp_per_trade": 0.0,
                    "ci95_daily_bp": [0.0, 0.0],
                    "trades": 0,
                }
            )
            null_p = ev.shuffled_null(row, real)
            r = evaluate_row(row, sm, wf, n_tr, var, null_p)
            if name == "cr_1H":
                r["exploratory"] = True
            report["rows"].append(r)
            finalists.append(
                {"name": row.name, "scope": name, "syms": syms, "tf": tf, "side": 1, "spec": spec}
            )
            print(
                row.name, r["is"]["net_bp_per_trade"], r["wf"].get("net_bp_per_trade"), flush=True
            )
            save()
    EVAL.write_text(json.dumps(report, indent=1, default=str), encoding="utf-8")
    return 0


def holdout() -> int:
    if not EVAL.exists():
        print("evaluation.json missing: run the evaluation first")
        return 2
    if HOLD.exists():
        print("holdout.json exists: the holdout is one-shot and was already scored")
        return 3
    rep = json.loads(EVAL.read_text(encoding="utf-8"))
    out = {}
    for f in rep["finalists"]:
        row = ev.Row(
            f["name"],
            f["scope"],
            tuple(f["syms"]),
            f["tf"],
            int(f["side"]),
            json.loads(json.dumps(f["spec"])),
        )
        row.spec = _tuplify(row.spec)
        out[f["name"]] = ev.holdout_row(row)
        print(f["name"], out[f["name"]], flush=True)
    HOLD.write_text(json.dumps(out, indent=1), encoding="utf-8")
    return 0


def _tuplify(x: Any) -> Any:
    return tuple(_tuplify(v) for v in x) if isinstance(x, list) else x


if __name__ == "__main__":
    sys.exit(holdout() if len(sys.argv) > 1 and sys.argv[1] == "holdout" else main())

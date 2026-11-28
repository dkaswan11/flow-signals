"""AI layer role (a) baseline: meta-filter over PB-TR candidates (preregister.META_FILTER).

Walk-forward by the CONFLUENCE blocks. For each block, fit on the candidate trades whose
sessions are in that block's train window, then re-run the test block with a playbook that
takes a candidate only if the model's p_win >= take_threshold. Filtering happens inside the
entry rule, so a skipped trade can free a later entry, exactly as it would live. If a train
window has fewer than min_train_trades candidates, the block runs unfiltered.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import numpy as np

from flow_signals.costs import us_equity
from flow_signals.intraday_backtest import run_backtest
from flow_signals.intraday_playbooks import Playbook, confluence_playbook
from flow_signals.metrics import block_bootstrap_ci
from flow_signals.preregister import CONFLUENCE, META_FILTER, STARTING_EQUITY, trial_count
from flow_signals.signals.gex import trailing_percentile
from flow_signals.studies.confluence_wf import sim_from_trades, walk_forward_blocks
from flow_signals.studies.kronos_keep import paired_edge
from flow_signals.validation import deflated_sharpe, return_moments

ANN = 252.0
TR_ITEMS = (
    "orb_break",
    "above_rising_vwap",
    "high_rvol",
    "cvd30_strong",
    "structure_up",
    "above_pdh_or_poc",
)
NUMERIC = ("tr_score", "mr_score", "vwap_z", "rvol", "cvd30_z", "atr_frac", "minutes", "ha_green")
CONTEXT = ("gex_pct", "vix_pct")
FEATURES = TR_ITEMS + NUMERIC + CONTEXT


def _num(x: Any) -> float:
    try:
        v = float(x)
    except (TypeError, ValueError):
        return 0.0
    return v if np.isfinite(v) else 0.0


def features_of(row: dict, ctx: dict) -> np.ndarray:
    """Feature vector for one candidate, known at the decision close (NaN -> 0)."""
    items = row.get("tr_items", {})
    close = _num(row.get("close"))
    vals = [float(bool(items.get(k, False))) for k in TR_ITEMS]
    vals += [
        _num(row.get("tr_score")),
        _num(row.get("mr_score")),
        _num(row.get("vwap_z")),
        _num(row.get("rvol")),
        _num(row.get("cvd30_z")),
        _num(row.get("atr5")) / close if close else 0.0,
        _num(row.get("_close_mod")),
        float(bool(row.get("ha_green", False))),
    ]
    vals += [_num(ctx.get("gex_pct", 0.5)), _num(ctx.get("vix_pct", 0.5))]
    return np.asarray(vals, dtype=float)


class Logit:
    """L2 logistic regression on standardized features, fitted by Newton's method."""

    def __init__(self, c: float) -> None:
        self.lam = 1.0 / c

    def fit(self, x: np.ndarray, y: np.ndarray) -> Logit:
        self.mu, self.sd = x.mean(0), x.std(0) + 1e-9
        z = np.column_stack([np.ones(len(x)), (x - self.mu) / self.sd])
        w = np.zeros(z.shape[1])
        reg = np.eye(len(w)) * self.lam
        reg[0, 0] = 0.0  # no penalty on the intercept
        for _ in range(50):
            p = 1.0 / (1.0 + np.exp(-z @ w))
            grad = z.T @ (p - y) + reg @ w
            hess = (z * (p * (1 - p))[:, None]).T @ z + reg
            step = np.linalg.solve(hess, grad)
            w -= step
            if np.abs(step).max() < 1e-8:
                break
        self.w = w
        return self

    def predict(self, x: np.ndarray) -> np.ndarray:
        z = np.column_stack([np.ones(len(x)), (x - self.mu) / self.sd])
        return 1.0 / (1.0 + np.exp(-z @ self.w))


class GBM:
    def __init__(self) -> None:
        from sklearn.ensemble import HistGradientBoostingClassifier

        self.model = HistGradientBoostingClassifier(
            max_depth=int(META_FILTER["gbm_max_depth"]),
            max_iter=int(META_FILTER["gbm_max_iter"]),
            learning_rate=float(META_FILTER["gbm_learning_rate"]),
            min_samples_leaf=int(META_FILTER["gbm_min_samples_leaf"]),
            random_state=int(META_FILTER["seed"]),
        )

    def fit(self, x: np.ndarray, y: np.ndarray) -> GBM:
        self.constant = None if len(set(y.tolist())) > 1 else float(y[0])
        if self.constant is None:
            self.model.fit(x, y)
        return self

    def predict(self, x: np.ndarray) -> np.ndarray:
        if self.constant is not None:
            return np.full(len(x), self.constant)
        return self.model.predict_proba(x)[:, 1]


MAKERS: dict[str, Callable[[], Any]] = {
    "meta_logit_tr": lambda: Logit(float(META_FILTER["logit_c"])),
    "meta_gbm_tr": GBM,
}


def add_context(prepared: Any) -> dict[str, dict]:
    """Per-session regime features: gex_pct as given, vix_pct = trailing-252 percentile of
    the prior-close VIX level (the pre-registered prior-session VIX percentile)."""
    sessions = [sd.session for sd in prepared.sessions]
    vix = np.array(
        [_num(sd.ctx.get("vix_prior_close", np.nan)) or np.nan for sd in prepared.sessions]
    )
    pct = trailing_percentile(vix, 252)
    return {
        s: {"gex_pct": _num(sd.ctx.get("gex_pct", 0.5)), "vix_pct": 0.5 if np.isnan(p) else p}
        for s, sd, p in zip(sessions, prepared.sessions, pct, strict=True)
    }


def recording_playbook(k: int, ctx: dict[str, dict]) -> Playbook:
    """PB-TR at k whose trade records carry the entry features (for training)."""
    base = confluence_playbook("tr", k)

    def entry(row: Any, prev: Any) -> tuple[bool, int, dict]:
        ok, score, items = base.entry(row, prev)
        sess = str(row.get("session"))
        return ok, score, {**items, "_x": features_of(row, ctx.get(sess, {})).tolist()}

    return Playbook(f"meta_candidates_k{k}", "tr", base.window, entry, "tr")


def filtered_playbook(k: int, ctx: dict[str, dict], model: Any, threshold: float) -> Playbook:
    base = confluence_playbook("tr", k)

    def entry(row: Any, prev: Any) -> tuple[bool, int, dict]:
        ok, score, items = base.entry(row, prev)
        if not ok:
            return False, score, items
        x = features_of(row, ctx.get(str(row.get("session")), {}))
        p = float(model.predict(x[None, :])[0])
        return p >= threshold, score, {**items, "p_win": p}

    return Playbook(f"meta_filtered_k{k}", "tr", base.window, entry, "tr")


def _xy(trades: list[dict]) -> tuple[np.ndarray, np.ndarray]:
    x = np.array([t["items"]["_x"] for t in trades], dtype=float)
    y = np.array([1.0 if t["net_pnl"] > 0 else 0.0 for t in trades])
    return x, y


def _cell(sim: Any) -> dict[str, Any]:
    ci = block_bootstrap_ci(np.asarray(sim.daily_net, float), STARTING_EQUITY, ANN)
    return {
        "trades": sim.n_trades,
        "gross_pnl": round(sim.gross_pnl, 2),
        "net_pnl": round(sim.net_pnl, 2),
        "sharpe": None
        if ci is None
        else [round(ci["value"], 3), round(ci["ci_low"], 3), round(ci["ci_high"], 3)],
    }


def run_on(prepared: Any) -> dict[str, Any]:
    cost = us_equity("SPY").at("1x")
    k = int(min(CONFLUENCE["k_grid"]))
    thr = float(META_FILTER["take_threshold"])
    ctx = add_context(prepared)
    sessions = [sd.session for sd in prepared.sessions]
    lo_span, hi_span = CONFLUENCE["walk_forward_train_start"], CONFLUENCE["walk_forward_end"]
    span = [s for s in sessions if lo_span <= s <= hi_span]
    lo, hi = CONFLUENCE["holdout"]
    hold = [s for s in sessions if lo <= s <= hi]
    blocks = walk_forward_blocks(sessions, CONFLUENCE)
    oos = [s for b in blocks for s in b["test"]]
    cands = run_backtest(prepared, recording_playbook(k, ctx), cost, sessions=span).trades
    unfiltered = [t for t in cands if t["session"] in set(oos)]
    base_sim = sim_from_trades(unfiltered, oos, STARTING_EQUITY)
    out: dict[str, Any] = {"unfiltered_candidates": _cell(base_sim), "k": k}
    series = {"unfiltered": np.asarray(base_sim.daily_net, float) / STARTING_EQUITY}
    for name, make in MAKERS.items():
        trades, notes = [], []
        for b in blocks:
            train = [t for t in cands if t["session"] in set(b["train"])]
            if len(train) < int(META_FILTER["min_train_trades"]):
                trades += [t for t in cands if t["session"] in set(b["test"])]
                notes.append(
                    {"test_start": b["test_start"], "unfiltered": True, "n_train": len(train)}
                )
                continue
            model = make().fit(*_xy(train))
            res = run_backtest(
                prepared, filtered_playbook(k, ctx, model, thr), cost, sessions=b["test"]
            )
            trades += res.trades
            notes.append(
                {"test_start": b["test_start"], "n_train": len(train), "n_taken": len(res.trades)}
            )
        sim = sim_from_trades(trades, oos, STARTING_EQUITY)
        series[name] = np.asarray(sim.daily_net, float) / STARTING_EQUITY
        out[name] = {**_cell(sim), "blocks": notes}
        final = make().fit(*_xy(cands))
        res = run_backtest(prepared, filtered_playbook(k, ctx, final, thr), cost, sessions=hold)
        out[name]["holdout"] = _cell(sim_from_trades(res.trades, hold, STARTING_EQUITY))
    moments = {n: return_moments(s) for n, s in series.items()}
    var = float(np.var([m["sr"] for m in moments.values()], ddof=1))
    edge_rule = {"block": 5, "reps": 2000, "ci_level": 0.95}
    for name in MAKERS:
        m = moments[name]
        edge = paired_edge(series[name], series["unfiltered"], ANN, edge_rule)
        dsr = deflated_sharpe(m["sr"], trial_count(), var, m["skew"], m["kurtosis"], m["n"])
        sharpe = out[name]["sharpe"][0] if out[name]["sharpe"] else -9.0
        ok = (
            sharpe >= float(META_FILTER["min_sharpe"])
            and edge["point"] >= float(META_FILTER["min_edge_vs_unfiltered"])
            and dsr >= float(META_FILTER["min_dsr"])
        )
        out[name].update(
            {"edge_vs_unfiltered": edge, "dsr": dsr, "verdict": "GO" if ok else "NO-GO"}
        )
    out["span"] = {"oos": [oos[0], oos[-1]], "holdout": [hold[0], hold[-1]] if hold else None}
    out["n_strategies_tried"] = trial_count()
    return out


def main() -> None:
    """Build the 5-min data once; run the Eclipse intraday proxy and the meta-filter."""
    from flow_signals.studies.eclipse_proxy import build_prepared, intraday

    base = Path("data/processed")
    prepared = build_prepared(base)
    proxy_path = Path("reports/eclipse_proxy.json")
    proxy = json.loads(proxy_path.read_text()) if proxy_path.exists() else {}
    proxy["intraday"] = intraday(base, prepared)
    proxy_path.write_text(json.dumps(proxy, indent=2, default=float), encoding="utf-8")
    meta = run_on(prepared)
    Path("reports/meta_filter.json").write_text(
        json.dumps(meta, indent=2, default=float), encoding="utf-8"
    )
    print(
        json.dumps(
            {
                "eclipse_intraday": proxy["intraday"]["walk_forward"],
                "meta": {
                    n: {k: meta[n][k] for k in ("trades", "net_pnl", "sharpe", "dsr", "verdict")}
                    for n in MAKERS
                },
            },
            indent=1,
            default=float,
        )[:4000]
    )


if __name__ == "__main__":
    main()

"""Confluence playbooks on SPY minute bars (docs/CONFLUENCE.md, preregister.CONFLUENCE).

Inputs (data/processed): spy_1m.parquet (required), vixy_1m.parquet and
intraday_context.parquet (optional). With no SPY minute file the study returns [] and
does nothing else. Every one of the 12 frozen configs is reported on the concatenated
walk-forward test blocks; the walk-forward pick (k chosen on each anchored train window by
net Sharpe at 1x costs) is reported per playbook and gate; baselines are daily
buy-and-hold, ORB-only and VWAP-fade-only. The holdout is run once, for the k picked on
everything before it. Costs at 1x and 2x slippage.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from flow_signals.assemble import build_report
from flow_signals.backtest import SimResult
from flow_signals.costs import us_equity
from flow_signals.features.intraday import build_features
from flow_signals.intraday_backtest import Prepared, prepare, run_backtest
from flow_signals.intraday_playbooks import (
    confluence_playbook,
    orb_only_playbook,
    vwap_fade_playbook,
)
from flow_signals.preregister import CONFLUENCE, STARTING_EQUITY, trial_count
from flow_signals.risk import RiskLimits
from flow_signals.signals.confluence import gate
from flow_signals.studies.confluence_wf import (
    ANN,
    buy_hold_sim,
    by_year,
    choose_k,
    daily_series,
    session_opens,
    sharpe_of,
    sim_from_trades,
    walk_forward_blocks,
)
from flow_signals.validation import dsr_for, pbo_cscv, placebo_gate_test, random_entry_baseline

DATA = Path("data/processed")
SLIPS = ("1x", "2x")
PLAYBOOKS = ("mr", "tr")
PBO_SPLITS = 16


def _load(base: Path) -> tuple[pd.DataFrame, pd.DataFrame | None, pd.DataFrame | None, dict]:
    bars = pd.read_parquet(base / "spy_1m.parquet")
    notes: dict[str, Any] = {}
    vixy = ctx = None
    if (base / "vixy_1m.parquet").exists():
        vixy = pd.read_parquet(base / "vixy_1m.parquet")
    else:
        notes["vixy"] = "vixy_1m.parquet absent: PB-MR item 6 (VIXY easing) counted as not met"
    if (base / "intraday_context.parquet").exists():
        ctx = pd.read_parquet(base / "intraday_context.parquet")
    else:
        notes["context"] = "intraday_context.parquet absent: gex/vix gates are off (no trades)"
    return bars, vixy, ctx, notes


def run(root: Path | None = None) -> list[dict[str, Any]]:
    base = root or DATA
    if not (base / "spy_1m.parquet").exists():
        return []
    bars, vixy, ctx, notes = _load(base)
    prepared = prepare(bars, build_features(bars, vixy), ctx)
    sessions = [sd.session for sd in prepared.sessions]
    blocks = walk_forward_blocks(sessions, CONFLUENCE)
    if not blocks:
        return []
    study = _Study(bars, prepared, blocks, notes)
    reports: list[dict[str, Any]] = []
    for slip in SLIPS:
        reports.extend(study.slip_reports(slip))
    return reports


class _Study:
    def __init__(self, bars: pd.DataFrame, prepared: Prepared, blocks: list[dict], notes: dict):
        self.bars = bars
        self.prepared = prepared
        self.blocks = blocks
        self.notes = notes
        self.oos = [s for b in blocks for s in b["test"]]
        all_sessions = [sd.session for sd in prepared.sessions]
        span_lo = str(CONFLUENCE["walk_forward_train_start"])
        span_hi = str(CONFLUENCE["walk_forward_end"])
        self.span = [s for s in all_sessions if span_lo <= s <= span_hi]
        lo, hi = CONFLUENCE["holdout"]
        self.holdout = [s for s in all_sessions if lo <= s <= hi]
        self.labels = {g: [gate(g, sd.ctx) for sd in prepared.sessions] for g in ("gex", "vix")}
        self.session_index = {s: i for i, s in enumerate(all_sessions)}
        self.opens = session_opens(bars)
        self.picks: dict[tuple[str, str], list[int]] = {}
        self.final_k: dict[tuple[str, str], int] = {}

    def _runs(self, cost) -> dict[tuple[str, int, str], Any]:
        return {
            (pb, int(k), g): run_backtest(
                self.prepared,
                confluence_playbook(pb, int(k)),
                cost,
                gate_name=g,
                sessions=self.span,
            )
            for pb in PLAYBOOKS
            for k in CONFLUENCE["k_grid"]
            for g in CONFLUENCE["gates"]
        }

    def _select(self, runs: dict) -> None:
        """Pick k per block from the 1x runs; reused unchanged at 2x."""

        for pb in PLAYBOOKS:
            for g in CONFLUENCE["gates"]:
                daily = {int(k): daily_series(runs[(pb, int(k), g)].daily) for k in self._grid()}
                self.picks[(pb, g)] = [
                    choose_k(daily, b["train"], self._grid()) for b in self.blocks
                ]
                # Holdout pick: everything before it, less the same one-session embargo.
                self.final_k[(pb, g)] = choose_k(daily, self.span[:-1], self._grid())

    @staticmethod
    def _grid() -> tuple[int, ...]:
        return tuple(int(k) for k in CONFLUENCE["k_grid"])

    def slip_reports(self, slip: str) -> list[dict[str, Any]]:
        cost = us_equity("SPY").at(slip)
        runs = self._runs(cost)
        if not self.picks:  # SLIPS starts with 1x, so k is chosen at 1x costs
            self._select(runs)
        fixed = {
            key: sim_from_trades(r.trades, self.oos, STARTING_EQUITY) for key, r in runs.items()
        }
        trial_srs, pbo = self._trial_stats(fixed)
        out = []
        for key, sim in fixed.items():
            extra = {"pbo": pbo, "dsr": dsr_for(_returns(sim), trial_srs), "split": "wf_oos"}
            extra.update(self._placebo(runs, key))
            out.append(self._report(f"conf_{key[0]}_k{key[1]}_{key[2]}", sim, cost, slip, extra))
        out.extend(self._walk_forward(runs, cost, slip, trial_srs, pbo))
        out.extend(self._baselines(cost, slip))
        out.extend(self._holdout(cost, slip, trial_srs))
        return out

    def _trial_stats(self, fixed: dict) -> tuple[list[float], dict]:
        mat = np.column_stack([_returns(sim) for sim in fixed.values()])
        srs = [float(c.mean() / c.std(ddof=1)) if c.std(ddof=1) > 0 else np.nan for c in mat.T]
        splits = PBO_SPLITS
        while splits > 2 and len(mat) // splits < 4:
            splits -= 2
        res = pbo_cscv(mat, n_splits=splits)
        pbo = {"pbo": res["pbo"], "n_splits": splits, "n_combinations": res["n_combinations"]}
        pbo["configs"] = [f"conf_{pb}_k{k}_{g}" for pb, k, g in fixed]
        return srs, pbo

    def _placebo(self, runs: dict, key: tuple[str, int, str]) -> dict[str, Any]:
        pb, k, g = key
        if g == "nogate":
            return {}
        ungated = daily_series(runs[(pb, k, "nogate")].daily).reindex(self.oos).fillna(0.0)
        labels = [self.labels[g][self.session_index[s]] for s in self.oos]
        return {"placebo_gate": placebo_gate_test(ungated.to_numpy(), labels, pb)}

    def _walk_forward(self, runs, cost, slip, trial_srs, pbo) -> list[dict[str, Any]]:
        out = []
        for (pb, g), picks in self.picks.items():
            trades = [
                t
                for block, k in zip(self.blocks, picks, strict=True)
                for t in runs[(pb, k, g)].trades
                if t["session"] in set(block["test"])
            ]
            sim = sim_from_trades(trades, self.oos, STARTING_EQUITY)
            blocks = [
                {"test_start": b["test_start"], "test_end": b["test_end"], "k": k}
                for b, k in zip(self.blocks, picks, strict=True)
            ]
            extra = {
                "split": "wf_oos_selected",
                "walk_forward_blocks": blocks,
                "dsr": dsr_for(_returns(sim), trial_srs),
                "pbo": pbo,
                "random_entries": random_entry_baseline(
                    self.bars, trades, cost, actual_net=sim.net_pnl
                ),
            }
            out.append(self._report(f"conf_{pb}_wf_{g}", sim, cost, slip, extra))
        return out

    def _baselines(self, cost, slip: str) -> list[dict[str, Any]]:
        out = []
        for pb in (orb_only_playbook(), vwap_fade_playbook()):
            res = run_backtest(self.prepared, pb, cost, gate_name="nogate", sessions=self.span)
            sim = sim_from_trades(res.trades, self.oos, STARTING_EQUITY)
            out.append(self._report(pb.name, sim, cost, slip, {"split": "wf_oos"}))
        if len(self.oos) >= 3:
            sim = buy_hold_sim(self.opens, self.oos, cost)
            extra = {"split": "wf_oos", "n_trades_unit": "position changes (daily simulate)"}
            out.append(self._report("baseline_buy_hold", sim, cost, slip, extra))
        return out

    def _holdout(self, cost, slip: str, trial_srs: list[float]) -> list[dict[str, Any]]:
        if not self.holdout:
            return []
        out = []
        for (pb, g), k in self.final_k.items():
            res = run_backtest(
                self.prepared, confluence_playbook(pb, k), cost, gate_name=g, sessions=self.holdout
            )
            sim = sim_from_trades(res.trades, self.holdout, STARTING_EQUITY)
            extra = {"split": "holdout", "k": k, "dsr": dsr_for(_returns(sim), trial_srs)}
            out.append(self._report(f"conf_{pb}_wf_{g}", sim, cost, slip, extra, self.holdout))
        return out

    def _report(
        self,
        strategy: str,
        sim: SimResult,
        cost,
        slip: str,
        extra: dict[str, Any],
        sessions: list[str] | None = None,
    ) -> dict[str, Any]:
        days = sessions if sessions is not None else self.oos
        split = extra["split"]
        risk = RiskLimits(
            max_position=1.0,
            daily_loss_frac=float(CONFLUENCE["daily_loss_frac"]),
            starting_equity=STARTING_EQUITY,
        )
        report = build_report(
            run_id=f"{strategy.replace('_', '-')}-{split.replace('_', '-')}-SPY-"
            f"{cost.venue}-slip{slip}",
            strategy=strategy,
            cost=cost,
            risk=risk,
            sim=sim,
            data_window={"start": days[0], "end": days[-1], "bar": "1m"},
            score=np.full(1, np.nan),
            forward=np.full(1, np.nan),
            ann_factor=ANN,
            assumptions=self._assumptions(sim, cost, slip, days, extra),
        )
        report["assumptions"]["verdict"] = _verdict(report, split)
        return report

    def _assumptions(self, sim, cost, slip, days, extra) -> dict[str, Any]:
        hold = buy_hold_sim(self.opens, days, cost) if len(days) >= 3 else None
        return {
            "research": True,
            "family": "confluence",
            "symbol": "SPY",
            "slippage_multiplier": slip,
            "long_flat": True,
            "params_fit_on": "k only, from preregister k_grid, per anchored train window by "
            "net Sharpe at 1x costs; every other constant frozen in preregister.CONFLUENCE",
            "n_strategies_tried": trial_count(),
            "n_confluence_configs": len(PLAYBOOKS)
            * len(CONFLUENCE["k_grid"])
            * len(CONFLUENCE["gates"]),
            "n_trades_unit": "round trips",
            "timing": "decide at a 5-min close, fill at the next 1-min open; stops and targets "
            "on the 1-min path, stop first on a same-minute tie at stop - stop_extra_bp",
            "sizing": "risk_per_trade_frac x equity x size multiplier / stop distance, cap 1x",
            "by_year": by_year(sim),
            "baseline_buy_hold": None
            if hold is None
            else {"net_pnl": float(hold.net_pnl), "sharpe": sharpe_of(hold)},
            "data_notes": self.notes,
            **extra,
        }


def _verdict(report: dict[str, Any], split: str) -> str:
    where = "holdout" if split == "holdout" else "walk-forward out-of-sample"
    sharpe, net = report["sharpe"], report["net_pnl"]
    if sharpe is None:
        return f"too few {where} days to estimate a Sharpe"
    if net > 0 and sharpe["ci_low"] > 0:
        return f"{where} net is positive and the Sharpe interval is above zero"
    if net > 0:
        return f"{where} net is positive but the Sharpe interval includes zero or worse"
    return f"no profit after costs {where}"


def _returns(sim: SimResult) -> np.ndarray:
    return np.asarray(sim.daily_net, dtype=float) / STARTING_EQUITY

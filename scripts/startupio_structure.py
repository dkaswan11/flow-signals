"""Signal-structure checks on the Startup.io exports, run BEFORE the preregistration freeze.

Uses bar timing, price location and indicator values only; no forward returns are computed.

    python scripts/startupio_structure.py   ->  data\\startupio\\results\\structure.json
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

from flow_signals.startupio import load

OUT = load.DATA_DIR / "results" / "structure.json"
WARMUP = 250
WINDOWS = (3, 5, 10)


def live_state(on: np.ndarray, off: np.ndarray) -> np.ndarray:
    s = np.zeros(len(on), dtype=np.int8)
    cur = 0
    for i in range(len(on)):
        if on[i]:
            cur = 1
        elif off[i]:
            cur = 0
        s[i] = cur
    return s


def polarity(f: pd.DataFrame) -> dict[str, float]:
    d = f["flow_value"].diff()
    out = {}
    for col in ("neg_cross", "pos_cross", "cont_up", "cont_down", "white_bull", "white_bear"):
        m = f[col] == 1
        out[f"{col}_fv_rising"] = round(float((d[m] > 0).mean()), 3) if m.any() else float("nan")
    return out


def range_position(f: pd.DataFrame) -> dict[str, float]:
    lo = f["low"].rolling(20).min()
    hi = f["high"].rolling(20).max()
    pos = (f["close"] - lo) / (hi - lo)
    cols = (
        "up_square",
        "down_square",
        "up_triangle",
        "down_triangle",
        "up_circle",
        "down_circle",
        "overbought",
        "oversold",
        "xbar1_up",
        "xbar1_down",
    )
    return {c: round(float(pos[f[c] == 1].median()), 3) for c in cols if (f[c] == 1).any()}


def pivot_stamp(f: pd.DataFrame, col: str, use_low: bool) -> dict[str, object]:
    """Share of signal bars whose low (high) is the extreme of a CENTERED window [t-m, t+m]
    (needs m future bars: retroactive stamp) vs a random-bar base rate; plus where the extreme
    of [t-10, t+10] sits relative to the signal bar."""

    x = (f["low"] if use_low else -f["high"]).to_numpy()
    idx = np.flatnonzero(f[col].to_numpy() == 1)
    idx = idx[(idx >= 10) & (idx < len(x) - 10)]
    rng = np.random.default_rng(5)
    base_idx = rng.choice(np.arange(10, len(x) - 10), size=2000, replace=False)
    out: dict[str, object] = {"n": int(len(idx))}
    for m in WINDOWS:

        def share(ii: np.ndarray, m: int = m) -> float:
            hits = [x[i] <= x[i - m : i + m + 1].min() + 1e-12 for i in ii]
            return round(float(np.mean(hits)), 3) if len(hits) else float("nan")

        def past(ii: np.ndarray, m: int = m) -> float:
            hits = [x[i] <= x[i - m : i + 1].min() + 1e-12 for i in ii]
            return round(float(np.mean(hits)), 3) if len(hits) else float("nan")

        out[f"centered_{m}"] = share(idx)
        out[f"centered_{m}_base"] = share(base_idx)
        out[f"past_only_{m}"] = past(idx)
    offs = [int(np.argmin(x[i - 10 : i + 11])) - 10 for i in idx]
    out["extreme_offset_hist"] = {
        str(k): int(v) for k, v in zip(*np.unique(offs, return_counts=True), strict=True)
    }
    return out


def support_offset(f: pd.DataFrame) -> dict[str, object]:
    ds = f["dyn_support"].to_numpy()
    lo = f["low"].to_numpy()
    idx = np.flatnonzero(f["cont_up"].to_numpy() == 1)
    idx = idx[(idx >= 15) & (idx < len(lo) - 15)]
    changed = np.flatnonzero(np.r_[False, np.abs(np.diff(np.nan_to_num(ds))) > 1e-9])
    match = []
    for i in idx:
        cand = {k: abs(lo[i + k] - ds[i]) for k in range(-15, 1)}
        k = min(cand, key=lambda k: cand[k])
        match.append((k, cand[k] / ds[i] if ds[i] else np.nan))
    ks = [k for k, rel in match if rel < 1e-4]
    return {
        "cont_up_bars": int(len(idx)),
        "support_changes_on_cont_up": int(
            len(set(changed) & set(np.flatnonzero(f["cont_up"] == 1)))
        ),
        "support_changes_total": int(len(changed)),
        "support_equals_a_low_within_15_bars_before": round(len(ks) / max(len(idx), 1), 3),
        "offset_of_equal_low": {str(k): ks.count(k) for k in sorted(set(ks))},
        "median_gap_ds_vs_low_t_pct": round(
            float(np.nanmedian((ds[idx] - lo[idx]) / lo[idx] * 100)), 3
        ),
    }


def overlap(f: pd.DataFrame) -> dict[str, float]:
    bravo = live_state(f["cont_up"].to_numpy() == 1, f["cont_down"].to_numpy() == 1)
    echo = live_state(f["neg_cross"].to_numpy() == 1, f["pos_cross"].to_numpy() == 1)
    states = pd.DataFrame(
        {
            "bravo_blue_live": bravo,
            "echo_bull_live": echo,
            "fv_pos": (f["flow_value"] > 0).astype(int),
            "mountain_ge3": (f["flow_level"] >= 3).astype(int),
            "mountain_gt0": (f["flow_level"] > 0).astype(int),
            "above_dyn_support": (f["close"] > f["dyn_support"]).astype(int),
        }
    )
    c = states.corr()
    out = {
        f"{a}~{b}": round(float(c.loc[a, b]), 3)
        for i, a in enumerate(c.columns)
        for b in c.columns[i + 1 :]
    }
    ev = {k: np.flatnonzero(f[k].to_numpy() == 1) for k in ("cont_up", "neg_cross", "white_bull")}
    for a, b in (("cont_up", "neg_cross"), ("white_bull", "neg_cross"), ("cont_up", "white_bull")):
        near = [np.min(np.abs(ev[b] - i)) <= 3 for i in ev[a]] if len(ev[b]) else []
        out[f"{a}_within3_{b}"] = round(float(np.mean(near)), 3) if near else float("nan")
    lvl = f["flow_level"]
    spread = f.groupby(lvl)["flow_value"].quantile([0.1, 0.9]).unstack()
    out["fv_p10_p90_by_level"] = {
        int(k): [round(v[0.1], 1), round(v[0.9], 1)] for k, v in spread.iterrows()
    }
    return out


def main() -> int:
    report = {}
    for sym, tf in load.FILES:
        f = load.load(sym, tf).frame.iloc[WARMUP:].reset_index(drop=True)
        report[f"{sym}_{tf}"] = {
            "polarity": polarity(f),
            "range_position_median": range_position(f),
            "pivot_cont_up": pivot_stamp(f, "cont_up", True),
            "pivot_cont_down": pivot_stamp(f, "cont_down", False),
            "pivot_up_triangle": pivot_stamp(f, "up_triangle", True),
            "pivot_down_triangle": pivot_stamp(f, "down_triangle", False),
            "pivot_white_bull": pivot_stamp(f, "white_bull", True),
            "dynamic_support": support_offset(f),
            "overlap": overlap(f),
        }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(report, indent=1, default=str), encoding="utf-8")
    print(json.dumps(report["SPY_1D"], indent=1, default=str))
    return 0


if __name__ == "__main__":
    sys.exit(main())

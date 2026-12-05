"""Grid evaluation with an on-disk cache (data\\startupio\\results\\cache\\, one file per chunk).

A chunk is one instrument x timeframe x side x list of specs. Its key is a hash of the inputs, so a
restart skips finished chunks. Only discovery bars are ever simulated here (the holdout is cut off
before the engine sees it).
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from flow_signals import preregister_startupio as P
from flow_signals.startupio import atoms, engine, load

CACHE = load.DATA_DIR / "results" / "cache"


@dataclass
class Window:
    bars: atoms.Bars
    start: int
    end: int
    days: np.ndarray


_BARS: dict[tuple[str, str], atoms.Bars] = {}


def bars_for(symbol: str, timeframe: str) -> atoms.Bars:
    key = (symbol, timeframe)
    if key not in _BARS:
        _BARS[key] = atoms.from_export(load.load(symbol, timeframe))
    return _BARS[key]


def split_key(symbol: str, timeframe: str) -> str:
    return f"{'cr' if symbol in load.CRYPTO else 'eq'}_{timeframe}"


def discovery(symbol: str, timeframe: str) -> Window:
    b = bars_for(symbol, timeframe)
    sp = P.SPLITS[split_key(symbol, timeframe)]
    start = P.WARMUP_BARS
    if sp["start"]:
        start = max(start, int(np.searchsorted(b.day, sp["start"])))
    end = int(np.searchsorted(b.day, sp["discovery_end"], side="right"))
    days = np.unique(b.day[start:end])
    return Window(b, start, end, days)


def holdout(symbol: str, timeframe: str) -> Window:
    b = bars_for(symbol, timeframe)
    lo, hi = P.SPLITS[split_key(symbol, timeframe)]["holdout"]
    start = int(np.searchsorted(b.day, lo))
    end = int(np.searchsorted(b.day, hi, side="right"))
    return Window(b, start, end, np.unique(b.day[start:end]))


def signal_for(b: atoms.Bars, spec: tuple) -> np.ndarray:
    if spec[0] == "author":
        return atoms.author_signal(b, spec[1])
    return atoms.entry_signal(b, spec[1])


def exit_for(spec: tuple) -> tuple[tuple | None, tuple | None]:
    """(exit_spec, mgmt) for a spec: ('entry'|'author', entry, variant)."""

    variant = spec[2]
    if variant[0] == "exit":
        return variant[1], None
    if variant[0] == "mgmt":
        return None, variant[1]
    if variant[0] == "author_exit":
        return ("signal", variant[1]), None
    raise ValueError(variant)


def run_spec(
    w: Window,
    side: int,
    spec: tuple,
    delay: int = 0,
    cost_mult: float = 1.0,
    retail: bool = False,
    at_close: bool = False,
) -> tuple[np.ndarray, list[engine.Trade]]:
    b = w.bars
    sig = signal_for(b, spec).copy()
    sig[: w.start] = False
    sig[w.end :] = False
    ex, mg = exit_for(spec)
    cost = engine.costs_for(b, side, cost_mult, retail)
    trades, pnl = engine.simulate(b, sig, side, ex, mg, cost, delay, w.end, at_close)
    d = pd.Series(pnl[w.start : w.end]).groupby(b.day[w.start : w.end]).sum()
    return d.reindex(w.days).fillna(0.0).to_numpy(), trades


def chunk_key(symbol: str, timeframe: str, side: int, specs: list[tuple], tag: str) -> str:
    payload = json.dumps([symbol, timeframe, side, tag, specs], default=str)
    return hashlib.sha256(payload.encode()).hexdigest()[:20]


def evaluate_chunk(symbol: str, timeframe: str, side: int, specs: list[tuple], tag: str) -> Path:
    key = chunk_key(symbol, timeframe, side, specs, tag)
    path = CACHE / f"{tag}_{symbol}_{timeframe}_{side:+d}_{key}.npz"
    if path.exists():
        return path
    w = discovery(symbol, timeframe)
    mat = np.zeros((len(specs), len(w.days)), dtype=np.float32)
    rows: list[tuple[int, int, float, float]] = []
    day_index = {d: i for i, d in enumerate(w.days)}
    for k, spec in enumerate(specs):
        daily, trades = run_spec(w, side, spec)
        mat[k] = daily
        rows += [(k, day_index[w.bars.day[t.entry]], t.pnl, t.r) for t in trades]
    arr = np.array(rows, dtype=np.float64).reshape(-1, 4)
    CACHE.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp.npz")
    np.savez_compressed(
        tmp,
        mat=mat,
        days=w.days.astype(str),
        trades=arr,
        specs=np.array([json.dumps(s, default=str) for s in specs]),
    )
    tmp.replace(path)
    return path


def load_chunk(path: Path) -> dict[str, Any]:
    z = np.load(path, allow_pickle=False)
    return {k: z[k] for k in z.files}


def stage_a_specs(timeframe: str, side: int) -> list[tuple]:
    entries = P.long_entries(timeframe) if side == 1 else P.short_entries()
    return [("entry", e, ("exit", P.STAGE_A_EXIT)) for e in entries]


def stage_b_specs(entries: list[tuple], side: int, asset: str) -> list[tuple]:
    return [("entry", e, v) for e in entries for v in P.stage_b_variants(side, asset)]


def author_specs(timeframe: str) -> list[tuple]:
    out = []
    for cfg in P.author_configs(timeframe):
        out.append(("author", cfg[:-1], ("author_exit", cfg[-1])))
    return out


def author_central_specs(asset: str) -> list[tuple]:
    return [
        ("author", e[:-1], v)
        for e in P.central_author_entries()
        for v in P.stage_b_variants(1, asset)
    ]

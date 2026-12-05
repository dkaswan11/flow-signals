"""Deterministic chunk layout for the frozen grid, shared by the runner and the evaluation."""

from __future__ import annotations

from pathlib import Path

import pandas as pd

from flow_signals import preregister_startupio as P
from flow_signals.startupio import search, select

STAGE_B_CHUNK = 5
AUTHOR_SCOPES = {
    "eq_1D": ("1D", P.EQUITIES),
    "cr_1D": ("1D", P.CRYPTO),
    "eq_1H": ("1H", P.EQUITIES),
    "cr_1H": ("1H", P.CRYPTO),
}


def asset_of(syms: tuple[str, ...]) -> str:
    return "cr" if syms == P.CRYPTO else "eq"


def ann_of(syms: tuple[str, ...]) -> float:
    return P.ANN[asset_of(syms)]


def chunk_path(sym: str, tf: str, side: int, specs: list[tuple], tag: str) -> Path:
    key = search.chunk_key(sym, tf, side, specs, tag)
    return search.CACHE / f"{tag}_{sym}_{tf}_{side:+d}_{key}.npz"


def stage_a_matrix(scope: str) -> select.ScopeMatrix:
    tf, syms, side = P.SCOPES[scope]
    specs = search.stage_a_specs(tf, side)
    return select.combine({s: [chunk_path(s, tf, side, specs, "A")] for s in syms})


def fold_ends(scope: str) -> list[str | None]:
    tf, syms, _ = P.SCOPES[scope]
    key = f"{asset_of(syms)}_{tf}"
    ends: list[str | None] = [
        (pd.Timestamp(lo) - pd.Timedelta(days=1)).strftime("%Y-%m-%d")
        for lo, _hi in P.WALK_FORWARD[key]
    ]
    return [*ends, None]


def stage_b_entries(scope: str, sa: select.ScopeMatrix | None = None) -> list[tuple]:
    tf, syms, _ = P.SCOPES[scope]
    sa = sa or stage_a_matrix(scope)
    seen: dict[str, tuple] = {}
    for hi in fold_ends(scope):
        for e in select.top_k_entries(sa, hi, ann_of(syms)):
            seen.setdefault(select.spec_key(e), tuple(e))
    return list(seen.values())


def stage_b_chunks(scope: str, entries: list[tuple]) -> list[list[tuple]]:
    _tf, syms, side = P.SCOPES[scope]
    return [
        search.stage_b_specs(entries[k : k + STAGE_B_CHUNK], side, asset_of(syms))
        for k in range(0, len(entries), STAGE_B_CHUNK)
    ]


def stage_b_matrix(scope: str, sa: select.ScopeMatrix | None = None) -> select.ScopeMatrix:
    tf, syms, side = P.SCOPES[scope]
    chunks = stage_b_chunks(scope, stage_b_entries(scope, sa))
    return select.combine({s: [chunk_path(s, tf, side, c, "B") for c in chunks] for s in syms})


def author_matrix(name: str, central: bool = False) -> select.ScopeMatrix:
    tf, syms = AUTHOR_SCOPES[name]
    if central:
        specs = search.author_central_specs(asset_of(syms))
        return select.combine({s: [chunk_path(s, tf, 1, specs, "RB")] for s in syms})
    specs = search.author_specs(tf)
    return select.combine({s: [chunk_path(s, tf, 1, specs, "R")] for s in syms})

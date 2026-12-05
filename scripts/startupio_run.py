"""Run the frozen grid in resumable chunks (cache: data\\startupio\\results\\cache\\).

python scripts/startupio_run.py stage_a
python scripts/startupio_run.py stage_b     # needs stage_a; entries = union of top-K per fold
python scripts/startupio_run.py author
"""

from __future__ import annotations

import json
import sys
import time
from multiprocessing import Pool
from pathlib import Path

import pandas as pd

from flow_signals import preregister_startupio as P
from flow_signals.startupio import search, select

WORKERS = 7
STAGE_B_CHUNK = 5
MANIFEST = search.CACHE.parent / "manifest.json"


def _job(args: tuple) -> str:
    sym, tf, side, specs, tag = args
    t = time.time()
    path = search.evaluate_chunk(sym, tf, side, specs, tag)
    return f"{path.name} {len(specs)} specs {time.time() - t:.0f}s"


def run(jobs: list[tuple]) -> list[str]:
    with Pool(WORKERS) as pool:
        out = []
        for msg in pool.imap_unordered(_job, jobs):
            print(msg, flush=True)
            out.append(msg)
    return out


def chunk_path(sym: str, tf: str, side: int, specs: list[tuple], tag: str) -> Path:
    key = search.chunk_key(sym, tf, side, specs, tag)
    return search.CACHE / f"{tag}_{sym}_{tf}_{side:+d}_{key}.npz"


def stage_a_jobs() -> list[tuple]:
    jobs = []
    for _scope, (tf, syms, side) in P.SCOPES.items():
        specs = search.stage_a_specs(tf, side)
        jobs += [(s, tf, side, specs, "A") for s in syms]
    return jobs


def stage_a_matrix(scope: str) -> select.ScopeMatrix:
    tf, syms, side = P.SCOPES[scope]
    specs = search.stage_a_specs(tf, side)
    return select.combine({s: [chunk_path(s, tf, side, specs, "A")] for s in syms})


def fold_ends(scope: str) -> list[str | None]:
    tf, syms, _ = P.SCOPES[scope]
    key = ("cr" if syms == P.CRYPTO else "eq") + f"_{tf}"
    ends: list[str | None] = []
    for lo, _hi in P.WALK_FORWARD[key]:
        ends.append((pd.Timestamp(lo) - pd.Timedelta(days=1)).strftime("%Y-%m-%d"))
    return [*ends, None]


def stage_b_entries(scope: str) -> list[list]:
    tf, syms, _ = P.SCOPES[scope]
    sa = stage_a_matrix(scope)
    ann = P.ANN["cr" if syms == P.CRYPTO else "eq"]
    seen: dict[str, list] = {}
    for hi in fold_ends(scope):
        for e in select.top_k_entries(sa, hi, ann):
            seen.setdefault(select.spec_key(e), e)
    return list(seen.values())


def stage_b_jobs() -> tuple[list[tuple], dict[str, int]]:
    jobs, counts = [], {}
    for scope, (tf, syms, side) in P.SCOPES.items():
        asset = "cr" if syms == P.CRYPTO else "eq"
        entries = stage_b_entries(scope)
        counts[scope] = len(entries)
        for k in range(0, len(entries), STAGE_B_CHUNK):
            specs = search.stage_b_specs(
                [tuple(e) for e in entries[k : k + STAGE_B_CHUNK]], side, asset
            )
            jobs += [(s, tf, side, specs, "B") for s in syms]
    return jobs, counts


def author_jobs() -> list[tuple]:
    jobs = []
    for tf in ("1D", "1H"):
        for s in P.EQUITIES + P.CRYPTO:
            asset = "cr" if s in P.CRYPTO else "eq"
            jobs.append((s, tf, 1, search.author_specs(tf), "R"))
            jobs.append((s, tf, 1, search.author_central_specs(asset), "RB"))
    return jobs


def main(argv: list[str]) -> int:
    cmd = argv[1] if len(argv) > 1 else "stage_a"
    t = time.time()
    manifest = json.loads(MANIFEST.read_text()) if MANIFEST.exists() else {}
    if cmd == "stage_a":
        run(stage_a_jobs())
    elif cmd == "stage_b":
        jobs, counts = stage_b_jobs()
        manifest["stage_b_entries"] = counts
        manifest["stage_b_evaluated"] = sum(len(j[3]) for j in jobs)
        run(jobs)
    elif cmd == "author":
        jobs = author_jobs()
        manifest["author_evaluated"] = sum(len(j[3]) for j in jobs)
        run(jobs)
    manifest[f"{cmd}_seconds"] = round(time.time() - t)
    MANIFEST.parent.mkdir(parents=True, exist_ok=True)
    MANIFEST.write_text(json.dumps(manifest, indent=1))
    print(json.dumps(manifest))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))

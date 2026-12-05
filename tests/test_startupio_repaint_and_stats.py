"""Repaint check on synthetic exports; null, DSR and bootstrap helpers against known values."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import numpy as np

from flow_signals.startupio import evaluate as ev
from flow_signals.startupio import load
from test_startupio_load import HEADER, row


def _mod():
    path = Path(__file__).parents[1] / "scripts" / "startupio_repaint_check.py"
    spec = importlib.util.spec_from_file_location("repaint", path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _write(p: Path, lines: list[str]) -> Path:
    p.write_text("\n".join([HEADER, *lines]) + "\n", encoding="utf-8")
    return p


def test_repaint_check_flags_late_appearing_signals(tmp_path: Path) -> None:
    old = _write(tmp_path / "old.csv", [row("2026-01-02"), row("2026-01-05"), row("2026-01-06")])
    new = _write(
        tmp_path / "new.csv",
        [
            row("2026-01-02", cont_up=1),
            row("2026-01-05"),
            row("2026-01-06", neg_cross=1),
            row("2026-01-07"),
        ],
    )
    mod = _mod()
    table, changed = mod.compare(old, new)
    t = table.set_index("signal")
    assert (
        changed
        and t.loc["cont_up", "late_appearing"] == 1
        and t.loc["cont_up", "verdict"] == "REPAINTS"
    )
    assert t.loc["neg_cross", "bars_differ"] == 0
    assert t.loc["cont_up", "bars_compared"] == 2
    assert mod.main(["x", str(old), str(new)]) == 1
    assert mod.main(["x", str(old), str(old)]) == 0
    assert set(load.FLAGS) <= set(t.index)


def test_best_of_n_null_is_conservative_for_noise() -> None:
    rng = np.random.default_rng(0)
    mats = [rng.normal(0, 0.01, size=(40, 500))]
    counts = [np.full(40, 100)]
    sd = mats[0].std(axis=1, ddof=1)
    real = float((mats[0].mean(axis=1) / sd).max() * np.sqrt(252))
    out = ev.best_of_n_null(mats, counts, real, 252.0)
    assert out["p"] > 0.05 and out["n_configs"] == 40


def test_boot_ci_brackets_the_mean_and_dsr_penalises_trials() -> None:
    rng = np.random.default_rng(1)
    x = rng.normal(0.001, 0.01, 1000)
    lo, hi = ev.boot_ci(x)
    assert lo < x.mean() < hi
    assert ev.dsr(x, 1, 0.0) > ev.dsr(x, 50_000, 0.002)

"""Loader by position: the second "X Bar 2 Up" header must land in xbar2_down."""

from __future__ import annotations

from pathlib import Path

import pytest

from flow_signals.startupio import load

HEADER = (
    "time,open,high,low,close,Continuation Up Signal,Continuation Down Signal,Up Triangle,"
    "Down Triangle,Up Square,Down Square,Down Circle,Up Circle,Overbought Signal,Oversold Signal,"
    "X Bar 1 Up,X Bar 2 Up,X Bar 1 Down,X Bar 2 Up,Dynamic Support,Dynamic Resistance,"
    "Bullish White Diamond,Bearish White Diamond,Volume,Flow Value,Positive Cross Event,"
    "Negative Cross Event,Flow Level"
)


def row(day: str, **flags: int) -> str:
    vals = {c: "0" for c in load.COLUMNS}
    vals.update(time=day, open="10", high="11", low="9", close="10.5", volume="100")
    vals.update(dyn_support="", dyn_resistance="", flow_value="")
    vals.update({k: str(v) for k, v in flags.items()})
    return ",".join(vals[c] for c in load.COLUMNS)


def write(tmp: Path, name: str, lines: list[str]) -> Path:
    p = tmp / name
    p.write_text("\n".join([HEADER, *lines]) + "\n", encoding="utf-8")
    return p


def test_duplicate_header_resolves_to_x_bar_2_down(tmp_path: Path) -> None:
    p = write(tmp_path, "a.csv", [row("2026-01-02", xbar2_down=1), row("2026-01-05", xbar2_up=1)])
    f = load.read_positional(p)
    assert len(f.columns) == 28 and list(f.columns) == list(load.COLUMNS)
    assert f["xbar2_down"].tolist() == [1, 0] and f["xbar2_up"].tolist() == [0, 1]
    assert f["flow_value"].isna().all() and f["dyn_support"].isna().all()


def test_wrong_column_count_is_refused(tmp_path: Path) -> None:
    p = tmp_path / "b.csv"
    p.write_text(HEADER + ",extra\n" + row("2026-01-02") + ",0\n", encoding="utf-8")
    with pytest.raises(ValueError, match="28 columns"):
        load.read_positional(p)


def test_load_sorts_and_parses_hourly_time(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    lines = [row("2026-01-02T10:30:00-05:00"), row("2026-01-02T09:30:00-05:00", neg_cross=1)]
    write(tmp_path, "BATS_SPY_1H.csv", lines)
    ex = load.load("SPY", "1H", tmp_path)
    assert ex.frame["time"].dt.hour.tolist() == [9, 10]
    assert ex.frame["neg_cross"].tolist() == [1, 0] and ex.frame["session"].iloc[0] == "2026-01-02"


def test_duplicate_timestamps_are_refused(tmp_path: Path) -> None:
    write(tmp_path, "BATS_SPY_1D.csv", [row("2026-01-02"), row("2026-01-02")])
    with pytest.raises(ValueError, match="duplicate"):
        load.load("SPY", "1D", tmp_path)

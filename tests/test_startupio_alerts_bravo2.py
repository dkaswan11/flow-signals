"""BRAVO2 relay alerts (docs/STARTUPIO_ALERTS.md): an alert message can use only a script's
first 20 plots, so a relay indicator re-plots Bravo's late plots and a second alert (BRAVO2)
carries them. Fixtures are the real NVDA records of Dec 7-9 and variants of them."""

from __future__ import annotations

import csv
import json
from datetime import datetime
from pathlib import Path

import pytest

from flow_signals.startupio import alerts, atoms, load
from test_startupio_alerts import ING, export_row, script, stocks_dir

FIX = Path(__file__).parent / "fixtures" / "startupio_alerts" / "bravo2"
DEC7 = datetime.fromisoformat("2026-12-07T17:00:00-05:00")
DEC8 = datetime.fromisoformat("2026-12-08T17:00:00-05:00")
DEC9 = datetime.fromisoformat("2026-12-09T17:00:00-05:00")
DR = "146.72861628138529"


def fx(*ids: str) -> list[dict]:
    rows = [json.loads(x) for p in sorted(FIX.glob("*.jsonl")) for x in p.read_text().splitlines()]
    return [r for i in ids for r in rows if r["id"] == i]


def body(mid: str) -> str:
    return fx(mid)[0]["body"]


def stocks(tmp: Path, through_dec7: bool) -> Path:
    d = stocks_dir(tmp)
    if through_dec7:
        with (d / "BATS_NVDA, 1D.csv").open("a", encoding="utf-8") as fh:
            fh.write(",".join(export_row("2026-12-07", 104.0)) + "\n")
    return d


def ingest(
    tmp: Path, *ids: str, now: datetime = DEC8, through_dec7: bool = True
) -> tuple[int, dict, list[dict]]:
    inbox = tmp / "inbox"
    inbox.mkdir()
    (inbox / "gmail_20261210T1037.jsonl").write_text(
        "".join(json.dumps(m) + "\n" for m in fx(*ids)), encoding="utf-8"
    )
    code = ING.run(inbox, tmp / "out", tmp / "drop", stocks(tmp, through_dec7), now, ("NVDA",))
    status = json.loads((tmp / "out" / "status.json").read_text())
    bars = list(csv.DictReader((tmp / "out" / "bars.csv").open(encoding="utf-8")))
    return code, status, bars


def rejected(text: str) -> bool:
    recs, rej = alerts.parse(text, {"id": "x"})
    return not recs and [j.reason for j in rej] == ["unresolved placeholder"]


def test_relay_titles_are_its_own_plot_names_and_map_to_the_five_tail_columns() -> None:
    assert "dr" not in alerts.plot_titles()
    assert alerts.plot_titles(("BRAVO2",)) == {k: k for k in ("x1d", "ds", "dr", "wbu", "wbe")}
    assert set(alerts.FIELDS["BRAVO2"].values()) == alerts.TAIL
    assert "x1d=NaN|ds=NaN|dr=NaN|wbu=NaN|wbe=NaN" in alerts.TEMPLATES["BRAVO"]


def test_the_real_dec7_bravo_parses_with_its_plot_n_tail_missing() -> None:
    (rec,), rej = alerts.parse(body("d7-bravo-old"), fx("d7-bravo-old")[0])
    assert not rej and rec.bar_day == "2026-12-07" and rec.missing == alerts.TAIL
    assert rec.values["close"] == "130.82" and rec.values["dyn_resistance"] == ""


def test_plot_n_tail_placeholders_from_the_cutover_bar_on_are_still_rejected() -> None:
    old = body("d7-bravo-old")
    assert rejected(old.replace("2026-12-07T", "2026-12-08T"))
    assert rejected(old.replace("2026-12-07T", "2026-12-09T"))


def test_any_other_placeholder_is_still_rejected() -> None:
    old = body("d7-bravo-old")
    assert rejected(old.replace("c=130.82", "c={{plot_3}}"))
    assert rejected(old.replace("dr={{plot_23}}", "dr={{plot_23}}1"))
    assert rejected(old.replace("x1u=0", 'x1u={{plot("X Bar 1 Up")}}'))
    assert rejected(body("d7-echo").replace("pc=1", "pc={{plot_1}}"))
    assert rejected(body("d8-bravo2").replace(f"dr={DR}", "dr={{plot_23}}"))
    assert rejected(
        body("d8-bravo2").replace(f"dr={DR}", "dr={{plot_23}}").replace("12-08", "12-07")
    )
    assert rejected(body("d8-bravo").replace("dr=NaN", 'dr={{plot("Dynamic Resistance")}}'))


def test_a_pre_cutover_session_with_bravo_and_echo_is_complete(tmp_path: Path) -> None:
    code, status, bars = ingest(tmp_path, "d7-bravo-old", "d7-echo", now=DEC7, through_dec7=False)
    assert code == 0 and status["rejects"] == 0 and status["partial"] == []
    (row,) = bars
    assert row["status"] == "ok" and row["dyn_resistance"] == "" and row["bravo2_message"] == ""


def test_dec7_to_dec9_merge_into_one_contiguous_tail(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ids = ["d7-bravo-old", "d7-echo"] + [f"d{d}-{i}" for d in (8, 9) for i in ("bravo", "bravo2")]
    ids += ["d8-echo", "d9-echo"]
    code, status, bars = ingest(tmp_path, *ids, now=DEC9, through_dec7=False)
    assert code == 0 and [b["status"] for b in bars] == ["ok"] * 3
    assert status["newest_merged_bar"] == {"NVDA": "2026-12-09"}
    path = tmp_path / "drop" / "zz-alerts_NVDA, 1D.csv"
    merged = load.read_positional(path)
    tail = merged.tail(3)
    assert tail["time"].tolist() == ["2026-12-07", "2026-12-08", "2026-12-09"]
    assert tail["dyn_resistance"].isna().tolist() == [True, False, False]
    assert round(float(tail["dyn_resistance"].iloc[-1]), 4) == 146.7286
    assert tail["white_bear"].tolist() == [0, 1, 0] and tail["pos_cross"].tolist() == [1, 0, 0]
    fwd = script("startupio_fwd")
    monkeypatch.setattr(fwd, "START", "2026-12-01")
    assert fwd.trades_for(atoms.from_export(load.load_path(path, "NVDA", "1D"))) == []


def test_bravo_with_nan_tail_plus_bravo2_plus_echo_is_an_ok_bar_with_dr_filled(
    tmp_path: Path,
) -> None:
    code, status, bars = ingest(tmp_path, "d8-bravo", "d8-bravo2", "d8-echo")
    assert code == 0 and status["partial"] == [] and status["missing"] == []
    (row,) = bars
    assert row["status"] == "ok" and row["dyn_resistance"] == DR
    assert row["bravo_message"] == "d8-bravo" and row["bravo2_message"] == "d8-bravo2"
    last = load.read_positional(tmp_path / "drop" / "zz-alerts_NVDA, 1D.csv").iloc[-1]
    assert last["time"] == "2026-12-08" and float(last["dyn_resistance"]) == float(DR)
    assert float(last["dyn_support"]) == 141.15536064069266 and last["white_bear"] == 1


def test_bravo2_without_bravo_is_partial_and_loud(tmp_path: Path) -> None:
    code, status, bars = ingest(tmp_path, "d8-bravo2", "d8-echo")
    assert code == 3 and status["partial"] == ["NVDA 2026-12-08"]
    assert bars[0]["status"] == "partial" and not list((tmp_path / "drop").glob("zz-alerts_*"))


def test_bravo_with_nan_tail_and_no_bravo2_is_partial_exit_3(tmp_path: Path) -> None:
    code, status, bars = ingest(tmp_path, "d8-bravo", "d8-echo")
    assert code == 3 and status["partial"] == ["NVDA 2026-12-08"]
    assert bars[0]["status"] == "partial" and bars[0]["dyn_resistance"] == ""
    assert not list((tmp_path / "drop").glob("zz-alerts_*"))


def test_dr_still_nan_after_the_merge_is_partial(tmp_path: Path) -> None:
    code, status, bars = ingest(tmp_path, "d8-bravo", "d8-bravo2-nandr", "d8-echo")
    assert code == 3 and bars[0]["status"] == "partial"


def test_a_conflicting_value_keeps_bravos_and_is_logged(tmp_path: Path) -> None:
    code, status, bars = ingest(tmp_path, "d8-bravo-full", "d8-bravo2", "d8-echo")
    assert code == 0 and bars[0]["status"] == "ok" and bars[0]["dyn_resistance"] == "150.0"
    conflicts = list(csv.DictReader((tmp_path / "out" / "conflicts.csv").open(encoding="utf-8")))
    assert [
        (c["indicator"], c["kept_message"], c["dropped_message"], c["columns"]) for c in conflicts
    ] == [("BRAVO2", "d8-bravo-full", "d8-bravo2", "dyn_resistance")]


def test_bravo_values_are_never_overwritten_by_the_relay() -> None:
    recs = [r for m in fx("d8-bravo-full", "d8-bravo2") for r in alerts.parse(m["body"], m)[0]]
    merged, _ = alerts.merge_relay(recs)
    got = next(r for r in merged if r.indicator == "BRAVO")
    assert got.values["dyn_resistance"] == "150.0" and not got.missing


def test_a_60m_bravo2_is_logged_not_merged_and_the_rebuild_is_byte_identical(
    tmp_path: Path,
) -> None:
    ids = ("d8-bravo", "d8-bravo2", "d8-echo", "d8-bravo2-60")
    code, status, bars = ingest(tmp_path, *ids)
    assert code == 0 and bars[0]["status"] == "ok" and status["d7b_events"] == 1
    first = {p.name: p.read_bytes() for p in (tmp_path / "out").iterdir()}
    ING.run(
        tmp_path / "inbox",
        tmp_path / "out",
        tmp_path / "drop",
        tmp_path / "stocks",
        DEC8,
        ("NVDA",),
    )
    assert {p.name: p.read_bytes() for p in (tmp_path / "out").iterdir()} == first

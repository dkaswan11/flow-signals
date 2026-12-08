"""BRAVO2 relay alerts (docs/STARTUPIO_ALERTS.md): an alert message can use only a script's
first 20 plots, so a relay indicator re-plots Bravo's late plots and a second alert (BRAVO2)
carries them."""

from __future__ import annotations

import csv
import json
from datetime import datetime
from pathlib import Path

from flow_signals.startupio import alerts, load
from test_startupio_alerts import ING, stocks_dir

FIX = Path(__file__).parent / "fixtures" / "startupio_alerts" / "bravo2"
NOW = datetime.fromisoformat("2026-12-07T17:00:00-05:00")
DR = "146.72861628138529"


def fx(*ids: str) -> list[dict]:
    rows = [json.loads(x) for p in sorted(FIX.glob("*.jsonl")) for x in p.read_text().splitlines()]
    return [r for i in ids for r in rows if r["id"] == i]


def ingest(tmp: Path, *ids: str, extra: list[dict] | None = None) -> tuple[int, dict, list[dict]]:
    inbox = tmp / "inbox"
    inbox.mkdir()
    msgs = fx(*ids) + (extra or [])
    (inbox / "gmail_20261208T1020.jsonl").write_text(
        "".join(json.dumps(m) + "\n" for m in msgs), encoding="utf-8"
    )
    code = ING.run(inbox, tmp / "out", tmp / "drop", stocks_dir(tmp), NOW, ("NVDA",))
    status = json.loads((tmp / "out" / "status.json").read_text())
    bars = list(csv.DictReader((tmp / "out" / "bars.csv").open(encoding="utf-8")))
    return code, status, bars


def test_relay_titles_are_its_own_plot_names_and_map_to_the_five_tail_columns() -> None:
    assert "dr" not in alerts.plot_titles()
    assert alerts.plot_titles(("BRAVO2",)) == {k: k for k in ("x1d", "ds", "dr", "wbu", "wbe")}
    assert set(alerts.FIELDS["BRAVO2"].values()) == alerts.TAIL
    assert "x1d=NaN|ds=NaN|dr=NaN|wbu=NaN|wbe=NaN" in alerts.TEMPLATES["BRAVO"]


def test_bravo_with_nan_tail_plus_bravo2_plus_echo_is_an_ok_bar_with_dr_filled(
    tmp_path: Path,
) -> None:
    code, status, bars = ingest(tmp_path, "d7-bravo", "d7-bravo2", "d7-echo")
    assert code == 0 and status["partial"] == [] and status["missing"] == []
    (row,) = bars
    assert row["status"] == "ok" and row["dyn_resistance"] == DR
    assert row["bravo_message"] == "d7-bravo" and row["bravo2_message"] == "d7-bravo2"
    merged = load.read_positional(tmp_path / "drop" / "zz-alerts_NVDA, 1D.csv")
    last = merged.iloc[-1]
    assert last["time"] == "2026-12-07" and float(last["dyn_resistance"]) == float(DR)
    assert float(last["dyn_support"]) == 141.15536064069266 and last["pos_cross"] == 1


def test_bravo2_without_bravo_is_partial_and_loud(tmp_path: Path) -> None:
    code, status, bars = ingest(tmp_path, "d7-bravo2", "d7-echo")
    assert code == 3 and status["partial"] == ["NVDA 2026-12-07"]
    assert bars[0]["status"] == "partial" and not list((tmp_path / "drop").glob("zz-alerts_*"))


def test_bravo_with_nan_tail_and_no_bravo2_is_partial_exit_3(tmp_path: Path) -> None:
    code, status, bars = ingest(tmp_path, "d7-bravo", "d7-echo")
    assert code == 3 and status["partial"] == ["NVDA 2026-12-07"]
    assert bars[0]["status"] == "partial" and bars[0]["dyn_resistance"] == ""
    assert not list((tmp_path / "drop").glob("zz-alerts_*"))


def test_dr_still_nan_after_the_merge_is_partial(tmp_path: Path) -> None:
    code, status, bars = ingest(tmp_path, "d7-bravo", "d7-bravo2-nandr", "d7-echo")
    assert code == 3 and bars[0]["status"] == "partial"


def test_a_conflicting_value_keeps_bravos_and_is_logged(tmp_path: Path) -> None:
    code, status, bars = ingest(tmp_path, "d7-bravo-full", "d7-bravo2", "d7-echo")
    assert code == 0 and bars[0]["status"] == "ok" and bars[0]["dyn_resistance"] == "150.0"
    conflicts = list(csv.DictReader((tmp_path / "out" / "conflicts.csv").open(encoding="utf-8")))
    assert [
        (c["indicator"], c["kept_message"], c["dropped_message"], c["columns"]) for c in conflicts
    ] == [("BRAVO2", "d7-bravo-full", "d7-bravo2", "dyn_resistance")]


def test_bravo_values_are_never_overwritten_by_the_relay() -> None:
    bravo = fx("d7-bravo-full")[0]
    relay = fx("d7-bravo2")[0]
    recs = [r for m in (bravo, relay) for r in alerts.parse(m["body"], m)[0]]
    merged, _ = alerts.merge_relay(recs)
    got = next(r for r in merged if r.indicator == "BRAVO")
    assert got.values["dyn_resistance"] == "150.0" and not got.missing


def test_leftover_plot_placeholder_is_still_rejected() -> None:
    body = fx("d7-bravo2")[0]["body"].replace(f"dr={DR}", "dr={{plot_23}}")
    recs, rej = alerts.parse(body, {"id": "x"})
    assert not recs and rej[0].reason == "unresolved placeholder"
    body = fx("d7-bravo")[0]["body"].replace("dr=NaN", 'dr={{plot("Dynamic Resistance")}}')
    recs, rej = alerts.parse(body, {"id": "y"})
    assert not recs and rej[0].reason == "unresolved placeholder"


def test_the_old_dec7_email_with_plot_n_placeholders_is_still_rejected(tmp_path: Path) -> None:
    recs, rej = alerts.parse(fx("d7-bravo-old")[0]["body"], fx("d7-bravo-old")[0])
    assert not recs and rej[0].reason == "unresolved placeholder"
    code, status, bars = ingest(tmp_path, "d7-bravo-old", "d7-echo")
    assert code == 3 and status["rejects"] == 1 and bars[0]["status"] == "partial"


def test_a_60m_bravo2_is_logged_not_merged_and_the_rebuild_is_byte_identical(
    tmp_path: Path,
) -> None:
    ids = ("d7-bravo", "d7-bravo2", "d7-echo", "d7-bravo2-60")
    code, status, bars = ingest(tmp_path, *ids)
    assert code == 0 and bars[0]["status"] == "ok" and status["d7b_events"] == 1
    first = {p.name: p.read_bytes() for p in (tmp_path / "out").iterdir()}
    ING.run(
        tmp_path / "inbox", tmp_path / "out", tmp_path / "drop", tmp_path / "stocks", NOW, ("NVDA",)
    )
    assert {p.name: p.read_bytes() for p in (tmp_path / "out").iterdir()} == first

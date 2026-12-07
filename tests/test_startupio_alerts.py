"""Alert-email ingest for the R5 forward ledger: parsing, dedupe, explicit gaps, contiguity,
idempotency, real-export round trip and the repaint check."""

from __future__ import annotations

import csv
import importlib.util
import json
import shutil
import sys
from datetime import datetime
from pathlib import Path
from types import ModuleType

import pytest

from flow_signals.startupio import alerts, load
from test_startupio_load import HEADER

ROOT = Path(__file__).parents[1]
FIX = ROOT / "tests" / "fixtures" / "startupio_alerts"
NOW = datetime.fromisoformat("2026-12-05T10:00:00-05:00")
TICKERS = ("NVDA", "PLTR", "QUBT")


def script(name: str) -> ModuleType:
    sys.path.insert(0, str(ROOT / "scripts"))
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


ING = script("startupio_alert_ingest")


def messages() -> list[dict]:
    return [json.loads(x) for p in sorted(FIX.glob("*.jsonl")) for x in p.read_text().splitlines()]


def by_id(mid: str) -> dict:
    return next(m for m in messages() if m["id"] == mid)


def export_row(day: str, close: float, **flags: str) -> list[str]:
    vals = {c: "0" for c in load.COLUMNS}
    vals.update(
        time=day, open=str(close), high=str(close + 1), low=str(close - 1), close=str(close)
    )
    vals.update(
        dyn_support=str(close - 5), dyn_resistance=str(close + 5), volume="1000", flow_value="1.5"
    )
    vals.update(flags)
    return [vals[c] for c in load.COLUMNS]


def stocks_dir(tmp: Path, last_day: str = "2026-12-04") -> Path:
    d = tmp / "stocks"
    d.mkdir()
    days = [x for x in ("2026-12-01", "2026-12-02", "2026-12-03", "2026-12-04") if x <= last_day]
    for t in TICKERS:
        rows = [export_row(x, 100.0 + i) for i, x in enumerate(days)]
        (d / f"BATS_{t}, 1D.csv").write_text(
            HEADER + "\n" + "\n".join(",".join(r) for r in rows) + "\n", encoding="utf-8"
        )
    (d / "READY.txt").write_text("ok", encoding="utf-8")
    return d


def alert(ind: str, t: str, day: str, close: float, mid: str, **kw: str) -> dict:
    row = dict(zip(load.COLUMNS, export_row(day, close), strict=True))
    text = alerts.render(
        ind, row, t, "NASDAQ", f"{day}T14:30:00Z", kw.get("fired", f"{day}T21:00:05Z")
    )
    return {"id": mid, "date": f"{day}T21:01:00Z", "body": f"TradingView alert\n{text}\n"}


def run(tmp: Path, msgs: list[dict], now: datetime = NOW, stocks: Path | None = None) -> int:
    inbox = tmp / "inbox"
    inbox.mkdir(exist_ok=True)
    (inbox / "gmail_20261208T2200.jsonl").write_text(
        "".join(json.dumps(m) + "\n" for m in msgs), encoding="utf-8"
    )
    return ING.run(inbox, tmp / "out", tmp / "drop", stocks or stocks_dir(tmp), now, TICKERS)


def test_plot_titles_match_the_export_header_by_position() -> None:
    names = HEADER.split(",")
    titles = alerts.plot_titles()
    for ind, fields in alerts.FIELDS.items():
        for key, col in fields.items():
            if key in titles:
                assert names[load.COLUMNS.index(col)] == titles[key], (ind, key)
    assert len(names) == 28 and "X Bar 2 Up" in names


@pytest.mark.skipif(not load.stocks_ready(), reason="real exports only on the research PC")
def test_plot_titles_match_a_real_export_header() -> None:
    real = load.find_stock_file("NVDA", "1D").read_text(encoding="utf-8").splitlines()[0].split(",")
    assert set(alerts.plot_titles().values()) <= set(real)


def test_parse_plain_wrapped_nan_placeholder_and_hourly() -> None:
    recs, rej = alerts.parse(by_id("m001")["body"], by_id("m001"))
    assert (
        len(recs) == 1 and not rej and recs[0].bar_day == "2026-12-02" and recs[0].timeframe == "1D"
    )
    wrapped = by_id("m900")
    recs, _ = alerts.parse(wrapped["body"], wrapped)
    assert recs[0].exchange == "NASDAQ" and recs[0].values["dyn_resistance"] == "6.552888562770564"
    nan = by_id("m902")
    recs, _ = alerts.parse(nan["body"], nan)
    assert recs[0].values["flow_value"] == "" and recs[0].values["pos_cross"] == "0"
    bad = by_id("m903")
    recs, rej = alerts.parse(bad["body"], bad)
    assert not recs and rej[0].reason == "unresolved placeholder"
    hourly = by_id("m904")
    recs, _ = alerts.parse(hourly["body"], hourly)
    assert recs[0].timeframe == "60" and recs[0].bar_day == "2026-12-04"


def test_fixture_run_counts_dedupes_and_is_byte_identical(tmp_path: Path) -> None:
    inbox = tmp_path / "inbox"
    inbox.mkdir()
    for p in FIX.glob("*.jsonl"):
        shutil.copy(p, inbox / p.name)
    args = (inbox, tmp_path / "out", tmp_path / "drop", stocks_dir(tmp_path), NOW, TICKERS)
    assert ING.run(*args) == 3
    first = {p.name: p.read_bytes() for p in (tmp_path / "out").iterdir()}
    status = json.loads(first["status.json"])
    assert status["messages"] == 22 and status["conflicts"] == 2 and status["rejects"] == 1
    assert status["partial"] == ["PLTR 2026-12-04"] and status["d7b_events"] == 1
    assert ING.run(*args) == 3
    assert {p.name: p.read_bytes() for p in (tmp_path / "out").iterdir()} == first
    conflicts = list(csv.DictReader(io_lines(first["conflicts.csv"])))
    assert {(c["ticker"], c["kept_message"]) for c in conflicts} == {
        ("NVDA", "m005"),
        ("QUBT", "m015"),
    }


def io_lines(b: bytes) -> list[str]:
    return b.decode().splitlines()


def test_missing_sessions_are_explicit_rows(tmp_path: Path) -> None:
    now = datetime.fromisoformat("2026-12-08T17:00:00-05:00")
    msgs = [alert(i, "NVDA", "2026-12-07", 110.0, f"a{i}") for i in ("BRAVO", "ECHO")]
    assert run(tmp_path, msgs, now) == 3
    status = json.loads((tmp_path / "out" / "status.json").read_text())
    assert "NVDA 2026-12-08" in status["missing"] and "PLTR 2026-12-07" in status["missing"]
    rows = list(csv.DictReader((tmp_path / "out" / "bars.csv").open()))
    assert {(r["ticker"], r["bar_day"], r["status"]) for r in rows} >= {
        ("NVDA", "2026-12-07", "ok"),
        ("NVDA", "2026-12-08", "missing"),
    }


def test_merge_stops_at_the_first_gap_and_never_touches_human_exports(tmp_path: Path) -> None:
    now = datetime.fromisoformat("2026-12-09T17:00:00-05:00")
    msgs = [alert(i, "NVDA", "2026-12-07", 110.0, f"a{i}") for i in ("BRAVO", "ECHO")]
    msgs += [alert("BRAVO", "NVDA", "2026-12-08", 111.0, "b1")]
    msgs += [alert(i, "NVDA", "2026-12-09", 112.0, f"c{i}") for i in ("BRAVO", "ECHO")]
    drop = tmp_path / "drop"
    drop.mkdir()
    human = drop / "BATS_NVDA, 1D (David).csv"
    human.write_text(
        HEADER + "\n" + ",".join(export_row("2026-12-04", 104.0)) + "\n", encoding="utf-8"
    )
    before = human.read_bytes()
    run(tmp_path, msgs, now)
    merged = load.read_positional(drop / "zz-alerts_NVDA, 1D.csv")
    assert merged["time"].tolist()[-2:] == ["2026-12-04", "2026-12-07"]
    assert human.read_bytes() == before
    fwd = script("startupio_fwd")
    assert fwd.latest_export("NVDA", drop)[1] == "zz-alerts_NVDA, 1D.csv"


@pytest.mark.skipif(not load.stocks_ready(), reason="real exports only on the research PC")
def test_round_trip_against_the_real_export(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    real = load.find_stock_file("NVDA", "1D")
    lines = real.read_text(encoding="utf-8").splitlines(keepends=True)
    stocks = tmp_path / "stocks"
    stocks.mkdir()
    (stocks / real.name).write_text("".join(lines[:-3]), encoding="utf-8")
    (stocks / "READY.txt").write_text("ok", encoding="utf-8")
    msgs = [m for m in messages() if m["id"] < "m900" and "NVDA" in m["subject"]]
    run(tmp_path, msgs, NOW, stocks)
    merged = load.read_positional(tmp_path / "drop" / "zz-alerts_NVDA, 1D.csv")
    truth = load.read_positional(real)
    assert len(merged) == len(truth)
    for col in ("time", *alerts.CARRIED):
        a, b = merged[col].tail(5).tolist(), truth[col].tail(5).tolist()
        assert [str(x) for x in a] == [str(x) for x in b], col
    fwd = script("startupio_fwd")
    monkeypatch.setattr(fwd, "START", "2026-01-01")
    from flow_signals.startupio import atoms

    got = fwd.trades_for(
        atoms.from_export(
            load.load_path(tmp_path / "drop" / "zz-alerts_NVDA, 1D.csv", "NVDA", "1D")
        )
    )
    want = fwd.trades_for(atoms.from_export(load.load_path(real, "NVDA", "1D")))
    assert got == want


def test_repaint_check_flags_a_planted_change(tmp_path: Path) -> None:
    rep = script("startupio_alert_repaint")
    drop = tmp_path / "drop"
    drop.mkdir()
    (drop / "BATS_NVDA, 1D.csv").write_text(
        HEADER + "\n" + ",".join(export_row("2026-12-07", 110.0, cont_up="1")) + "\n",
        encoding="utf-8",
    )
    bar = dict(zip(load.COLUMNS, export_row("2026-12-07", 110.0), strict=True))
    bars = [
        {
            "ticker": "NVDA",
            "bar_day": "2026-12-07",
            "status": "ok",
            **{c: bar[c] for c in alerts.CARRIED},
        }
    ]
    bars[0]["flow_level"] = ""
    stats, changed = rep.compare(bars, drop, tmp_path / "none")
    row = next(s for s in stats if s["column"] == "cont_up")
    assert changed and row["appeared"] == 1 and row["compared"] == 1
    same, changed2 = rep.compare([{**bars[0], "cont_up": "1"}], drop, tmp_path / "none")
    assert not changed2


def test_sessions_skip_holidays_and_refuse_outside_the_calendar() -> None:
    from datetime import date

    got = alerts.sessions(date(2026, 12, 23), date(2026, 12, 29))
    assert [d.isoformat() for d in got] == ["2026-12-24", "2026-12-28", "2026-12-29"]
    with pytest.raises(ValueError):
        alerts.sessions(date(2027, 3, 30), date(2027, 4, 2))
    assert (
        alerts.last_closed_session(datetime.fromisoformat("2026-12-07T16:20:00-05:00")).isoformat()
        == "2026-12-04"
    )
    assert (
        alerts.last_closed_session(datetime.fromisoformat("2026-12-07T16:31:00-05:00")).isoformat()
        == "2026-12-07"
    )


def _echo(bt: str, tf: str = "1D") -> dict:
    row = dict(zip(load.COLUMNS, export_row("2026-12-08", 110.0), strict=True))
    text = alerts.render("ECHO", row, "NVDA", "NASDAQ", bt, "2026-12-08T21:00:05Z", tf)
    return {"id": f"e-{bt}-{tf}", "date": "2026-12-08T21:01:00Z", "body": text}


@pytest.mark.parametrize("bt", ["2026-12-08T14:30:00Z", "2026-07-08T13:30:00Z"])
def test_daily_alert_at_the_0930_open_is_accepted_in_est_and_edt(bt: str) -> None:
    m = _echo(bt)
    recs, rej = alerts.parse(m["body"], m)
    assert not rej and len(recs) == 1 and recs[0].bar_day == bt[:10]


@pytest.mark.parametrize(
    ("bt", "label"),
    [
        ("2026-12-08T02:00:00Z", "21:00"),
        ("2026-12-08T09:00:00Z", "04:00"),
        ("2026-12-08T21:00:00Z", "16:00"),
    ],
)
def test_daily_alert_off_the_0930_open_is_rejected_with_a_reason(bt: str, label: str) -> None:
    m = _echo(bt)
    recs, rej = alerts.parse(m["body"], m)
    assert recs == []
    assert rej[0].reason == f"daily bar time {label} ET is not the 09:30 session open"


def test_hourly_alerts_keep_any_bar_time() -> None:
    m = _echo("2026-12-08T02:00:00Z", tf="60")
    recs, rej = alerts.parse(m["body"], m)
    assert not rej and recs[0].timeframe == "60"


def test_off_session_daily_alert_makes_the_ingest_loud_and_creates_no_bar(tmp_path: Path) -> None:
    now = datetime.fromisoformat("2026-12-08T17:00:00-05:00")
    msgs = [alert("BRAVO", "NVDA", "2026-12-07", 110.0, "b7"), _echo("2026-12-07T02:00:00Z")]
    assert run(tmp_path, msgs, now) == 3
    status = json.loads((tmp_path / "out" / "status.json").read_text())
    assert status["rejects"] == 1
    rows = list(csv.DictReader((tmp_path / "out" / "bars.csv").open()))
    nvda = {r["bar_day"]: r["status"] for r in rows if r["ticker"] == "NVDA"}
    assert nvda["2026-12-07"] == "partial" and "2026-12-06" not in nvda

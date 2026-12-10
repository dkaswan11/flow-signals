"""No-lookahead HTF as-of join, close-time conventions, stock file lookup and the theme gate."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from flow_signals.startupio import load, mtf, theme

NY = "America/New_York"


def ts(*xs: str) -> pd.Series:
    return pd.Series(pd.to_datetime(list(xs))).dt.tz_localize(NY)


def test_equity_close_times() -> None:
    d = mtf.close_times(pd.Series(pd.to_datetime(["2026-12-03"])), "1D", crypto=False)
    assert d.iloc[0] == pd.Timestamp("2026-12-03 16:00", tz=NY)
    w = mtf.close_times(pd.Series(pd.to_datetime(["2026-11-30"])), "1W", crypto=False)
    assert w.iloc[0] == pd.Timestamp("2026-12-04 16:00", tz=NY)
    h4 = mtf.close_times(ts("2026-12-03 09:30", "2026-12-03 13:30"), "4H", crypto=False)
    assert list(h4) == [
        pd.Timestamp("2026-12-03 13:30", tz=NY),
        pd.Timestamp("2026-12-03 16:00", tz=NY),
    ]
    h1 = mtf.close_times(ts("2026-12-03 15:30"), "1H", crypto=False)
    assert h1.iloc[0] == pd.Timestamp("2026-12-03 16:00", tz=NY)


def test_crypto_close_is_open_plus_length() -> None:
    o = pd.Series(pd.to_datetime(["2026-12-03 00:00"])).dt.tz_localize("UTC")
    c = mtf.close_times(o, "1D", crypto=True)
    assert c.iloc[0] == pd.Timestamp("2026-12-04 00:00", tz="UTC")


def test_htf_flag_on_a_still_open_bar_is_never_visible() -> None:
    daily_open = pd.Series(pd.to_datetime(["2026-12-02", "2026-12-03"]))
    daily_close = mtf.close_times(daily_open, "1D", crypto=False)
    flag = np.array([False, True])
    hours = ts("2026-12-03 09:30", "2026-12-03 14:30", "2026-12-03 15:30", "2026-12-04 09:30")
    decision = mtf.close_times(hours, "1H", crypto=False)
    seen = mtf.as_of(daily_close, flag, decision)
    assert seen.tolist() == [False, False, True, True]
    lagged = mtf.as_of(daily_close, flag, decision, extra_lag=1)
    assert lagged.tolist() == [False, False, False, False]


def test_weekly_state_waits_for_friday_close() -> None:
    wk_close = mtf.close_times(pd.Series(pd.to_datetime(["2026-11-30"])), "1W", crypto=False)
    days = mtf.close_times(
        pd.Series(pd.to_datetime(["2026-12-03", "2026-12-04", "2026-12-07"])), "1D", crypto=False
    )
    assert mtf.as_of(wk_close, np.array([1.0]), days).tolist()[0] != 1.0
    assert mtf.as_of(wk_close, np.array([True]), days).tolist() == [False, True, True]


def test_find_stock_file_needs_ready_and_matches_names(tmp_path: Path) -> None:
    (tmp_path / "BATS_NVDA, 1D.csv").write_text("x", encoding="utf-8")
    (tmp_path / "BATS_NVDA, 60.csv").write_text("x", encoding="utf-8")
    with pytest.raises(FileNotFoundError, match="READY"):
        load.find_stock_file("NVDA", "1D", tmp_path)
    (tmp_path / "READY.txt").write_text("ok", encoding="utf-8")
    assert load.find_stock_file("NVDA", "1D", tmp_path).name == "BATS_NVDA, 1D.csv"
    assert load.find_stock_file("NVDA", "1H", tmp_path).name == "BATS_NVDA, 60.csv"
    assert load.find_stock_file("AMD", "1D", tmp_path) is None


def _feed(tmp: Path) -> Path:
    (tmp / "theme_strength_daily.csv").write_text(
        "date,theme,rs50,breadth50,leaders_rs50_pos,dd_63,H3_uses_fallback,H4_flow_rvol,theme_hot,theme_hot_strict\n"
        "2026-01-02,quantum,0.1,0.7,0.6,-0.1,0,1,1,0\n"
        "2026-01-05,quantum,-0.1,0.2,0.1,-0.3,0,0,0,0\n",
        encoding="utf-8",
    )
    (tmp / "ticker_theme_map.csv").write_text("ticker,theme\nIONQ,quantum\n", encoding="utf-8")
    return tmp


def test_theme_gate_uses_the_latest_row_on_or_before_the_date(tmp_path: Path) -> None:
    feed = _feed(tmp_path)
    g = theme.theme_gate("IONQ", "2026-01-03", feed)
    assert g["theme_hot"] is True and g["theme"] == "quantum" and g["as_of"] == "2026-01-02"
    assert theme.theme_gate("IONQ", "2026-01-05", feed)["theme_hot"] is False
    assert theme.theme_gate("IONQ", "2025-12-31", feed)["theme_hot"] is False
    assert theme.theme_gate("NVDA", "2026-01-05", feed) == theme.PASS
    assert theme.theme_gate("IONQ", "2026-01-05", tmp_path / "missing") == theme.PASS


@pytest.mark.skipif(
    not (theme.FEED / "theme_strength_daily.csv").exists(), reason="local feed only"
)
def test_theme_gate_on_the_real_feed_known_row() -> None:
    assert theme.theme_gate("IONQ", "2021-01-22")["theme_hot"] is True
    assert theme.theme_gate("IONQ", "2018-09-05")["theme_hot"] is False

import pandas as pd

from flow_signals.calendar import EARLY_CLOSES, is_half_day, trim_early_closes


def test_early_close_table_has_the_day_after_thanksgiving_every_year() -> None:
    for year in range(2016, 2027):
        assert any(d.startswith(f"{year}-11-") for d in EARLY_CLOSES), year
    assert is_half_day("2026-11-27") and not is_half_day("2026-11-25")


def test_post_close_bars_on_half_days_are_dropped() -> None:
    ts = pd.to_datetime(["2026-11-27 12:59", "2026-11-27 13:00", "2026-11-25 15:00"]).tz_localize(
        "America/New_York"
    )
    bars = pd.DataFrame({"ts": ts, "session": ["2026-11-27", "2026-11-27", "2026-11-25"]})
    out = trim_early_closes(bars)
    assert out["ts"].dt.strftime("%m-%d %H:%M").tolist() == ["11-27 12:59", "11-25 15:00"]

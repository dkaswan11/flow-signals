from pathlib import Path

import pandas as pd

from flow_signals.studies.gex_intraday import _trade_s2, _trade_s3, run


def _day(prices: dict[int, tuple[float, float, float, float]]) -> pd.DataFrame:
    rows = [
        {"hhmm": k, "open": o, "high": h, "low": lo, "close": c}
        for k, (o, h, lo, c) in sorted(prices.items())
    ]
    return pd.DataFrame(rows)


def test_s2_enters_at_the_10_00_open_and_exits_at_noon_without_a_stop() -> None:
    day = _day(
        {
            959: (99, 99, 98, 98),
            1000: (100, 101, 99.5, 100.5),
            1130: (101, 102, 100, 101),
            1200: (102, 102, 101, 101.5),
        }
    )
    row = pd.Series({"range30": 2.0, "last_bar": 1559})
    r = _trade_s2(day, row, cost_side=0.0)
    assert abs(r - (102 / 100 - 1)) < 1e-12


def test_s2_stop_fills_one_bp_worse_and_costs_hit_both_sides() -> None:
    day = _day({1000: (100, 100, 99, 99.5), 1001: (99.5, 99.6, 97.0, 97.5), 1200: (99, 99, 99, 99)})
    row = pd.Series({"range30": 2.0, "last_bar": 1559})
    r = _trade_s2(day, row, cost_side=0.0002)
    assert abs(r - (98.0 * (1 - 1e-4) / 100 - 1 - 0.0004)) < 1e-12


def test_s3_holds_from_the_15_30_open_to_the_last_close() -> None:
    day = _day({1529: (99, 99, 99, 99), 1530: (100, 100, 100, 100), 1559: (101, 101, 101, 101)})
    assert abs(_trade_s3(day, 0.0) - 0.01) < 1e-12


def test_run_without_minute_data_returns_nothing(tmp_path: Path) -> None:
    assert run(tmp_path) == []

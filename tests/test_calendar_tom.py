import numpy as np
import pandas as pd
import pytest

from flow_signals.costs import us_equity
from flow_signals.preregister import STARTING_EQUITY
from flow_signals.studies.calendar import (
    run_sim,
    symbol_study,
    target_for,
    tom_window,
    tr_closes,
    verdict,
)

RULE = {
    "days_before": 1,
    "days_after": 3,
    "holdout_start": "2001-01-01",
    "min_edge_vs_bh": 0.10,
    "ci_level": 0.95,
    "block": 5,
    "reps": 200,
    "min_dsr": 0.95,
}


def test_window_marks_last_day_and_first_three_but_not_an_unfinished_month() -> None:
    dates = pd.Series(pd.bdate_range("2024-01-25", "2024-03-06").strftime("%Y-%m-%d"))
    w = dict(zip(dates, tom_window(dates, 1, 3), strict=True))
    assert [d for d, on in w.items() if on] == [
        "2024-01-31",
        "2024-02-01",
        "2024-02-02",
        "2024-02-05",
        "2024-02-29",
        "2024-03-01",
        "2024-03-04",
        "2024-03-05",
    ]
    assert not w["2024-03-06"]  # last bar of an unfinished month is not a month-end
    assert not w["2024-01-25"]  # the first, partial month has no month start


def test_target_holds_exactly_the_window_days_close_to_close() -> None:
    n = 12
    window = np.zeros(n, dtype=bool)
    window[[4, 5]] = True
    rets = np.full(n, 0.0)
    rets[[4, 5]] = [0.01, 0.02]  # day-i return = px[i]/px[i-1] - 1
    rets[7] = 0.5  # outside the window: must not be earned
    px = 100 * np.cumprod(1 + rets)
    dates = pd.bdate_range("2024-01-01", periods=n).strftime("%Y-%m-%d").to_numpy()
    free = us_equity("SPY").at("0x")
    free = type(free)(**{**free.__dict__, "half_spread_rate": 0.0})
    sim = run_sim(px, dates, target_for(window), free)
    assert sim.gross_pnl == pytest.approx(STARTING_EQUITY * (0.01 + 0.02))
    assert sim.n_trades == 2  # one buy at the close of day 3, one sell at the close of day 5


def test_total_return_close_adds_dividends_back() -> None:
    frame = pd.DataFrame({"open": [100.0, 99.0], "close": [100.0, 99.0], "tr_open": [100.0, 100.0]})
    px = tr_closes(frame)  # 1.0 dividend went ex on day 2
    assert px[1] / px[0] - 1 == pytest.approx(0.0)


def _frame(edge_bp: float, seed: int = 0) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    dates = pd.Series(pd.bdate_range("2000-01-03", "2026-06-30").strftime("%Y-%m-%d"))
    window = tom_window(dates, 1, 3)
    r = rng.normal(0.0002, 0.01, len(dates)) + np.where(window, edge_bp / 1e4, 0.0)
    close = 100 * np.cumprod(1 + r)
    return pd.DataFrame(
        {"symbol": "SPY", "date": dates, "open": close, "close": close, "tr_open": close}
    )


def test_a_strong_planted_effect_passes_and_no_effect_fails() -> None:
    strong = symbol_study(_frame(40.0), RULE)
    assert strong["diagnostic"]["mean_bp_in_window"] > strong["diagnostic"]["mean_bp_outside"]
    assert verdict(strong, 0.99, RULE)["verdict"] == "GO (candidate)"
    none = symbol_study(_frame(0.0, seed=1), RULE)
    out = verdict(none, 0.2, RULE)
    assert out["verdict"] == "NO-GO" and not out["checks"]["dsr>=min"]


def test_holdout_and_context_never_overlap() -> None:
    study = symbol_study(_frame(0.0), RULE)
    assert study["holdout"][0] >= "2001-01-01"
    assert study["_series"]["days"][0] >= "2001-01-01"


def test_event_window_and_midpoint_split() -> None:
    from flow_signals.studies.calendar import event_window, half_split

    dates = pd.Series(["2024-01-30", "2024-01-31", "2024-02-01"])
    assert event_window(dates, {"2024-01-31"}).tolist() == [False, True, False]
    days = np.array(["2011-04-01", "2026-11-25"])
    assert half_split(days, None) == "2019-01-27"
    assert half_split(days, "2018-01-01") == "2018-01-01"


def test_fomc_parser_handles_every_label_shape() -> None:
    import importlib.util
    from pathlib import Path

    path = Path(__file__).resolve().parents[1] / "scripts" / "fetch_fomc.py"
    spec = importlib.util.spec_from_file_location("fetch_fomc", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert mod.last_day("January 26-27", 2010) == "2010-01-27"
    assert mod.last_day("March 16", 2010) == "2010-03-16"
    assert mod.last_day("April/May 30-1", 2013) == "2013-05-01"
    assert mod.last_day("April 30-May 1", 2002) == "2002-05-01"
    assert mod.last_day("Apr/May 30-1", 2024) == "2024-05-01"
    html = (
        "<h5>March 2 (unscheduled) Meeting - 2020</h5><h5>March 17-18 (cancelled) Meeting - 2020"
        "</h5><h5>April 28-29 Meeting - 2020</h5><h5>March 23 (notation vote) - 2020</h5>"
        "<h5>January 9 Conference Call - 2020</h5>"
    )
    found = [mod.last_day(d, 2020) for d, n, y in mod.HIST.findall(html) if "(" not in d]
    assert found == ["2020-04-29"]

import json
from pathlib import Path

import numpy as np
import pandas as pd

from flow_signals.data.cboe import parse_equity_pc
from flow_signals.data.yahoo import bars_from_chart
from flow_signals.signals.options_flow import excess_vs_past_median
from flow_signals.studies.options_flow import run

SHARED = (
    "strategy",
    "data_window",
    "n_trades",
    "gross_pnl",
    "fees",
    "slippage_cost",
    "net_pnl",
    "max_drawdown",
    "sharpe",
    "turnover",
    "assumptions",
)


def test_excess_vs_past_median_never_reads_the_current_or_a_later_value() -> None:
    base = np.arange(30, dtype=float) % 7
    out = excess_vs_past_median(base, 5)
    bumped = base.copy()
    bumped[20:] += 1000.0
    out2 = excess_vs_past_median(bumped, 5)
    # Day 20's own value moves its score; every earlier score is untouched.
    np.testing.assert_array_equal(out[:20], out2[:20])
    assert np.isnan(out[:5]).all() and np.isfinite(out[5])
    assert out[5] == base[5] - np.median(base[0:5])


def test_parse_equity_pc_skips_the_disclaimer_and_sorts() -> None:
    text = (
        "Cboe disclaimer line\n\nDATE,CALL,PUT,TOTAL,P/C Ratio\n"
        "10/04/2019, 916877, 598296, 1515173, 0.65\n"
        "10/03/2019, 847645, 656572, 1504217, 0.77\n"
    )
    frame = parse_equity_pc(text)
    assert frame["date"].tolist() == ["2019-10-03", "2019-10-04"]
    assert frame["pc_ratio"].tolist() == [0.77, 0.65]


def _chart(n: int, start: int, div_day: int | None = None) -> dict:
    stamps = [start + i * 86_400 for i in range(n)]
    opens = [100.0 + i for i in range(n)]
    events = {}
    if div_day is not None:
        events = {"dividends": {"x": {"date": stamps[div_day], "amount": 2.0}}}
    return {
        "chart": {
            "result": [
                {
                    "timestamp": stamps,
                    "events": events,
                    "indicators": {
                        "quote": [
                            {
                                "open": opens,
                                "high": opens,
                                "low": opens,
                                "close": opens,
                                "volume": [1] * n,
                            }
                        ]
                    },
                }
            ]
        }
    }


def test_total_return_open_adds_the_dividend_on_its_ex_date() -> None:
    frame = bars_from_chart(_chart(4, 1_700_000_000 + 15 * 3600, div_day=2), "SPY")
    tr = frame["tr_open"].to_numpy()
    assert tr[1] == 101.0
    assert abs(tr[2] - 101.0 * (102.0 + 2.0) / 101.0) < 1e-9


def _panels(tmp: Path, n: int = 400) -> None:
    rng = np.random.default_rng(3)
    dates = pd.bdate_range("2021-01-04", periods=n).strftime("%Y-%m-%d")
    rows = []
    for symbol in ("SPY", "QQQ", "AAPL"):
        opens = 100 * np.cumprod(1 + rng.normal(0, 0.01, n))
        rows.append(
            pd.DataFrame(
                {
                    "symbol": symbol,
                    "venue": "yahoo_chart",
                    "date": dates,
                    "timeframe": "1d",
                    "open": opens,
                    "high": opens,
                    "low": opens,
                    "close": opens,
                    "volume": 1.0,
                    "tr_open": opens,
                    "ts": dates + "T14:30:00Z",
                    "taker_buy_volume": np.nan,
                }
            )
        )
    pd.concat(rows).to_parquet(tmp / "us_equity_1d.parquet", index=False)
    pd.DataFrame(
        {
            "date": dates,
            "call_volume": 1,
            "put_volume": 1,
            "total_volume": 2,
            "pc_ratio": rng.uniform(0.5, 1.0, n),
        }
    ).to_parquet(tmp / "cboe_equity_pc.parquet", index=False)
    skew = pd.concat(
        [
            pd.DataFrame(
                {
                    "act_symbol": s,
                    "date": dates,
                    "put25": rng.uniform(0.2, 0.3, n),
                    "call25": rng.uniform(0.1, 0.2, n),
                }
            )
            for s in ("SPY", "AAPL")
        ]
    )
    skew.to_parquet(tmp / "options_skew.parquet", index=False)
    (tmp / "option_snapshot.jsonl").write_text(
        json.dumps({"fetched_at": "2026-11-27T15:00:00Z", "symbol": "SPY"}) + "\n"
    )


def test_options_study_emits_every_cell_with_the_shared_fields(tmp_path: Path) -> None:
    _panels(tmp_path)
    reports = run(tmp_path)
    ids = [r["run_id"] for r in reports]
    assert sum(i.startswith("opt-equity-pc-SPY") for i in ids) == 3
    assert sum(i.startswith("opt-skew-25d-SPY") for i in ids) == 3
    assert sum(i.startswith("opt-skew-25d-AAPL") for i in ids) == 3
    assert sum(i.startswith("opt-skew-25d-BOOK") for i in ids) == 3
    assert "opt-gex-snapshot-us_equity_retail" in ids
    skew = next(r for r in reports if r["run_id"].startswith("opt-skew-25d-SPY"))
    assert skew["assumptions"]["dropped_symbols"] == ["QQQ"]
    for report in reports:
        for field in SHARED:
            assert field in report, (report["run_id"], field)

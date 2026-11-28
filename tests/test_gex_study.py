from pathlib import Path

import numpy as np
import pandas as pd

from flow_signals.data.squeeze import parse_dix
from flow_signals.signals.gex import partial_spearman, s1_size, trailing_percentile
from flow_signals.studies.gex import run


def test_trailing_percentile_uses_only_prior_values() -> None:
    x = np.arange(40, dtype=float) % 9
    a = trailing_percentile(x, 10)
    y = x.copy()
    y[25:] = 1e9
    b = trailing_percentile(y, 10)
    np.testing.assert_array_equal(a[:25], b[:25])
    assert np.isnan(a[:10]).all()
    assert a[10] == np.mean(x[0:10] < x[10])


def test_partial_spearman_removes_a_shared_driver() -> None:
    rng = np.random.default_rng(0)
    driver = rng.normal(size=3000)
    x = driver + 0.1 * rng.normal(size=3000)
    y = driver + 0.1 * rng.normal(size=3000)
    raw, _, _ = partial_spearman(x, y, [])
    part, p, n = partial_spearman(x, y, [driver])
    assert raw is not None and raw > 0.9
    assert part is not None and abs(part) < 0.1 and n == 3000


def test_s1_size_is_clipped_and_flat_before_warmup() -> None:
    out = s1_size(np.array([np.nan, 0.1, 0.7, 1.0]), 0.5)
    assert out.tolist() == [0.0, 0.5, 0.7, 1.0]


def test_parse_dix_renames_and_sorts() -> None:
    text = "date,price,dix,gex\n2026-11-27,7297.49,0.42,3.4e9\n2026-11-25,7182.78,0.43,9.2e8\n"
    frame = parse_dix(text)
    assert frame["date"].tolist() == ["2026-11-25", "2026-11-27"]
    assert list(frame.columns) == ["date", "spx_close", "dix", "gex"]


def test_phase_a_study_reports_overlays_baselines_and_a_go_decision(tmp_path: Path) -> None:
    rng = np.random.default_rng(5)
    n = 900
    dates = pd.bdate_range("2019-01-02", periods=n).strftime("%Y-%m-%d")
    close = 300 * np.cumprod(1 + rng.normal(0.0003, 0.01, n))
    bars = pd.DataFrame(
        {
            "symbol": "SPY",
            "date": dates,
            "open": close,
            "high": close * 1.005,
            "low": close * 0.995,
            "close": close,
            "tr_open": close,
        }
    )
    bars.to_parquet(tmp_path / "us_equity_1d.parquet", index=False)
    pd.DataFrame(
        {"date": dates, "spx_close": close * 10, "dix": 0.4, "gex": rng.normal(2e9, 1e9, n)}
    ).to_parquet(tmp_path / "gex_dix.parquet")
    pd.DataFrame(
        {"date": dates, "open": 20.0, "high": 21.0, "low": 19.0, "close": rng.uniform(12, 35, n)}
    ).to_parquet(tmp_path / "vix_1d.parquet")
    reports = run(tmp_path)
    ids = {r["run_id"] for r in reports}
    for name in ("gex-vol-filter", "overlay-vix", "overlay-rv", "overlay-buyhold"):
        assert f"{name}-SPY-us_equity_retail-slip1x" in ids
    gex = next(
        r
        for r in reports
        if r["run_id"].startswith("gex-vol-filter") and r["run_id"].endswith("1x")
    )
    assert set(gex["assumptions"]["go"]) >= {"go", "vol_prediction_pass", "overlay_sharpe_pass"}
    assert "holdout.absr_next.ctrl_rv_vix" in gex["assumptions"]["vol_prediction"]

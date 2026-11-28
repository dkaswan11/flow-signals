from pathlib import Path

import numpy as np
import pandas as pd

from flow_signals.studies.kronos import run


def _setup(tmp: Path, pred: str) -> None:
    rng = np.random.default_rng(1)
    n = 200
    dates = pd.date_range("2024-05-01", periods=n, freq="D").strftime("%Y-%m-%d")
    close = 100 * np.cumprod(1 + rng.normal(0, 0.02, n))
    opens = np.concatenate(([100.0], close[:-1]))  # 24h market: open d = close d-1
    pd.DataFrame(
        {
            "symbol": "BTCUSDT",
            "date": dates,
            "open": opens,
            "high": close,
            "low": close,
            "close": close,
            "volume": 1.0,
        }
    ).to_parquet(tmp / "crypto_1d.parquet")
    nxt = np.concatenate((close[1:], [close[-1]]))
    pc = {"oracle": nxt, "down": close * 0.99}[pred]
    keep = slice(60, n - 1)
    pd.DataFrame(
        {
            "symbol": "BTCUSDT",
            "date": dates[keep],
            "last_close": close[keep],
            "pred_close": pc[keep],
        }
    ).to_parquet(tmp / "kronos_forecasts.parquet")


def test_an_oracle_forecast_profits_and_a_bearish_one_never_trades(tmp_path: Path) -> None:
    _setup(tmp_path, "oracle")
    rep = {r["run_id"]: r for r in run(tmp_path)}
    oracle = rep["kronos-small-1d-BTCUSDT-kraken_pro-slip0x"]
    assert oracle["gross_pnl"] > 0 and oracle["assumptions"]["information_coefficient"] > 0.5
    for name in ("buy-hold", "last-return-sign", "ma20-sign"):
        assert f"kronos-baseline-{name}-BTCUSDT-coinbase_advanced_us-slip1x" in rep
    _setup(tmp_path, "down")
    rep = {r["run_id"]: r for r in run(tmp_path)}
    assert rep["kronos-small-1d-BTCUSDT-kraken_pro-slip1x"]["n_trades"] == 0


def test_no_forecast_file_means_no_reports(tmp_path: Path) -> None:
    assert run(tmp_path) == []

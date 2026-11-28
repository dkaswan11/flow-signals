from pathlib import Path

import numpy as np
import pandas as pd

from flow_signals.studies.kronos_keep import paired_edge, run


def _setup(tmp: Path, pred: str, n: int = 700) -> None:
    rng = np.random.default_rng(3)
    dates = pd.date_range("2023-01-01", periods=n, freq="D").strftime("%Y-%m-%d")
    close = 100 * np.cumprod(1 + rng.normal(0, 0.02, n))
    opens = np.concatenate(([100.0], close[:-1]))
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
    # 24h market: open d+1 = close d, so the decision at d earns close d -> close d+1.
    nxt = np.concatenate((close[1:], [close[-1]]))
    noise = close * (1 + rng.choice([-0.01, 0.01], n))
    pc = {"oracle": nxt, "coin": noise}[pred]
    keep = slice(60, n - 1)
    pd.DataFrame(
        {
            "symbol": "BTCUSDT",
            "date": dates[keep],
            "last_close": close[keep],
            "pred_close": pc[keep],
        }
    ).to_parquet(tmp / "kronos_forecasts.parquet")


def test_oracle_is_kept_and_coin_flip_is_dropped(tmp_path: Path) -> None:
    _setup(tmp_path, "oracle")
    out = run(tmp_path)
    assert out["verdict"] == "KEEP", out["symbols"][0]["edge"]
    assert len(out["symbols"][0]["opponents"]) == 3  # 4 folds -> 3 test folds
    _setup(tmp_path, "coin")
    out = run(tmp_path)
    assert out["verdict"] == "DROP"
    assert not out["symbols"][0]["keep"]


def test_no_forecasts_is_not_run(tmp_path: Path) -> None:
    assert run(tmp_path)["verdict"] == "NOT RUN"


def test_paired_edge_of_identical_series_is_zero() -> None:
    x = np.random.default_rng(0).normal(0.001, 0.01, 300)
    rule = {"block": 5, "reps": 200, "ci_level": 0.95}
    edge = paired_edge(x, x, 252.0, rule)
    assert edge["point"] == 0 and edge["ci_low"] == 0 and edge["ci_high"] == 0


def test_opponent_is_chosen_from_the_previous_fold_only(monkeypatch) -> None:
    import flow_signals.studies.kronos_keep as kk

    n = 400
    up = np.full(n, 0.001) + np.random.default_rng(1).normal(0, 1e-4, n)
    # buy_hold is best in folds 0-1, ma20 best in folds 2-3: the picks must follow, lagged.
    series = {
        "kronos": np.zeros(n),
        "buy_hold": np.concatenate((up[:200], -up[200:])),
        "ma20_sign": np.concatenate((-up[:200], up[200:])),
        "last_return_sign": np.full(n, -0.001) + np.random.default_rng(2).normal(0, 1e-4, n),
    }
    days = [f"d{i:04d}" for i in range(n)]
    monkeypatch.setattr(
        kk, "_returns", lambda frame, name, cost: pd.Series(series[name], index=days)
    )
    rule = {**kk.KRONOS_KEEP, "reps": 50}
    out = kk.symbol_verdict(None, "BTCUSDT", rule)
    assert out["opponents"] == ["buy_hold", "buy_hold", "ma20_sign"]


def test_rules_are_paired_by_date_not_position() -> None:
    from flow_signals.studies.kronos_keep import aligned

    out = aligned(
        {
            "kronos": pd.Series([1.0, 2.0], index=["2024-01-02", "2024-01-03"]),
            "buy_hold": pd.Series(
                [5.0, 6.0, 7.0], index=["2024-01-01", "2024-01-02", "2024-01-03"]
            ),
        }
    )
    assert out["kronos"].tolist() == [0.0, 1.0, 2.0]
    assert out["buy_hold"].tolist() == [5.0, 6.0, 7.0]

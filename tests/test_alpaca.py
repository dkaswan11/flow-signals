from datetime import UTC, datetime
from pathlib import Path

import pytest

from flow_signals.data.alpaca import (
    AlpacaKeys,
    RateLimiter,
    clamp_end,
    fetch_bars,
    fetch_months,
    guard_url,
    load_keys,
)

FAKE = AlpacaKeys("test-key-id-not-real", "test-secret-not-real")


def _bar(iso: str, px: float) -> dict:
    return {"t": iso, "o": px, "h": px + 1, "l": px - 1, "c": px, "v": 100, "n": 1, "vw": px}


def test_keys_never_appear_in_repr_or_str() -> None:
    assert "test-key" not in repr(FAKE) and "test-secret" not in str(FAKE)


def test_load_keys_reads_the_env_file_and_accepts_both_name_styles(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for name in (
        "ALPACA_API_KEY_ID",
        "ALPACA_API_SECRET_KEY",
        "APCA_API_KEY_ID",
        "APCA_API_SECRET_KEY",
    ):
        monkeypatch.delenv(name, raising=False)
    env = tmp_path / ".env.alpaca"
    assert load_keys(env) is None
    env.write_text("# comment\nALPACA_API_KEY_ID='abc'\nALPACA_API_SECRET_KEY=def\n")
    keys = load_keys(env)
    assert keys is not None and keys.headers()["APCA-API-KEY-ID"] == "abc"
    env.write_text("APCA_API_KEY_ID=x\nAPCA_API_SECRET_KEY=y\n")
    assert load_keys(env).headers()["APCA-API-SECRET-KEY"] == "y"  # type: ignore[union-attr]


def test_alpaca_env_file_variable_overrides_the_default_path(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for name in (
        "ALPACA_API_KEY_ID",
        "ALPACA_API_SECRET_KEY",
        "APCA_API_KEY_ID",
        "APCA_API_SECRET_KEY",
    ):
        monkeypatch.delenv(name, raising=False)
    env = tmp_path / "elsewhere.env"
    env.write_text("ALPACA_API_KEY_ID=dummy-id\nALPACA_API_SECRET_KEY=dummy-secret\n")
    monkeypatch.setenv("ALPACA_ENV_FILE", str(env))
    keys = load_keys()
    assert keys is not None and keys.headers()["APCA-API-KEY-ID"] == "dummy-id"
    monkeypatch.setenv("ALPACA_ENV_FILE", str(tmp_path / "missing.env"))
    assert load_keys() is None  # the override replaces the default path, it does not fall back


def test_only_the_data_and_paper_hosts_are_allowed() -> None:
    assert guard_url("https://data.alpaca.markets/v2/stocks/SPY/bars")
    assert guard_url("https://paper-api.alpaca.markets/v2/account")
    for bad in (
        "https://api.alpaca.markets/v2/orders",
        "http://data.alpaca.markets/x",
        "https://data.alpaca.markets.evil.com/x",
    ):
        with pytest.raises(PermissionError):
            guard_url(bad)


def test_end_is_clamped_to_sixteen_minutes_ago() -> None:
    now = datetime(2026, 11, 27, 18, 0, tzinfo=UTC)
    assert clamp_end(datetime(2026, 11, 28, tzinfo=UTC), now) == datetime(
        2026, 11, 27, 17, 44, tzinfo=UTC
    )


def test_fetch_paginates_sends_headers_and_keeps_regular_hours_only() -> None:
    calls: list[tuple[str, dict]] = []
    pages = [
        {
            "bars": [_bar("2026-11-24T14:29:00Z", 1.0), _bar("2026-11-24T14:30:00Z", 2.0)],
            "next_page_token": "p2",
        },
        {
            "bars": [_bar("2026-11-24T20:59:00Z", 3.0), _bar("2026-11-24T21:00:00Z", 4.0)],
            "next_page_token": None,
        },
    ]

    def transport(url: str, headers: dict) -> dict:
        calls.append((url, headers))
        return pages[len(calls) - 1]

    frame = fetch_bars(
        "SPY",
        datetime(2026, 11, 24, tzinfo=UTC),
        datetime(2026, 11, 25, tzinfo=UTC),
        FAKE,
        transport=transport,
        limiter=RateLimiter(sleep=lambda s: None),
        now=datetime(2026, 11, 27, tzinfo=UTC),
    )
    assert len(calls) == 2 and "page_token=p2" in calls[1][0] and "feed=sip" in calls[0][0]
    assert calls[0][1]["APCA-API-KEY-ID"] == "test-key-id-not-real"
    # 14:29Z = 09:29 ET (pre-open) and 21:00Z = 16:00 ET (after close) are dropped.
    assert frame["close"].tolist() == [2.0, 3.0]
    assert frame["session"].tolist() == ["2026-11-24", "2026-11-24"]
    assert str(frame["ts"].iloc[0]) == "2026-11-24 09:30:00-05:00"


def test_rate_limiter_sleeps_once_the_minute_budget_is_used() -> None:
    t = [0.0]
    slept: list[float] = []
    limiter = RateLimiter(per_minute=2, clock=lambda: t[0], sleep=lambda s: slept.append(s))
    limiter.wait()
    limiter.wait()
    t[0] = 10.0
    limiter.wait()
    assert len(slept) == 1 and 49.9 < slept[0] < 50.1


def test_complete_months_are_cached_and_not_refetched(tmp_path: Path) -> None:
    n = [0]

    def transport(url: str, headers: dict) -> dict:
        n[0] += 1
        return {"bars": [_bar("2026-10-01T15:00:00Z", 5.0)], "next_page_token": None}

    kw = {
        "transport": transport,
        "limiter": RateLimiter(sleep=lambda s: None),
        "now": datetime(2026, 11, 27, tzinfo=UTC),
    }
    first, last = datetime(2026, 10, 1, tzinfo=UTC), datetime(2026, 11, 1, tzinfo=UTC)
    fetch_months("SPY", first, last, FAKE, tmp_path, **kw)
    fetch_months("SPY", first, last, FAKE, tmp_path, **kw)
    assert n[0] == 1 and (tmp_path / "SPY" / "2026-10.parquet").exists()

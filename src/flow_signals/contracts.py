"""Named data shapes shared by every study and the run report.

Parquet columns use these field names. Timestamps are ISO-8601 UTC.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

REPORT_KEYS = (
    "run_id",
    "strategy",
    "venue",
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


@dataclass(frozen=True)
class Bar:
    """OHLCV bar. `ts` is the open time. Taker-buy volume is optional."""

    symbol: str
    venue: str
    ts: str
    timeframe: str
    open: float
    high: float
    low: float
    close: float
    volume: float
    taker_buy_volume: float | None = None


@dataclass(frozen=True)
class TradePrint:
    """One aggressor-signed print. `aggressor` is buy, sell, or unknown."""

    symbol: str
    venue: str
    ts: str
    price: float
    qty: float
    aggressor: str


@dataclass(frozen=True)
class OptionContract:
    """One option quote. Volume and open interest are None when the source lacks them."""

    underlying: str
    ts: str
    expiration: str
    strike: float
    right: str
    bid: float
    ask: float
    volume: float | None = None
    open_interest: float | None = None
    iv: float | None = None
    delta: float | None = None
    gamma: float | None = None


@dataclass(frozen=True)
class Quote:
    symbol: str
    ts: str
    bid: float
    ask: float
    bid_size: float = 0.0
    ask_size: float = 0.0

    @property
    def mid(self) -> float:
        return 0.5 * (self.bid + self.ask)


@dataclass
class RunReport:
    """Shared ranking record. `net_pnl = gross_pnl - fees - slippage_cost - spread_cost`.

    `spread_cost` lives in assumptions and is also copied to the top-level extra
    field so a reader can rebuild net from the pieces. `max_drawdown` is a
    positive fraction of peak equity. `sharpe` is null when a standard deviation
    is not defined.
    """

    run_id: str
    strategy: str
    venue: str
    data_window: dict[str, str]
    n_trades: int
    gross_pnl: float
    fees: float
    slippage_cost: float
    net_pnl: float
    max_drawdown: float
    sharpe: dict[str, Any] | None
    turnover: float
    assumptions: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload["spread_cost"] = float(self.assumptions.get("spread_cost", 0.0))
        missing = [key for key in REPORT_KEYS if key not in payload]
        if missing:
            raise ValueError(f"report missing {missing}")
        return payload


def require_report(payload: dict[str, Any]) -> None:
    missing = [key for key in REPORT_KEYS if key not in payload]
    if missing:
        raise ValueError(f"report missing {missing}")
    window = payload["data_window"]
    for key in ("start", "end", "bar"):
        if key not in window:
            raise ValueError(f"data_window missing {key}")
    sharpe = payload["sharpe"]
    if sharpe is not None:
        for key in ("value", "ci_low", "ci_high", "ci_level", "method"):
            if key not in sharpe:
                raise ValueError(f"sharpe missing {key}")

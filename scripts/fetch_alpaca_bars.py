"""Fetch SPY/QQQ/VIXY 1-minute SIP bars from Alpaca (free plan) and build intraday inputs.

Needs ALPACA_API_KEY_ID / ALPACA_API_SECRET_KEY in the environment or in David's
C:/Users/kaswa/dev/trading/.env.alpaca. Keys are never printed. Market data only; no orders.
Writes (gitignored): data/raw/alpaca/<SYM>/<YYYY-MM>.parquet, data/processed/spy_1m.parquet,
vixy_1m.parquet, qqq_1m.parquet, and intraday_context.parquet (prior-close GEX, its lagged
percentile, prior-close VIX, OPEX flag, half-day flag).
"""

from __future__ import annotations

import sys
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import pandas as pd

from flow_signals.calendar import is_half_day, trim_early_closes
from flow_signals.data.alpaca import fetch_months, load_keys
from flow_signals.preregister import GEX_RULES
from flow_signals.signals.gex import trailing_percentile

RAW = Path("data/raw/alpaca")
OUT = Path("data/processed")
FIRST = datetime(2016, 1, 1, tzinfo=UTC)


def context(spy: pd.DataFrame) -> pd.DataFrame:
    """One row per session. Every column is known before that session opens."""
    sessions = spy.groupby("session")["ts"].max().reset_index(name="last_bar")
    sessions["half_day"] = sessions["session"].map(is_half_day)
    day = pd.to_datetime(sessions["session"])
    sessions["is_opex"] = (day.dt.weekday == 4) & (day.dt.day.between(15, 21))
    dix = pd.read_parquet(OUT / "gex_dix.parquet")
    dix["gex_pct"] = trailing_percentile(dix["gex"].to_numpy(), int(GEX_RULES["pct_window"]))
    vix = pd.read_parquet(OUT / "vix_1d.parquet")[["date", "close"]]
    daily = pd.DataFrame({"session": sessions["session"]})
    daily = daily.merge(
        dix[["date", "gex", "gex_pct"]].rename(columns={"date": "session"}),
        on="session",
        how="left",
    )
    daily = daily.merge(
        vix.rename(columns={"date": "session", "close": "vix"}), on="session", how="left"
    )
    # Lag by one session: the close of d-1 is what is known at the open of d.
    lagged = daily[["gex", "gex_pct", "vix"]].shift(1)
    out = sessions[["session", "half_day", "is_opex"]].copy()
    out["gex"] = lagged["gex"].to_numpy()
    out["gex_pct"] = lagged["gex_pct"].to_numpy()
    out["vix_prior_close"] = lagged["vix"].to_numpy()
    return out.replace({np.inf: np.nan})


def main() -> None:
    keys = load_keys()
    if keys is None:
        print(
            "BLOCKED: no Alpaca keys. David adds ALPACA_API_KEY_ID and ALPACA_API_SECRET_KEY "
            "to C:/Users/kaswa/dev/trading/.env.alpaca (free paper account)."
        )
        sys.exit(2)
    last = datetime.now(UTC)
    OUT.mkdir(parents=True, exist_ok=True)
    frames = {}
    for symbol in sys.argv[1:] or ("SPY", "VIXY", "QQQ"):
        frames[symbol] = trim_early_closes(fetch_months(symbol, FIRST, last, keys, RAW))
        frames[symbol].to_parquet(OUT / f"{symbol.lower()}_1m.parquet", index=False)
        print(
            f"{symbol}: {len(frames[symbol])} bars, {frames[symbol]['session'].nunique()} sessions"
        )
    if "SPY" in frames:
        context(frames["SPY"]).to_parquet(OUT / "intraday_context.parquet", index=False)


if __name__ == "__main__":
    main()

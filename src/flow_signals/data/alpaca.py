"""Alpaca historical minute bars (free Basic plan: SIP history ending >= 15 minutes ago).

Keys come from the environment or from a local env file David creates himself
(default C:/Users/kaswa/dev/trading/.env.alpaca). They are never printed, logged,
cached, or committed; `AlpacaKeys` redacts itself in repr. Only the market-data host
and the paper-trading host are allowed; the live trading host is refused.
"""

from __future__ import annotations

import json
import os
import time
import urllib.parse
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd

DATA_HOST = "data.alpaca.markets"
PAPER_HOST = "paper-api.alpaca.markets"
ALLOWED_HOSTS = frozenset({DATA_HOST, PAPER_HOST})
DEFAULT_ENV_FILE = Path("C:/Users/kaswa/dev/trading/.env.alpaca")
SIP_DELAY = timedelta(minutes=16)  # free plan: SIP bars must end at least 15 min ago
MAX_PER_MINUTE = 180  # documented limit is 200 historical calls/min
NY = ZoneInfo("America/New_York")
KEY_NAMES = (
    ("ALPACA_API_KEY_ID", "ALPACA_API_SECRET_KEY"),
    ("APCA_API_KEY_ID", "APCA_API_SECRET_KEY"),
)

Transport = Callable[[str, dict[str, str]], dict]


@dataclass(frozen=True)
class AlpacaKeys:
    key_id: str = field(repr=False)
    secret: str = field(repr=False)

    def __repr__(self) -> str:
        return "AlpacaKeys(<redacted>)"

    def headers(self) -> dict[str, str]:
        return {"APCA-API-KEY-ID": self.key_id, "APCA-API-SECRET-KEY": self.secret}


def _parse_env_file(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        name, _, value = line.partition("=")
        values[name.strip().removeprefix("export ").strip()] = value.strip().strip("'\"")
    return values


def load_keys(env_file: Path | None = None) -> AlpacaKeys | None:
    """Keys from the process environment first, then the env file. None if absent."""
    sources = [dict(os.environ)]
    path = env_file or Path(os.environ.get("ALPACA_ENV_FILE", DEFAULT_ENV_FILE))
    if path.exists():
        sources.append(_parse_env_file(path))
    for source in sources:
        for key_name, secret_name in KEY_NAMES:
            if source.get(key_name) and source.get(secret_name):
                return AlpacaKeys(source[key_name], source[secret_name])
    return None


def guard_url(url: str) -> str:
    host = urllib.parse.urlparse(url).hostname or ""
    if urllib.parse.urlparse(url).scheme != "https" or host not in ALLOWED_HOSTS:
        raise PermissionError(f"refusing non-allowlisted Alpaca host: {host!r}")
    return url


def _urllib_transport(url: str, headers: dict[str, str]) -> dict:
    req = urllib.request.Request(guard_url(url), headers={**headers, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as resp:
        return json.loads(resp.read())


@dataclass
class RateLimiter:
    per_minute: int = MAX_PER_MINUTE
    stamps: list[float] = field(default_factory=list)
    clock: Callable[[], float] = time.monotonic
    sleep: Callable[[float], None] = time.sleep

    def wait(self) -> None:
        now = self.clock()
        self.stamps = [t for t in self.stamps if now - t < 60.0]
        if len(self.stamps) >= self.per_minute:
            self.sleep(60.0 - (now - self.stamps[0]) + 0.01)
        self.stamps.append(self.clock())


def clamp_end(end: datetime, now: datetime | None = None) -> datetime:
    latest = (now or datetime.now(UTC)) - SIP_DELAY
    return min(end, latest)


def fetch_bars(
    symbol: str,
    start: datetime,
    end: datetime,
    keys: AlpacaKeys,
    *,
    transport: Transport = _urllib_transport,
    limiter: RateLimiter | None = None,
    now: datetime | None = None,
) -> pd.DataFrame:
    """All 1-minute SIP bars in [start, end), split- and dividend-adjusted, paginated."""
    end = clamp_end(end, now)
    limiter = limiter or RateLimiter()
    params = {
        "timeframe": "1Min",
        "start": start.astimezone(UTC).isoformat().replace("+00:00", "Z"),
        "end": end.astimezone(UTC).isoformat().replace("+00:00", "Z"),
        "feed": "sip",
        "adjustment": "all",
        "limit": "10000",
        "sort": "asc",
    }
    rows: list[dict] = []
    token: str | None = None
    while True:
        query = dict(params, **({"page_token": token} if token else {}))
        url = f"https://{DATA_HOST}/v2/stocks/{symbol}/bars?" + urllib.parse.urlencode(query)
        limiter.wait()
        body = transport(guard_url(url), keys.headers())
        rows.extend(body.get("bars") or [])
        token = body.get("next_page_token")
        if not token:
            break
    return to_rth_frame(rows)


def to_rth_frame(rows: list[dict]) -> pd.DataFrame:
    """Alpaca bar dicts -> regular-hours 1-minute bars with NY start times and a session."""
    cols = ["ts", "open", "high", "low", "close", "volume", "session"]
    if not rows:
        return pd.DataFrame(columns=cols)
    frame = pd.DataFrame(rows).rename(
        columns={"t": "ts", "o": "open", "h": "high", "l": "low", "c": "close", "v": "volume"}
    )
    frame["ts"] = pd.to_datetime(frame["ts"], utc=True).dt.tz_convert(NY)
    minutes = frame["ts"].dt.hour * 60 + frame["ts"].dt.minute
    frame = frame[(minutes >= 9 * 60 + 30) & (minutes < 16 * 60)].copy()
    frame["session"] = frame["ts"].dt.strftime("%Y-%m-%d")
    for col in ("open", "high", "low", "close", "volume"):
        frame[col] = frame[col].astype(float)
    return frame[cols].drop_duplicates("ts").sort_values("ts").reset_index(drop=True)


def fetch_months(
    symbol: str,
    first: datetime,
    last: datetime,
    keys: AlpacaKeys,
    cache: Path,
    **kwargs: object,
) -> pd.DataFrame:
    """Month-by-month fetch with a parquet cache; finished months are never refetched."""
    folder = cache / symbol
    folder.mkdir(parents=True, exist_ok=True)
    frames = []
    month = datetime(first.year, first.month, 1, tzinfo=UTC)
    while month < last:
        nxt = datetime(month.year + month.month // 12, month.month % 12 + 1, 1, tzinfo=UTC)
        path = folder / f"{month:%Y-%m}.parquet"
        complete = nxt <= clamp_end(nxt, kwargs.get("now"))  # type: ignore[arg-type]
        if path.exists() and complete:
            frames.append(pd.read_parquet(path))
        else:
            part = fetch_bars(symbol, month, min(nxt, last), keys, **kwargs)  # type: ignore[arg-type]
            if complete:
                part.to_parquet(path, index=False)
            frames.append(part)
        month = nxt
    return pd.concat(frames, ignore_index=True) if frames else to_rth_frame([])

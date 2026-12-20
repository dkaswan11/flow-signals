"""Alpaca PAPER client for VPS-1. Fails closed: it can't reach the live trading host.

- Trading calls go to PAPER_BASE only. Every URL is checked before use: https, an exact host
  match, and never the live host api.alpaca.markets.
- Market data goes to data.alpaca.markets (read-only).
- In dry-run mode every order endpoint (/v2/orders, any verb) raises DryRunViolation before any
  network call. Dry runs read market data only.
- Keys come from flow_signals.data.alpaca.load_keys (the .env.alpaca loader). They are never
  printed, logged or stored, and AlpacaKeys redacts itself in repr.
"""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from typing import Any

from flow_signals.data.alpaca import AlpacaKeys

PAPER_BASE = "https://paper-api.alpaca.markets"
DATA_BASE = "https://data.alpaca.markets"
PAPER_HOST = "paper-api.alpaca.markets"
DATA_HOST = "data.alpaca.markets"
LIVE_HOST = "api.alpaca.markets"
ORDER_PATH = "/v2/orders"

Transport = Callable[[str, str, dict[str, str], bytes | None], Any]


class LiveEndpointRefused(PermissionError):
    pass


class DryRunViolation(RuntimeError):
    pass


class ExtendedHoursRefused(PermissionError):
    pass


def assert_regular_hours(body: dict[str, Any] | None) -> None:
    """Orders trade the regular session only: any truthy extended_hours is refused."""

    if body and body.get("extended_hours"):
        raise ExtendedHoursRefused(
            "refusing an order with extended_hours set (regular session only)"
        )


def assert_paper_url(url: str) -> str:
    """Allow only https to the paper trading host or the market-data host. Fail closed."""

    parsed = urllib.parse.urlparse(url)
    host = parsed.hostname or ""
    if parsed.scheme != "https" or host == LIVE_HOST or host not in {PAPER_HOST, DATA_HOST}:
        raise LiveEndpointRefused(f"refusing Alpaca URL host {host!r} (paper/data only)")
    if host == DATA_HOST and parsed.path.startswith(ORDER_PATH):
        raise LiveEndpointRefused("order paths exist only on the paper trading host")
    return url


# Checked once at import as well: a mistyped base can never reach production.
assert_paper_url(PAPER_BASE + "/v2/account")
assert_paper_url(DATA_BASE + "/v2/stocks/SPY/trades/latest")


def urllib_transport(method: str, url: str, headers: dict[str, str], body: bytes | None) -> Any:
    req = urllib.request.Request(url, data=body, method=method, headers=headers)
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                raw = resp.read()
                return json.loads(raw) if raw else {}
        except urllib.error.HTTPError as exc:
            if exc.code not in (429, 500, 502, 503) or attempt == 2:
                raise
            time.sleep(2 * (attempt + 1))
    raise AssertionError("unreachable")


class PaperBroker:
    def __init__(self, keys: AlpacaKeys, *, dry_run: bool, transport: Transport | None = None):
        self._keys = keys
        self.dry_run = dry_run
        self._transport = transport or urllib_transport
        self.calls: list[tuple[str, str]] = []  # (method, url without query), for audit

    def _call(self, method: str, url: str, body: dict[str, Any] | None = None) -> Any:
        assert_paper_url(url)
        path = urllib.parse.urlparse(url).path
        if path.startswith(ORDER_PATH) and self.dry_run:
            raise DryRunViolation(f"dry run: refusing {method} {path}")
        if path.startswith(ORDER_PATH):
            assert_regular_hours(body)
        self.calls.append((method, url.split("?", 1)[0]))
        headers = {**self._keys.headers(), "Accept": "application/json"}
        data = None
        if body is not None:
            headers["Content-Type"] = "application/json"
            data = json.dumps(body).encode()
        return self._transport(method, url, headers, data)

    # ---- market data (read-only; allowed in dry run)
    def put_snapshots(self, underlying: str, exp_gte: str, exp_lte: str) -> dict[str, Any]:
        out: dict[str, Any] = {}
        token = None
        while True:
            params = {
                "type": "put",
                "expiration_date_gte": exp_gte,
                "expiration_date_lte": exp_lte,
                "feed": "indicative",
                "limit": "1000",
            }
            if token:
                params["page_token"] = token
            query = urllib.parse.urlencode(params)
            url = f"{DATA_BASE}/v1beta1/options/snapshots/{underlying}?{query}"
            page = self._call("GET", url)
            out.update(page.get("snapshots") or {})
            token = page.get("next_page_token")
            if not token:
                return out

    def chain_snapshots(
        self, underlying: str, exp_gte: str, exp_lte: str, strike_lo: float, strike_hi: float
    ) -> dict[str, Any]:
        """Puts and calls in a strike range (for the gamma profile and walls)."""

        out: dict[str, Any] = {}
        token = None
        while True:
            params = {
                "expiration_date_gte": exp_gte,
                "expiration_date_lte": exp_lte,
                "strike_price_gte": f"{strike_lo:.2f}",
                "strike_price_lte": f"{strike_hi:.2f}",
                "feed": "indicative",
                "limit": "1000",
            }
            if token:
                params["page_token"] = token
            query = urllib.parse.urlencode(params)
            page = self._call("GET", f"{DATA_BASE}/v1beta1/options/snapshots/{underlying}?{query}")
            out.update(page.get("snapshots") or {})
            token = page.get("next_page_token")
            if not token:
                return out

    def option_snapshots(self, symbols: list[str]) -> dict[str, Any]:
        q = urllib.parse.urlencode({"symbols": ",".join(symbols), "feed": "indicative"})
        return dict(
            self._call("GET", f"{DATA_BASE}/v1beta1/options/snapshots?{q}").get("snapshots") or {}
        )

    def option_contracts(self, underlying: str, exp_gte: str, exp_lte: str) -> list[dict[str, Any]]:
        """Contract metadata with open_interest (paper trading host, GET only)."""

        out: list[dict[str, Any]] = []
        token = None
        while True:
            params = {
                "underlying_symbols": underlying,
                "expiration_date_gte": exp_gte,
                "expiration_date_lte": exp_lte,
                "limit": "10000",
            }
            if token:
                params["page_token"] = token
            query = urllib.parse.urlencode(params)
            page = self._call("GET", f"{PAPER_BASE}/v2/options/contracts?{query}")
            out += list(page.get("option_contracts") or [])
            token = page.get("next_page_token")
            if not token:
                return out

    def daily_bars(
        self, symbols: list[str], start: str, end: str
    ) -> dict[str, list[dict[str, Any]]]:
        """Daily SIP bars (split- and dividend-adjusted) keyed by symbol."""

        out: dict[str, list[dict[str, Any]]] = {}
        token = None
        while True:
            params = {
                "symbols": ",".join(symbols),
                "timeframe": "1Day",
                "start": start,
                "end": end,
                "feed": "sip",
                "adjustment": "all",
                "limit": "10000",
            }
            if token:
                params["page_token"] = token
            query = urllib.parse.urlencode(params)
            page = self._call("GET", f"{DATA_BASE}/v2/stocks/bars?{query}")
            for sym, rows in (page.get("bars") or {}).items():
                out.setdefault(sym, []).extend(rows)
            token = page.get("next_page_token")
            if not token:
                return out

    def latest_price(self, symbol: str) -> float:
        url = f"{DATA_BASE}/v2/stocks/{symbol}/trades/latest?feed=iex"
        return float(self._call("GET", url)["trade"]["p"])

    # ---- orders (paper only; refused in dry run)
    def submit_order(self, payload: dict[str, Any]) -> dict[str, Any]:
        return dict(self._call("POST", PAPER_BASE + ORDER_PATH, payload))

    def get_order(self, order_id: str) -> dict[str, Any]:
        return dict(self._call("GET", f"{PAPER_BASE}{ORDER_PATH}/{order_id}"))

    def replace_order(self, order_id: str, limit_price: str) -> dict[str, Any]:
        body = {"limit_price": limit_price, "time_in_force": "day"}
        return dict(self._call("PATCH", f"{PAPER_BASE}{ORDER_PATH}/{order_id}", body))

    def cancel_order(self, order_id: str) -> None:
        self._call("DELETE", f"{PAPER_BASE}{ORDER_PATH}/{order_id}")

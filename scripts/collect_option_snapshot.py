"""One public Yahoo options snapshot. Research only. Writes JSONL, sends no orders."""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from datetime import UTC, datetime
from pathlib import Path

from flow_signals.preregister import GEX
from flow_signals.signals.options_flow import contract_dollar_gamma

OUT = Path("data/processed/option_snapshot.jsonl")
SYMBOLS = ("SPY", "QQQ", "AAPL")


def _opener() -> tuple[urllib.request.OpenerDirector, str]:
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor())
    request = urllib.request.Request("https://fc.yahoo.com", headers={"User-Agent": "Mozilla/5.0"})
    try:
        opener.open(request, timeout=20)
    except urllib.error.HTTPError:
        pass
    crumb_url = "https://query1.finance.yahoo.com/v1/test/getcrumb"
    crumb_req = urllib.request.Request(crumb_url, headers={"User-Agent": "Mozilla/5.0"})
    crumb = opener.open(crumb_req, timeout=20).read().decode()
    return opener, crumb


MAX_DAYS = 60
# Yahoo stamps an expiry at 00:00 UTC on its date; the options stop trading at the
# 16:00 New York close, about 21:00 UTC (an hour off in summer and on half days).
CLOSE_OFFSET_S = 21 * 3600


def _chain(
    opener: urllib.request.OpenerDirector, crumb: str, symbol: str, expiry: int | None = None
) -> dict:
    url = f"https://query2.finance.yahoo.com/v7/finance/options/{symbol}?crumb={crumb}"
    if expiry is not None:
        url += f"&date={expiry}"
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    return json.loads(opener.open(req, timeout=40).read())


def chains(opener: urllib.request.OpenerDirector, crumb: str, symbol: str) -> dict:
    """Merge every expiry within MAX_DAYS into one payload shaped like a single chain."""
    first = _chain(opener, crumb, symbol)
    result = first["optionChain"]["result"][0]
    horizon = datetime.now(UTC).timestamp() + MAX_DAYS * 86_400
    merged = {"calls": [], "puts": []}
    for expiry in result.get("expirationDates", []):
        if expiry > horizon:
            break
        block = _chain(opener, crumb, symbol, expiry)["optionChain"]["result"][0]
        for options in block["options"]:
            merged["calls"].extend(options.get("calls", []))
            merged["puts"].extend(options.get("puts", []))
    result["options"] = [merged]
    return first


def summarize(payload: dict, fetched_at: str) -> dict:
    result = payload["optionChain"]["result"][0]
    spot = float(result["quote"]["regularMarketPrice"])
    symbol = result["underlyingSymbol"]
    div = float(GEX["div_etf"] if symbol in {"SPY", "QQQ"} else GEX["div_single"])
    rate = float(GEX["rate"])
    now = datetime.now(UTC)
    gex = 0.0
    priced = 0
    skipped = 0
    call_vol = put_vol = call_oi = put_oi = 0.0
    for side_name, right in (("calls", "C"), ("puts", "P")):
        for option in result["options"][0][side_name]:
            volume = float(option.get("volume") or 0)
            oi = float(option.get("openInterest") or 0)
            if right == "C":
                call_vol += volume
                call_oi += oi
            else:
                put_vol += volume
                put_oi += oi
            iv = float(option.get("impliedVolatility") or 0)
            expiry = datetime.fromtimestamp(int(option["expiration"]) + CLOSE_OFFSET_S, UTC)
            t_years = (expiry - now).total_seconds() / (365.25 * 24 * 3600)
            if oi <= 0 or iv < 0.01 or iv > 3 or t_years <= 0:
                skipped += 1
                continue
            gex += contract_dollar_gamma(
                spot=spot,
                strike=float(option["strike"]),
                t_years=t_years,
                iv=iv,
                open_interest=oi,
                right=right,
                rate=rate,
                div=div,
            )
            priced += 1
    return {
        "symbol": symbol,
        "fetched_at": fetched_at,
        "spot": spot,
        "gex_1pct": gex,
        "contracts_priced": priced,
        "contracts_skipped": skipped,
        "call_volume": call_vol,
        "put_volume": put_vol,
        "call_open_interest": call_oi,
        "put_open_interest": put_oi,
        "volume_over_oi": (
            None if (call_oi + put_oi) == 0 else (call_vol + put_vol) / (call_oi + put_oi)
        ),
        "source": "yahoo_options_chart_research_only",
        "expiries_within_days": MAX_DAYS,
        "note": "One session of chains. Not a backtest of returns.",
    }


def main() -> None:
    opener, crumb = _opener()
    fetched = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    OUT.parent.mkdir(parents=True, exist_ok=True)
    with OUT.open("w", encoding="utf-8") as handle:
        for symbol in SYMBOLS:
            row = summarize(chains(opener, crumb, symbol), fetched)
            handle.write(json.dumps(row) + "\n")
            print(json.dumps(row))


if __name__ == "__main__":
    main()

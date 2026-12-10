"""TradingView alert emails -> daily rows for the R5 forward ledger (docs/STARTUPIO_ALERTS.md).

Alert bodies carry records "SUFWD1|key=value|...|end" rendered by the templates below. Parsing is
pure (no I/O, no network, no credentials); emails arrive as JSON-lines files written by an outside
agent. Columns follow the 28-column export layout by position (load.COLUMNS); the two "X Bar 2"
plots share one title, so they cannot be addressed from an alert and stay blank.
"""

from __future__ import annotations

import html
import re
from dataclasses import dataclass, field, replace
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

NY = ZoneInfo("America/New_York")
TEMPLATES = {
    "BRAVO": (
        "SUFWD1|ind=BRAVO|tf={{interval}}|t={{ticker}}|x={{exchange}}|bt={{time}}|fired={{timenow}}"
        "|o={{open}}|h={{high}}|l={{low}}|c={{close}}|v={{volume}}"
        '|cu={{plot("Continuation Up Signal")}}|cd={{plot("Continuation Down Signal")}}'
        '|ut={{plot("Up Triangle")}}|dt={{plot("Down Triangle")}}|us={{plot("Up Square")}}'
        '|dq={{plot("Down Square")}}|dc={{plot("Down Circle")}}|uc={{plot("Up Circle")}}'
        '|ob={{plot("Overbought Signal")}}|os={{plot("Oversold Signal")}}'
        '|x1u={{plot("X Bar 1 Up")}}|x1d=NaN|ds=NaN|dr=NaN|wbu=NaN|wbe=NaN|end'
    ),
    "BRAVO2": (
        "SUFWD1|ind=BRAVO2|tf={{interval}}|t={{ticker}}|x={{exchange}}|bt={{time}}"
        '|fired={{timenow}}|x1d={{plot("x1d")}}|ds={{plot("ds")}}|dr={{plot("dr")}}'
        '|wbu={{plot("wbu")}}|wbe={{plot("wbe")}}|end'
    ),
    "ECHO": (
        "SUFWD1|ind=ECHO|tf={{interval}}|t={{ticker}}|x={{exchange}}|bt={{time}}|fired={{timenow}}"
        '|fv={{plot("Flow Value")}}|pc={{plot("Positive Cross Event")}}'
        '|nc={{plot("Negative Cross Event")}}|end'
    ),
    "MOUNTAIN": (
        "SUFWD1|ind=MOUNTAIN|tf={{interval}}|t={{ticker}}|x={{exchange}}|bt={{time}}"
        '|fired={{timenow}}|fl={{plot("Flow Level")}}|end'
    ),
}
FIELDS = {
    "BRAVO": {
        "o": "open",
        "h": "high",
        "l": "low",
        "c": "close",
        "v": "volume",
        "cu": "cont_up",
        "cd": "cont_down",
        "ut": "up_triangle",
        "dt": "down_triangle",
        "us": "up_square",
        "dq": "down_square",
        "dc": "down_circle",
        "uc": "up_circle",
        "ob": "overbought",
        "os": "oversold",
        "x1u": "xbar1_up",
        "x1d": "xbar1_down",
        "ds": "dyn_support",
        "dr": "dyn_resistance",
        "wbu": "white_bull",
        "wbe": "white_bear",
    },
    "BRAVO2": {
        "x1d": "xbar1_down",
        "ds": "dyn_support",
        "dr": "dyn_resistance",
        "wbu": "white_bull",
        "wbe": "white_bear",
    },
    "ECHO": {"fv": "flow_value", "pc": "pos_cross", "nc": "neg_cross"},
    "MOUNTAIN": {"fl": "flow_level"},
}
RELAY = "BRAVO2"
TAIL = frozenset(FIELDS[RELAY].values())
# First bar day with a BRAVO2 relay alert (NVDA, bt 2026-12-08T14:30:00Z, Gmail 1a257768dde4707c).
# BRAVO emails for earlier bars carry Bravo's five late plots as unrendered {{plot_N}} (20-plot
# limit): those tail fields count as missing, and such a session is complete without its tail.
RELAY_CUTOVER = date(2026, 12, 8)
PLACEHOLDER = re.compile(r"\{\{[^{}]*\}\}")
FLAG_COLUMNS = frozenset(
    {
        "cont_up",
        "cont_down",
        "up_triangle",
        "down_triangle",
        "up_square",
        "down_square",
        "down_circle",
        "up_circle",
        "overbought",
        "oversold",
        "xbar1_up",
        "xbar1_down",
        "white_bull",
        "white_bear",
        "pos_cross",
        "neg_cross",
        "flow_level",
    }
)
CARRIED = tuple(dict.fromkeys(c for f in FIELDS.values() for c in f.values()))
DAILY = "1D"
DAILY_OPEN = (9, 30, 0)
RECORD = re.compile(r"SUFWD1\|(.*?)\|end")
HEAD = ("ind", "tf", "t", "x", "bt", "fired")


@dataclass(frozen=True)
class AlertRecord:
    message_id: str
    received: str
    indicator: str
    timeframe: str
    ticker: str
    exchange: str
    bar_time: str
    bar_day: str
    fired: str
    values: dict[str, str] = field(hash=False, compare=False)
    missing: frozenset[str] = field(default=frozenset(), hash=False, compare=False)

    @property
    def key(self) -> tuple[str, str, str, str]:
        return (self.ticker, self.timeframe, self.indicator, self.bar_time)


@dataclass(frozen=True)
class Reject:
    message_id: str
    reason: str
    record: str


def plot_titles(indicators: tuple[str, ...] | None = None) -> dict[str, str]:
    """Template key -> plot title, read from the templates themselves. By default only the
    indicators whose titles are export header names (the relay's titles are its own plot names)."""

    out = {}
    for ind, tpl in TEMPLATES.items():
        if (indicators is None and ind == RELAY) or (indicators and ind not in indicators):
            continue
        for key, title in re.findall(r'\|(\w+)=\{\{plot\("([^"]+)"\)\}\}', tpl):
            out[key] = title
    return out


def utc_instant(raw: str) -> datetime:
    t = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    return t if t.tzinfo else t.replace(tzinfo=UTC)


def timeframe(raw: str) -> str:
    return DAILY if raw.upper() in ("1D", "D") else raw


def _value(col: str, raw: str) -> str:
    if raw.lower() in ("nan", ""):
        return "0" if col in FLAG_COLUMNS else ""
    float(raw)
    return raw


def parse(body: str, envelope: dict[str, str]) -> tuple[list[AlertRecord], list[Reject]]:
    """All SUFWD1 records in one email body. Entities are unescaped and whitespace is removed
    before matching (no field contains spaces), so soft line wraps inside a record are harmless."""

    mid = str(envelope.get("id", ""))
    text = re.sub(r"\s+", "", html.unescape(body or ""))
    records, rejects = [], []
    for raw in RECORD.findall(text):
        try:
            records.append(_record(raw, mid, str(envelope.get("date", ""))))
        except (KeyError, ValueError) as exc:
            rejects.append(Reject(mid, str(exc).strip("'\""), raw[:200]))
    return records, rejects


def _pre_relay_tail(kv: dict[str, str]) -> set[str]:
    """Tail keys of a BRAVO record for a bar before RELAY_CUTOVER whose whole value is one
    {{...}} placeholder."""

    if kv.get("ind", "").upper() != "BRAVO":
        return set()
    try:
        day = utc_instant(kv.get("bt", "")).astimezone(NY).date()
    except ValueError:
        return set()
    if day >= RELAY_CUTOVER:
        return set()
    return {k for k in FIELDS[RELAY] if PLACEHOLDER.fullmatch(kv.get(k, ""))}


def _record(raw: str, mid: str, received: str) -> AlertRecord:
    parts = raw.split("|")
    kv = dict(p.split("=", 1) for p in parts if "=" in p)
    blank = _pre_relay_tail(kv)
    if any("{{" in p or "plot(" in p for p in parts if p.split("=", 1)[0] not in blank):
        raise ValueError("unresolved placeholder")
    for part in parts:
        if "=" not in part:
            raise ValueError(f"malformed field {part!r}")
    kv.update(dict.fromkeys(blank, "NaN"))
    absent = [k for k in HEAD if not kv.get(k)]
    if absent:
        raise KeyError(f"missing {','.join(absent)}")
    ind = kv["ind"].upper()
    if ind not in FIELDS:
        raise ValueError(f"unknown indicator {ind}")
    values, missing = {}, set()
    for k, col in FIELDS[ind].items():
        if k not in kv:
            raise KeyError(f"missing {k}")
        if col in TAIL and ind in ("BRAVO", RELAY) and kv[k].lower() in ("nan", ""):
            values[col] = ""
            missing.add(col)
            continue
        try:
            values[col] = _value(col, kv[k])
        except ValueError:
            raise ValueError(f"not a number: {k}={kv[k]}") from None
    bar = utc_instant(kv["bt"])
    fired = utc_instant(kv["fired"])
    if timeframe(kv["tf"]) == DAILY:
        local = bar.astimezone(NY)
        if (local.hour, local.minute, local.second) != DAILY_OPEN:
            raise ValueError(f"daily bar time {local:%H:%M} ET is not the 09:30 session open")
    return AlertRecord(
        mid,
        received,
        ind,
        timeframe(kv["tf"]),
        kv["t"].upper(),
        kv["x"].upper(),
        bar.astimezone(UTC).isoformat().replace("+00:00", "Z"),
        bar.astimezone(NY).date().isoformat(),
        fired.astimezone(UTC).isoformat().replace("+00:00", "Z"),
        values,
        frozenset(missing),
    )


NYSE_HOLIDAYS = frozenset(
    date.fromisoformat(d)
    for d in ("2026-12-25", "2027-01-01", "2027-01-18", "2027-02-15", "2027-03-26")
)
CALENDAR = (date(2026, 12, 1), date(2027, 3, 31))
SESSION_CLOSED_AFTER = (16, 30)


def sessions(after: date, through: date) -> list[date]:
    """NYSE sessions in (after, through]. Raises outside the hard-coded holiday range."""

    if through > CALENDAR[1] or after < CALENDAR[0] - timedelta(days=10):
        raise ValueError(f"NYSE calendar only covers {CALENDAR[0]}..{CALENDAR[1]}")
    out, d = [], after + timedelta(days=1)
    while d <= through:
        if d.weekday() < 5 and d not in NYSE_HOLIDAYS:
            out.append(d)
        d += timedelta(days=1)
    return out


def last_closed_session(now: datetime) -> date:
    local = now.astimezone(NY)
    d = local.date()
    if (local.hour, local.minute) < SESSION_CLOSED_AFTER or d.weekday() >= 5 or d in NYSE_HOLIDAYS:
        d -= timedelta(days=1)
    while d.weekday() >= 5 or d in NYSE_HOLIDAYS:
        d -= timedelta(days=1)
    return d


def render(
    indicator: str,
    row: dict[str, str],
    ticker: str,
    exchange: str,
    bar_time: str,
    fired: str,
    tf: str = DAILY,
) -> str:
    """The text a template produces for one export row (blank values render as NaN)."""

    keys = {v: k for k, v in FIELDS[indicator].items()}
    parts = [f"SUFWD1|ind={indicator}|tf={tf}|t={ticker}|x={exchange}|bt={bar_time}|fired={fired}"]
    parts += [f"{keys[col]}={row.get(col) or 'NaN'}" for col in FIELDS[indicator].values()]
    return "|".join(parts) + "|end"


def dedupe(records: list[AlertRecord]) -> tuple[list[AlertRecord], list[dict[str, str]]]:
    """One record per (ticker, timeframe, indicator, bar_time): the earliest fired wins; a later
    record with different values is a conflict (logged), identical values are a plain duplicate."""

    best: dict[tuple[str, str, str, str], AlertRecord] = {}
    for r in sorted(records, key=lambda r: (r.fired, r.message_id)):
        best.setdefault(r.key, r)
    conflicts = []
    seen: set[tuple[str, ...]] = set()
    for r in sorted(records, key=lambda r: (r.key, r.fired, r.message_id)):
        keep = best[r.key]
        if r is keep or r.values == keep.values:
            continue
        sig = (*r.key, r.message_id)
        if sig in seen:
            continue
        seen.add(sig)
        diff = sorted(c for c in r.values if r.values[c] != keep.values.get(c))
        conflicts.append(
            {
                "ticker": r.ticker,
                "timeframe": r.timeframe,
                "indicator": r.indicator,
                "bar_time": r.bar_time,
                "kept_message": keep.message_id,
                "kept_fired": keep.fired,
                "dropped_message": r.message_id,
                "dropped_fired": r.fired,
                "columns": ";".join(diff),
            }
        )
    return sorted(best.values(), key=lambda r: r.key), conflicts


def _differs(a: str, b: str) -> bool:
    try:
        return float(a) != float(b)
    except ValueError:
        return a != b


def merge_relay(kept: list[AlertRecord]) -> tuple[list[AlertRecord], list[dict[str, str]]]:
    """Fill each BRAVO record's missing tail columns from the BRAVO2 relay record of the same bar.
    A value BRAVO already has is never overwritten; if the relay disagrees, BRAVO is kept and a
    conflict row is logged. Relay records stay in the list (their message ids are reported)."""

    relay = {(r.ticker, r.timeframe, r.bar_time): r for r in kept if r.indicator == RELAY}
    out, conflicts = [], []
    for r in kept:
        b2 = relay.get((r.ticker, r.timeframe, r.bar_time)) if r.indicator == "BRAVO" else None
        if b2 is None:
            out.append(r)
            continue
        values, missing, diff = dict(r.values), set(r.missing), []
        for col in sorted(TAIL - b2.missing):
            if col in missing:
                values[col] = b2.values[col]
                missing.discard(col)
            elif _differs(values[col], b2.values[col]):
                diff.append(col)
        if diff:
            conflicts.append(
                {
                    "ticker": r.ticker,
                    "timeframe": r.timeframe,
                    "indicator": RELAY,
                    "bar_time": r.bar_time,
                    "kept_message": r.message_id,
                    "kept_fired": r.fired,
                    "dropped_message": b2.message_id,
                    "dropped_fired": b2.fired,
                    "columns": ";".join(diff),
                }
            )
        out.append(replace(r, values=values, missing=frozenset(missing)))
    return out, conflicts


def alert_row(day: str, parts: dict[str, AlertRecord], columns: tuple[str, ...]) -> list[str]:
    """One 28-column daily row from the BRAVO/ECHO(/MOUNTAIN) records of a bar (the relay's values
    are already merged into BRAVO)."""

    vals: dict[str, str] = {"time": day}
    for ind, rec in parts.items():
        if ind != RELAY:
            vals.update(rec.values)
    return [vals.get(c, "") for c in columns]


def daily_bars(
    kept: list[AlertRecord], tickers: tuple[str, ...], base_last: dict[str, str], through: str
) -> list[dict[str, object]]:
    """Status per (ticker, bar day): ok (BRAVO and ECHO, and BRAVO's five relay-tail columns all
    present after the merge; before RELAY_CUTOVER the tail may stay blank), partial (anything
    less, e.g. Dynamic Resistance still missing or the relay alone) or missing (an expected
    session after the base export's last bar, up to `through`, with no alert at all)."""

    by: dict[tuple[str, str], dict[str, AlertRecord]] = {}
    for r in kept:
        if r.timeframe == DAILY and r.ticker in tickers:
            by.setdefault((r.ticker, r.bar_day), {})[r.indicator] = r
    for t in tickers:
        if t not in base_last:
            continue
        for d in sessions(date.fromisoformat(base_last[t]), date.fromisoformat(through)):
            by.setdefault((t, d.isoformat()), {})
    out = []
    for (t, d), parts in sorted(by.items()):
        bravo = parts.get("BRAVO")
        tail_ok = bravo is not None and (not bravo.missing or date.fromisoformat(d) < RELAY_CUTOVER)
        complete = tail_ok and "ECHO" in parts
        status = "ok" if complete else ("partial" if parts else "missing")
        out.append({"ticker": t, "bar_day": d, "status": status, "parts": parts})
    return out


def contiguous_tail(
    bars: list[dict[str, object]], ticker: str, after: str, through: str
) -> list[dict]:
    """The ok bars on consecutive expected sessions right after `after`; stops at the first
    session that is partial or missing, so the merged file never has a gap."""

    ok = {b["bar_day"]: b for b in bars if b["ticker"] == ticker and b["status"] == "ok"}
    tail = []
    for d in sessions(date.fromisoformat(after), date.fromisoformat(through)):
        b = ok.get(d.isoformat())
        if b is None:
            break
        tail.append(b)
    return tail

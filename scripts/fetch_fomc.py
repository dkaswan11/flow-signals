"""Scheduled FOMC announcement dates, 2000 onward, from federalreserve.gov (public pages).

Historical years come from fomchistorical<year>.htm ("<h5>March 18 Meeting - 2008</h5>";
conference calls, notation votes, and meetings marked unscheduled or cancelled are dropped). Recent years come from
fomccalendars.htm (month + "27-28" cells; notation votes and unscheduled entries dropped).
The announcement day is the meeting's last day. Writes data/processed/fomc_dates.csv
(date, label, source) and keeps the raw pages in data/raw/fomc/. No account, no key.
"""

from __future__ import annotations

import re
import sys
import time
import urllib.request
from pathlib import Path

import pandas as pd

UA = {"User-Agent": "Mozilla/5.0 (research)"}
BASE = "https://www.federalreserve.gov/monetarypolicy/"
RAW = Path("data/raw/fomc")
OUT = Path("data/processed/fomc_dates.csv")
FIRST_YEAR = 2000
MONTHS = {
    m: i
    for i, m in enumerate(
        "January February March April May June July August September October November "
        "December".split(),
        start=1,
    )
}
ABBR = {m[:3]: i for m, i in MONTHS.items()}
HIST = re.compile(r"<h5[^>]*>\s*([^<]*?)\s+Meeting\s*(\([^)]*\))?\s*-\s*(\d{4})\s*</h5>")
DAY_SPAN = re.compile(
    r"^([A-Za-z]+)(?:/([A-Za-z]+))?\s+(\d+)(?:\s*-\s*(?:([A-Za-z]+)\s+)?(\d+))?$"
)


def get(name: str) -> str:
    path = RAW / name
    if not path.exists():
        req = urllib.request.Request(BASE + name, headers=UA)
        with urllib.request.urlopen(req, timeout=60) as resp:
            path.write_bytes(resp.read())
        time.sleep(1.0)  # be polite
    return path.read_text(encoding="utf-8", errors="replace")


def last_day(text: str, year: int) -> str:
    """'January 26-27' / 'April 30-May 1' / 'April/May 30-1' / 'March 16' -> last day."""
    m = DAY_SPAN.match(text.strip())
    if not m:
        raise ValueError(f"unparsed meeting dates {text!r} ({year})")
    name = m.group(4) or m.group(2) or m.group(1)
    month = MONTHS.get(name) or ABBR[name[:3]]
    day = int(m.group(5) or m.group(3))
    return f"{year:04d}-{month:02d}-{day:02d}"


def historical(year: int) -> list[tuple[str, str]]:
    rows = []
    for dates, note, yr in HIST.findall(get(f"fomchistorical{year}.htm")):
        # Any parenthetical (unscheduled, cancelled) means no scheduled announcement.
        if int(yr) != year or "(" in dates or "unscheduled" in note.lower():
            continue
        rows.append((last_day(dates, year), f"{dates} Meeting"))
    return rows


CURRENT_YEAR = re.compile(r"<h4><a id=\"\d+\">(\d{4}) FOMC Meetings</a></h4>")
CELL = re.compile(
    r'fomc-meeting__month[^>]*>\s*<strong>([^<]+)</strong>.*?fomc-meeting__date[^>]*>([^<]+)<',
    re.S,
)


def current() -> dict[int, list[tuple[str, str]]]:
    html = get("fomccalendars.htm")
    parts = CURRENT_YEAR.split(html)
    out: dict[int, list[tuple[str, str]]] = {}
    for year_s, body in zip(parts[1::2], parts[2::2], strict=True):
        year = int(year_s)
        rows = []
        for month_s, date_s in CELL.findall(body):
            date_s = date_s.strip()
            if "notation" in date_s.lower() or "unscheduled" in date_s.lower():
                continue
            date_s = date_s.replace("*", "").strip()
            months = [p.strip() for p in month_s.split("/")]
            first, *rest = [p.strip() for p in date_s.split("-")]
            last_m = months[-1]
            label = f"{months[0]} {date_s}"
            month = MONTHS.get(last_m) or ABBR[last_m[:3]]
            day = int((rest or [first])[-1])
            rows.append((f"{year:04d}-{month:02d}-{day:02d}", label))
        out[year] = rows
    return out


def main() -> int:
    RAW.mkdir(parents=True, exist_ok=True)
    cur = current()
    first_current = min(cur)
    rows = []
    for year in range(FIRST_YEAR, first_current):
        rows += [(d, label, f"fomchistorical{year}.htm") for d, label in historical(year)]
    for year in sorted(cur):
        rows += [(d, label, "fomccalendars.htm") for d, label in cur[year]]
    frame = pd.DataFrame(rows, columns=["date", "label", "source"]).drop_duplicates("date")
    frame = frame.sort_values("date").reset_index(drop=True)
    # One meeting listed as two consecutive "Meeting" days (2003-09-15/16): keep the last.
    nxt = pd.to_datetime(frame["date"]).shift(-1)
    frame = frame[~((nxt - pd.to_datetime(frame["date"])).dt.days == 1)].reset_index(drop=True)
    counts = frame.groupby(frame["date"].str[:4]).size()
    print(counts.to_string())
    bad = counts[counts != 8]
    if len(bad):
        print(f"WARNING: years without exactly 8 scheduled meetings: {bad.to_dict()}")
    OUT.parent.mkdir(parents=True, exist_ok=True)
    frame.to_csv(OUT, index=False)
    print(f"wrote {len(frame)} dates to {OUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

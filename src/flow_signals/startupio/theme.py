"""Theme-strength gate hook (D3; Research Bot feed in data\\startupio\\theme_strength\\).

theme_gate(ticker, date) -> {"theme_hot", "theme_hot_strict", "score", "theme", "extras"}.
Each feed row uses data through that day's close, so a decision at that close may use it and
trades act on the NEXT bar. With no feed, or a ticker outside the map, the gate passes through
(theme_hot True, score 1.0, theme None) so callers can wire it in before it matters.
Pre-registered gate: theme_hot = (H1 or H2) and H3, blanks False (computed by the feed builder).
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Any

import pandas as pd

from flow_signals.startupio.load import DATA_DIR

FEED = DATA_DIR / "theme_strength"
PASS = {"theme_hot": True, "theme_hot_strict": True, "score": 1.0, "theme": None, "extras": {}}
EXTRAS = ("rs50", "breadth50", "leaders_rs50_pos", "dd_63", "H3_uses_fallback", "H4_flow_rvol")


@lru_cache(maxsize=4)
def _tables(folder: str) -> tuple[pd.DataFrame, dict[str, str]] | None:
    root = Path(folder)
    daily, mapping = root / "theme_strength_daily.csv", root / "ticker_theme_map.csv"
    if not daily.exists() or not mapping.exists():
        return None
    d = pd.read_csv(daily, dtype={"date": str})
    d = d.sort_values(["theme", "date"]).set_index(["theme", "date"])
    m = pd.read_csv(mapping)
    return d, dict(zip(m["ticker"], m["theme"], strict=True))


def theme_gate(ticker: str, date: str, folder: Path = FEED) -> dict[str, Any]:
    tables = _tables(str(folder))
    if tables is None:
        return dict(PASS)
    d, mapping = tables
    theme = mapping.get(ticker)
    if theme is None or theme not in d.index.get_level_values(0):
        return dict(PASS)
    rows = d.loc[theme]
    rows = rows[rows.index <= date]
    if rows.empty:
        return {**PASS, "theme_hot": False, "theme_hot_strict": False, "score": 0.0, "theme": theme}
    r = rows.iloc[-1]
    hot, strict = bool(r["theme_hot"] == 1), bool(r["theme_hot_strict"] == 1)
    extras = {k: (None if pd.isna(r[k]) else float(r[k])) for k in EXTRAS if k in r}
    return {
        "theme_hot": hot,
        "theme_hot_strict": strict,
        "score": float(hot),
        "theme": theme,
        "as_of": str(rows.index[-1]),
        "extras": extras,
    }

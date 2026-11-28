"""VRP trials: short SPY iron butterfly, ungated vs GEX- or VIX-gated (docs/VRP.md).

Rules are frozen in preregister.VRP_FLY. Quotes come from scripts/fetch_dolt_fly.py.
Cost multiplier m: sells fill at mid - m*half_spread, buys at mid + m*half_spread, and
commissions and exit costs scale by m (m = 1 is bid/ask plus published fees).
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from flow_signals.metrics import block_bootstrap_ci
from flow_signals.preregister import VRP_FLY, trial_count
from flow_signals.studies.gex import panel as gex_panel
from flow_signals.studies.kronos_keep import paired_edge
from flow_signals.validation import deflated_sharpe, return_moments

DATA = Path("data/processed")
CHAINS = Path("data/raw/vrp/spy_chains.csv")
FROZEN_CHAINS = Path("data/processed/vrp_spy_chains.parquet")  # committed copy
GATES = ("all", "gex", "vix")
WEEKS_PER_YEAR = 52.0


@dataclass(frozen=True)
class Leg:
    strike: float
    call_put: str  # "C" or "P"
    side: int  # -1 short, +1 long
    bid: float
    ask: float

    def fill(self, m: float) -> float:
        """Price paid (+) or received (-) per share at cost multiplier m."""
        mid, half = (self.bid + self.ask) / 2.0, (self.ask - self.bid) / 2.0
        return self.side * (mid + self.side * m * half)

    def payoff(self, spot: float) -> float:
        intrinsic = (
            max(spot - self.strike, 0.0) if self.call_put == "C" else max(self.strike - spot, 0.0)
        )
        return self.side * intrinsic


@dataclass(frozen=True)
class Fly:
    entry: str
    expiry: str
    spot: float
    legs: tuple[Leg, ...]

    def credit(self, m: float) -> float:
        return -sum(leg.fill(m) for leg in self.legs)

    def pnl(self, settle: float, m: float, rule: dict[str, Any]) -> float:
        """Dollar P&L of one butterfly held to expiry."""
        mult = float(rule["multiplier"])
        per_share = self.credit(m) + sum(leg.payoff(settle) for leg in self.legs)
        itm = sum(1 for leg in self.legs if leg.payoff(settle) != 0.0)
        per_share -= m * float(rule["exit_cost_per_share"]) * itm
        commissions = m * float(rule["commission_per_contract"]) * (len(self.legs) + itm)
        return per_share * mult - commissions


def entry_dates(base: Path) -> list[tuple[str, float]]:
    """First SPY chain date per ISO week, with SPY's raw close that day."""
    skew = pd.read_parquet(base / "options_skew.parquet")
    days = skew.loc[skew["act_symbol"] == "SPY", "date"].astype(str)
    days = days[days >= VRP_FLY["first_day"]].sort_values()
    week = pd.to_datetime(days).dt.strftime("%G-%V")
    first = days.groupby(week.to_numpy()).min()
    bars = pd.read_parquet(base / "us_equity_1d.parquet")
    spot = bars[bars["symbol"] == "SPY"].set_index("date")["close"]
    return [(d, float(spot[d])) for d in sorted(first) if d in spot.index]


def _quote(rows: pd.DataFrame, strike: float, cp: str) -> tuple[float, float] | None:
    hit = rows[(rows["strike"] == strike) & (rows["cp"] == cp)]
    if hit.empty:
        return None
    bid, ask = float(hit["bid"].iloc[0]), float(hit["ask"].iloc[0])
    return (bid, ask) if ask > 0 and ask >= bid >= 0 else None


def build_fly(day: str, spot: float, chain: pd.DataFrame, rule: dict[str, Any]) -> Fly | None:
    """Nearest valid expiry; ATM short straddle; wings nearest ATM*(1 -/+ wing_pct)."""
    rows = chain.assign(cp=chain["call_put"].str[0].str.upper())
    for expiry in sorted(rows["expiration"].unique()):
        dte = (pd.Timestamp(expiry) - pd.Timestamp(day)).days
        if not int(rule["min_dte"]) <= dte <= int(rule["max_dte"]):
            continue
        part = rows[rows["expiration"] == expiry]
        both = sorted(
            set(part.loc[part["cp"] == "C", "strike"]) & set(part.loc[part["cp"] == "P", "strike"])
        )
        if not both:
            continue
        atm = min(both, key=lambda k: abs(k - spot))
        puts = [k for k in part.loc[part["cp"] == "P", "strike"] if k < atm]
        calls = [k for k in part.loc[part["cp"] == "C", "strike"] if k > atm]
        if not puts or not calls:
            continue
        kp = min(puts, key=lambda k: abs(k - atm * (1 - rule["wing_pct"])))
        kc = min(calls, key=lambda k: abs(k - atm * (1 + rule["wing_pct"])))
        quotes = [
            (atm, "C", -1),
            (atm, "P", -1),
            (kp, "P", +1),
            (kc, "C", +1),
        ]
        legs = []
        for strike, cp, side in quotes:
            q = _quote(part, strike, cp)
            if q is None:
                break
            legs.append(Leg(float(strike), cp, side, *q))
        if len(legs) == 4:
            return Fly(day, str(expiry), spot, tuple(legs))
    return None


def settle_price(closes: pd.Series, expiry: str) -> float | None:
    """SPY raw close on the last session on or before expiry; None if not yet reached."""
    if closes.empty or expiry > closes.index[-1]:
        return None
    upto = closes[closes.index <= expiry]
    return float(upto.iloc[-1]) if len(upto) else None


def trades(base: Path, chains: pd.DataFrame, rule: dict[str, Any]) -> pd.DataFrame:
    frame = gex_panel(base)
    prior = frame.set_index("date")[["gex_pct", "vix_pct"]].shift(1)
    bars = pd.read_parquet(base / "us_equity_1d.parquet")
    closes = bars[bars["symbol"] == "SPY"].set_index("date")["close"].sort_index()
    chains = chains.assign(strike=chains["strike"].astype(float))
    by_day = dict(tuple(chains.groupby("date")))
    rows = []
    for day, spot in entry_dates(base):
        if day not in by_day or day not in prior.index:
            continue
        fly = build_fly(day, spot, by_day[day], rule)
        if fly is None:
            continue
        settle = settle_price(closes, fly.expiry)
        if settle is None:
            continue
        g, v = prior.loc[day, "gex_pct"], prior.loc[day, "vix_pct"]
        rows.append(
            {
                "entry": day,
                "expiry": fly.expiry,
                "spot": spot,
                "settle": settle,
                "width": max(abs(leg.strike - fly.legs[0].strike) for leg in fly.legs),
                "credit_1x": fly.credit(1.0),
                **{f"pnl_{m}x": fly.pnl(settle, float(m), rule) for m in (0, 1, 2)},
                "gate_all": True,
                "gate_gex": bool(np.isfinite(g) and g >= rule["gex_pct_min"]),
                "gate_vix": bool(np.isfinite(v) and v <= rule["vix_pct_max"]),
            }
        )
    return pd.DataFrame(rows)


def split(book: pd.DataFrame, rule: dict[str, Any]) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Last holdout_fraction of entries; in-sample trades expiring inside the embargo drop.

    The pre-registered 45-day embargo is wider than needed (max DTE seen is 18), so it
    drops about 8 weeks of valid in-sample entries. Conservative; kept as frozen.
    """
    cut = book["entry"].iloc[int(math.floor(len(book) * (1 - rule["holdout_fraction"])))]
    guard = (pd.Timestamp(cut) - pd.Timedelta(days=rule["embargo_days"])).strftime("%Y-%m-%d")
    ins = book[(book["entry"] < cut) & (book["expiry"] < guard)]
    return ins, book[book["entry"] >= cut]


def weekly(part: pd.DataFrame, col: str, weeks: pd.Index) -> np.ndarray:
    key = pd.to_datetime(part["expiry"]).dt.strftime("%G-%V")
    return part.groupby(key.to_numpy())[col].sum().reindex(weeks, fill_value=0.0).to_numpy()


def _weeks(part: pd.DataFrame) -> pd.Index:
    """ISO weeks covered by at least one candidate trade (entry to expiry).

    Weeks inside a data gap with no candidate entry at all (2019-06 to 2020-01 in the
    DoltHub table) are left out instead of padded with zeros. A gated-off week inside a
    covered span still counts as a zero week.
    """
    weeks: set[str] = set()
    for entry, expiry in zip(part["entry"], part["expiry"], strict=True):
        weeks.update(pd.date_range(entry, expiry, freq="D").strftime("%G-%V"))
    return pd.Index(sorted(weeks))


def score(part: pd.DataFrame, rule: dict[str, Any]) -> dict[str, Any]:
    weeks = _weeks(part)
    out: dict[str, Any] = {}
    series: dict[str, np.ndarray] = {}
    for gate in GATES:
        sel = part[part[f"gate_{gate}"]]
        for m in (0, 1, 2):
            pnl = weekly(sel, f"pnl_{m}x", weeks)
            if m == 1:
                series[gate] = pnl
            ci = block_bootstrap_ci(pnl, float(rule["capital"]), WEEKS_PER_YEAR)
            out[f"{gate}.{m}x"] = {
                "trades": len(sel),
                "net_pnl": float(pnl.sum()),
                "win_rate": float((sel[f"pnl_{m}x"] > 0).mean()) if len(sel) else None,
                "worst_trade": float(sel[f"pnl_{m}x"].min()) if len(sel) else None,
                "sharpe": None if ci is None else ci["value"],
                "ci_low": None if ci is None else ci["ci_low"],
                "ci_high": None if ci is None else ci["ci_high"],
            }
    edge_rule = {"block": 4, "reps": 2000, "ci_level": 0.95}
    for gate in ("gex", "vix"):
        out[f"{gate}_minus_all"] = paired_edge(
            series[gate] / rule["capital"],
            series["all"] / rule["capital"],
            WEEKS_PER_YEAR,
            edge_rule,
        )
    out["gex_minus_vix"] = paired_edge(
        series["gex"] / rule["capital"], series["vix"] / rule["capital"], WEEKS_PER_YEAR, edge_rule
    )
    return out


def verdicts(hold: dict[str, Any], rule: dict[str, Any]) -> dict[str, str]:
    out = {}
    for gate in GATES:
        cell = hold[f"{gate}.1x"]
        ok = (
            cell["sharpe"] is not None
            and cell["sharpe"] >= rule["min_sharpe"]
            and cell["ci_low"] > 0
            and cell["trades"] >= rule["min_trades"]
        )
        if gate == "gex":
            ok = ok and hold["gex_minus_all"]["point"] >= rule["min_gate_edge"]
        out[f"vrp_fly_{gate}"] = "GO" if ok else "NO-GO"
    return out


def diagnostics(book: pd.DataFrame, hold: pd.DataFrame) -> dict[str, Any]:
    """Not part of the frozen bar: per-year P&L and deflated Sharpe over all trials.

    DSR uses the variance of the three VRP cells' weekly Sharpes as the trial dispersion and
    deflates for every pre-registered trial (trial_count()).
    """
    year = book["entry"].str[:4]
    per_year = {
        g: {
            y: round(float(v), 2)
            for y, v in book[book[f"gate_{g}"]].groupby(year)["pnl_1x"].sum().items()
        }
        for g in GATES
    }
    dsr: dict[str, Any] = {}
    for name, part in (("holdout", hold), ("full_span", book)):
        weeks = _weeks(part)
        moments = {
            g: return_moments(weekly(part[part[f"gate_{g}"]], "pnl_1x", weeks) / VRP_FLY["capital"])
            for g in GATES
        }
        var = float(np.var([m["sr"] for m in moments.values()], ddof=1))
        dsr[name] = {
            g: {
                "sharpe_ann": m["sr"] * math.sqrt(WEEKS_PER_YEAR),
                "dsr": deflated_sharpe(
                    m["sr"], trial_count(), var, m["skew"], m["kurtosis"], m["n"]
                ),
            }
            for g, m in moments.items()
        }
    return {"pnl_1x_by_entry_year": per_year, "deflated_sharpe": dsr}


def _load_chains(path: Path) -> pd.DataFrame | None:
    if path.exists():
        return pd.read_csv(path, dtype={"date": str, "expiration": str})
    if FROZEN_CHAINS.exists():
        return pd.read_parquet(FROZEN_CHAINS)
    return None


def run(root: Path | None = None, chains_path: Path = CHAINS) -> dict[str, Any]:
    rule = dict(VRP_FLY)
    chains = _load_chains(chains_path)
    if chains is None:
        return {"status": "NOT RUN", "reason": f"missing {chains_path}"}
    book = trades(root or DATA, chains, rule)
    if book.empty:
        return {"status": "NOT RUN", "reason": "no tradable entries"}
    book = book.sort_values("entry").reset_index(drop=True)
    ins, hold = split(book, rule)
    held = score(hold, rule)
    return {
        "status": "OK",
        "n_strategies_tried": trial_count(),
        "rule": rule,
        "span": {"first": book["entry"].iloc[0], "last": book["entry"].iloc[-1]},
        "holdout_start": hold["entry"].iloc[0],
        "median_width": float(book["width"].median()),
        "median_credit": float(book["credit_1x"].median()),
        "in_sample": score(ins, rule),
        "holdout": held,
        "verdicts": verdicts(held, rule),
        "diagnostics": diagnostics(book, hold),
        "book": book,
    }


def main() -> None:
    out = run()
    book = out.pop("book", None)
    Path("reports").mkdir(exist_ok=True)
    if book is not None:
        book.to_csv("reports/vrp_trades.csv", index=False)
    Path("reports/vrp.json").write_text(json.dumps(out, indent=2, default=float), encoding="utf-8")
    print(json.dumps(out.get("verdicts", out), indent=2))


if __name__ == "__main__":
    main()

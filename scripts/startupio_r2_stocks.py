"""Round 2 on the 24 stock exports. Reads data/startupio/stocks/ only after READY.txt exists.

python scripts/startupio_r2_stocks.py structure   (results_r2: structure + frozen dates)
python scripts/startupio_r2_stocks.py discovery   (results_r2: no holdout bars)
python scripts/startupio_r2_stocks.py holdout     (ONE SHOT; needs PRE_HOLDOUT_DECISION.txt)
"""

from __future__ import annotations

import json
import sys
from typing import Any

import numpy as np
import pandas as pd

from flow_signals import preregister_startupio_r2 as R
from flow_signals.startupio import atoms, load, r2, r2book, r2entry, r2meta
from flow_signals.startupio import r2score as S
from flow_signals.startupio.theme import theme_gate

OUT = load.DATA_DIR / "results_r2"
TFS = ("1W", "1D", "4H", "1H")
ANN = 252.0
H2_RULES = {
    "R1 W3 both pinks": (("R1", 3), "r1_both"),
    "R1b W3 first pink": (("R1", 3), "r1b_first"),
    "R5 X0.25% POS0.5 first pink": (("R5", 0.0025, 0.5), "r1b_first"),
}


EXTENSION = (
    "SATL",
    "ASTS",
    "RKLB",
    "PL",
    "RDW",
    "NAUT",
    "PDSB",
    "SNDK",
    "MU",
    "AXTI",
    "LAES",
    "NTSK",
    "S",
    "CIFR",
    "OPEN",
)
UNIVERSES = {"primary24": R.STOCKS, "all39": R.STOCKS + EXTENSION}
SHELL = {
    "window": 40,
    "max_median_range": 0.01,
    "band": (9.0, 11.0),
    "search_years": 3,
    "buffer": 10,
}


def shell_first_valid(f: pd.DataFrame) -> str | None:
    """Frozen SPAC-shell mask (structure only, no returns): the last date inside the first
    `search_years` whose trailing `window` sessions all close within `band` with a median daily
    range below `max_median_range`; trading counts `buffer` sessions later. None if no shell."""

    c, rng = f["close"], (f["high"] - f["low"]) / f["close"]
    w = SHELL["window"]
    lo, hi = SHELL["band"]
    inside = ((c >= lo) & (c <= hi)).rolling(w).min() == 1
    calm = rng.rolling(w).median() < SHELL["max_median_range"]
    horizon = f["time"].iloc[0] + pd.DateOffset(years=SHELL["search_years"])
    shell = inside & calm & (f["time"] <= horizon)
    if not shell.any():
        return None
    last = int(np.flatnonzero(shell.to_numpy())[-1])
    k = min(len(f) - 1, last + SHELL["buffer"])
    return str(f["session"].iloc[k])


def first_valid_dates(tickers: tuple[str, ...]) -> dict[str, str | None]:
    out = {}
    for t in tickers:
        try:
            out[t] = shell_first_valid(load.load(t, "1D").frame)
        except FileNotFoundError:
            out[t] = None
    return out


def universe(
    tickers: tuple[str, ...], masks: dict[str, str | None]
) -> dict[str, dict[str, atoms.Bars]]:
    out: dict[str, dict[str, atoms.Bars]] = {tf: {} for tf in TFS}
    for tf in TFS:
        for t in tickers:
            try:
                ex = load.load(t, tf)
            except FileNotFoundError:
                continue
            if masks.get(t):
                f = ex.frame[ex.frame["session"] >= masks[t]].reset_index(drop=True)
                ex = load.Export(t, tf, f)
            if len(ex.frame) > R.WARMUP[tf]:
                out[tf][t] = atoms.from_export(ex)
    return out


def structure(u: dict[str, dict[str, atoms.Bars]]) -> dict[str, Any]:
    rows = {}
    for tf, d in u.items():
        for t, b in d.items():
            d_fv = np.diff(np.nan_to_num(b.fv), prepend=0.0)
            nc = b.flags["neg_cross"]
            times = pd.Series(pd.to_datetime(b.time))
            info = {
                "rows": b.n,
                "first": str(b.day[0]),
                "last": str(b.day[-1]),
                "usable_from": str(b.day[min(R.WARMUP[tf], b.n - 1)]),
                "fv_rising_at_neg_cross": round(float((d_fv[nc] > 0).mean()), 3)
                if nc.any()
                else None,
                "cont_up": int(b.flags["cont_up"].sum()),
            }
            if tf in ("1H", "4H"):
                info["open_times"] = sorted(
                    {x.strftime("%H:%M") for x in times.dt.tz_convert("America/New_York")}
                )[:12]
            if tf == "1W":
                info["stamp_weekdays"] = sorted({int(x) for x in times.dt.weekday})
            rows[f"{t}_{tf}"] = info
    return rows


def frozen_dates(u: dict[str, dict[str, atoms.Bars]]) -> dict[str, Any]:
    def first_block(tf: str, holdout: str) -> list[tuple[str, str]]:
        ready = sorted(
            str(b.day[min(R.WARMUP[tf], b.n - 1)]) for b in u[tf].values() if b.n > R.WARMUP[tf]
        )
        if len(ready) < R.STOCK_WF["first_block_min_tickers"]:
            return []
        start = max(
            pd.Timestamp(ready[R.STOCK_WF["first_block_min_tickers"] - 1]),
            pd.Timestamp(R.STOCK_WF["earliest"]),
        )
        start = pd.Timestamp(year=start.year, month=1 if start.month <= 6 else 7, day=1)
        if start < pd.Timestamp(ready[R.STOCK_WF["first_block_min_tickers"] - 1]):
            start += pd.DateOffset(months=6)
        blocks, end = [], pd.Timestamp(holdout) - pd.Timedelta(days=1)
        while start <= end:
            stop = min(start + pd.DateOffset(months=6) - pd.Timedelta(days=1), end)
            blocks.append((start.strftime("%Y-%m-%d"), stop.strftime("%Y-%m-%d")))
            start += pd.DateOffset(months=6)
        return blocks

    last = max(str(b.day[-1]) for b in u["1D"].values())
    sessions = sorted({d for b in u["1D"].values() for d in b.day})
    end = sessions[-1 - R.DROP_LAST_SESSIONS] if len(sessions) > R.DROP_LAST_SESSIONS else last
    return {
        "daily_wf": first_block("1D", R.STOCK_HOLDOUT["daily"]),
        "hourly_wf": first_block("1H", R.STOCK_HOLDOUT["hourly"]),
        "daily_holdout": (R.STOCK_HOLDOUT["daily"], end),
        "hourly_holdout": (R.STOCK_HOLDOUT["hourly"], end),
        "last_scored_session": end,
    }


def bounds(b: atoms.Bars, lo: str | None, hi: str | None) -> tuple[int, int]:
    s = max(R.WARMUP[b.timeframe], int(np.searchsorted(b.day, lo)) if lo else 0)
    e = int(np.searchsorted(b.day, hi, side="right")) if hi else b.n
    return s, e


def run_set(
    bars: dict[str, atoms.Bars], sig_fn, side: int, ex: str, mode: dict, **kw
) -> list[r2.Result]:
    out = []
    for t, b in bars.items():
        s, e = bounds(b, *mode["span"])
        if e - s < 5:
            continue
        out.append(r2.run(b, sig_fn(t, b), side, ex, start=s, end=e, **kw))
    return out


def rows_for(
    name: str, bars: dict, sig_fn, side: int, ex: str, mode: dict, override: tuple | None = None
) -> dict[str, Any]:
    kw = {"exit_override": override} if override else {}
    base = run_set(bars, sig_fn, side, ex, mode, **kw)
    daily = r2.pooled(base) if base else pd.Series(dtype=float)
    trades = [t for r in base for t in r.trades]
    row: dict[str, Any] = {"name": name, "side": side}
    for label, (lo, hi) in mode["windows"].items():
        row[label] = S.stats(daily, trades, lo, hi, ANN) if len(daily) else None
        row[f"{label}_universe_bh"] = S.universe_bh(bars, lo, hi, ANN)
    if mode["kind"] == "discovery":
        lo, hi = mode["windows"]["walk_forward"]
        costs = {t: r2.costs(b, side) for t, b in bars.items()}
        row["random_baseline_wf"] = S.random_baseline(bars, trades, side, lo, hi, costs)
        for lab, extra in (
            ("lag1", {"delay": 1}),
            ("lag2", {"delay": 2}),
            ("cost2x", {"cost_mult": 2.0}),
        ):
            res = run_set(bars, sig_fn, side, ex, mode, **kw, **extra)
            row[f"wf_{lab}"] = (
                S.stats(r2.pooled(res), [t for r in res for t in r.trades], lo, hi, ANN)
                if res
                else None
            )
        row["dsr"] = S.dsr_pair(daily, False) if len(daily) else None
    print(
        name,
        {k: (v or {}).get("net_bp_per_trade") for k, v in row.items() if k in mode["windows"]},
        flush=True,
    )
    return row


def h1(u, mode, h_lag: int = 0) -> list[dict[str, Any]]:
    rows = []
    hourly = {t: b for t, b in u["1H"].items()}
    ladders = {"H1a": ("4H",), "H1b": ("4H", "1D"), "H1c": ("4H", "1D", "1W")}
    for key, gates in ladders.items():
        have = {t: b for t, b in hourly.items() if all(t in u[g] for g in gates)}
        for side in (1, -1):
            st = "S" if side == 1 else "S_bear"
            for ex in ("E1", "E2"):

                def sig(t, b, gates=gates, st=st, side=side):
                    s = r2.trigger(b, st, side)
                    for g in gates:
                        s &= r2.gate(b, u[g][t], st, h_lag)
                    return s

                rows.append(
                    rows_for(
                        f"{key} {'long' if side == 1 else 'short'} {ex}", have, sig, side, ex, mode
                    )
                )
    have = {t: b for t, b in hourly.items() if all(t in u[g] for g in ("4H", "1D", "1W"))}
    for ex in ("E1", "E2"):

        def sig_l(t, b):
            s = r2.trigger(b, "S_light", 1)
            for g in ("4H", "1D", "1W"):
                s &= r2.gate(b, u[g][t], "S_light", h_lag)
            return s

        rows.append(rows_for(f"H1L long {ex}", have, sig_l, 1, ex, mode))
    daily = {t: b for t, b in u["1D"].items() if t in u["1W"]}
    for side in (1, -1):
        st = "S" if side == 1 else "S_bear"
        for ex in ("E1", "E2"):

            def sig_d(t, b, st=st, side=side):
                return r2.trigger(b, st, side) & r2.gate(b, u["1W"][t], st, h_lag)

            rows.append(
                rows_for(
                    f"H1d {'long' if side == 1 else 'short'} {ex}", daily, sig_d, side, ex, mode
                )
            )
    return rows


def alignment_table(u, mode) -> list[dict[str, Any]]:
    out = []
    ladder = ((), ("4H",), ("4H", "1D"), ("4H", "1D", "1W"))
    have = {t: b for t, b in u["1H"].items() if all(t in u[g] for g in ("4H", "1D", "1W"))}
    for n, gates in enumerate(ladder, start=1):

        def sig(t, b, gates=gates):
            s = r2.trigger(b, "S", 1)
            for g in gates:
                s &= r2.gate(b, u[g][t], "S")
            return s

        out.append({"aligned_tfs": n, **rows_for(f"align n={n} long E1", have, sig, 1, "E1", mode)})
    return out


def h2_h10(u, mode) -> list[dict[str, Any]]:
    rows = []
    for name, (spec, ex) in H2_RULES.items():
        rows.append(
            rows_for(
                f"H2 {name}",
                u["1D"],
                lambda t, b, spec=spec: atoms.author_signal(b, spec),
                1,
                "E1",
                mode,
                ("signal", ex),
            )
        )

        def gated(t, b, spec=spec):
            s = atoms.author_signal(b, spec)
            hot = np.array(
                [theme_gate(t, d)["theme_hot"] if s[i] else False for i, d in enumerate(b.day)]
            )
            return s & hot

        rows.append(
            rows_for(f"H10 theme-gated {name}", u["1D"], gated, 1, "E1", mode, ("signal", ex))
        )
    return rows


def book_rows(u, mode) -> list[dict[str, Any]]:
    bars = u["1D"]
    rets = pd.DataFrame({t: r2book.open_to_open(b) for t, b in bars.items()}).sort_index()
    costs = {t: r2.costs(b, 1) for t, b in bars.items()}
    ew = r2book.book(r2book.equal_weight(bars), rets, costs)
    books = {"EW buy-and-hold (baseline)": ew}
    scores = r2book.panel(bars, {t: r2book.rank_score(b) for t, b in bars.items()})
    mom = r2book.panel(bars, {t: r2book.momentum(b) for t, b in bars.items()})
    for n in (3, 5):
        for weekly in (False, True):
            lab = f"top{n} {'weekly' if weekly else 'daily'}"
            books[f"H3 {lab}"] = r2book.book(r2book.top_n_weights(scores, n, weekly), rets, costs)
            books[f"H3 baseline momentum {lab}"] = r2book.book(
                r2book.top_n_weights(mom, n, weekly), rets, costs
            )
    books["H3 top5-bottom5 weekly"] = r2book.book(
        r2book.top_n_weights(scores, 5, True, short_n=5), rets, costs
    )
    for rule in ("F1", "F2", "F3"):
        books[f"H4 {rule}"] = r2book.book(
            r2book.filter_weights(bars, rule, lambda b: r2.state(b, "S")), rets, costs
        )
    hot = r2book.panel(
        bars,
        {
            t: np.array([theme_gate(t, d)["theme_hot"] for d in b.day], float)
            for t, b in bars.items()
        },
    )
    books["H10 hold while theme_hot"] = r2book.book(
        hot.fillna(0.0).div(hot.notna().sum(axis=1).clip(lower=1), axis=0), rets, costs
    )
    out = []
    for name, x in books.items():
        x = x[x.index >= min(b.day[R.WARMUP["1D"]] for b in bars.values() if b.n > R.WARMUP["1D"])]
        row = {"name": name}
        for label, (lo, hi) in mode["windows"].items():
            row[label] = S.stats(x, [], lo, hi, ANN)
            row[f"{label}_excess_vs_ew_bp"] = round(
                (S.window(x, lo, hi).mean() - S.window(ew, lo, hi).mean()) * 1e4, 3
            )
        if mode["kind"] == "discovery":
            row["dsr"] = S.dsr_pair(S.window(x, None, mode["span"][1]), False)
        out.append(row)
    return out


def magnitude_rows(u, mode) -> list[dict[str, Any]]:
    out = []
    lo, hi = mode["span"]
    for group in r2book.EVENT_GROUPS:
        for h in (5, 20):
            frames = []
            for b in u["1D"].values():
                df = r2book.magnitude(b, r2book.event_mask(b, group), h)
                frames.append(
                    df[(df.day >= (lo or "")) & (df.day <= (hi or "9999"))].iloc[R.WARMUP["1D"] :]
                )
            df = pd.concat(frames)
            out.append(
                {
                    "name": f"H5 {group} h={h}",
                    "move_atr": r2book.clustered_diff(df, "move_atr"),
                    "rv_ratio": r2book.clustered_diff(df, "rv_ratio"),
                }
            )
    return out


def meta_rows(u, mode, blocks) -> list[dict[str, Any]]:
    props = []
    for name in ("R1b W3 first pink", "R5 X0.25% POS0.5 first pink"):
        spec, ex = H2_RULES[name]
        for t, b in u["1D"].items():
            s, e = bounds(b, *mode["span"])
            res = r2.run(
                b,
                atoms.author_signal(b, spec),
                1,
                "E1",
                start=s,
                end=e,
                exit_override=("signal", ex),
            )
            idx = {d: i for i, d in enumerate(b.day)}
            for tr in res.trades:
                i = idx[tr["entry_day"]] - 1
                fv = np.nan_to_num(b.fv)
                feats = [
                    b.lvl[i],
                    fv[i],
                    fv[i] - fv[max(0, i - 5)],
                    (b.c[i] - np.nan_to_num(b.ds[i], nan=b.c[i])) / b.atr[i],
                    (np.nan_to_num(b.dr[i], nan=b.c[i]) - b.c[i]) / b.atr[i],
                    i
                    - max(
                        [
                            j
                            for j in np.flatnonzero(b.events["cont_up"] | b.events["cont_down"])
                            if j <= i
                        ]
                        or [0]
                    ),
                    i
                    - max(
                        [
                            j
                            for j in np.flatnonzero(b.events["neg_cross"] | b.events["pos_cross"])
                            if j <= i
                        ]
                        or [0]
                    ),
                    sum(bool(r2.gate(b, u[g][t], "S")[i]) for g in ("1W",) if t in u[g]) + 1,
                    float(pd.Series(np.log(b.c)).diff().iloc[max(0, i - 19) : i + 1].std()),
                    theme_gate(t, b.day[i])["score"],
                ]
                props.append((tr["entry_day"], tr["exit_day"], feats, tr["pnl"]))
    if not props:
        return []
    entry = np.array([p[0] for p in props])
    exit_ = np.array([p[1] for p in props])
    x = np.array([p[2] for p in props], float)
    pnl = np.array([p[3] for p in props])
    y = (pnl > 0).astype(float)
    out = []
    rng = np.random.default_rng(5)
    for model in ("logit", "tree"):
        take, tested = r2meta.walk_forward_take(
            entry, exit_, x, y, blocks, model, R.H6["embargo_bars"], R.H6["logit_C"]
        )
        rate = take[tested].mean() if tested.any() else 0.0
        rand = [pnl[tested][rng.random(tested.sum()) < rate].mean() for _ in range(200)]
        out.append(
            {
                "name": f"H6 {model}",
                "tested_proposals": int(tested.sum()),
                "take_rate": round(float(rate), 3),
                "take_bp": round(float(pnl[take & tested].mean()) * 1e4, 2)
                if (take & tested).any()
                else None,
                "take_all_bp": round(float(pnl[tested].mean()) * 1e4, 2) if tested.any() else None,
                "random_take_p90_bp": round(float(np.nanquantile(rand, 0.9)) * 1e4, 2)
                if tested.any()
                else None,
            }
        )
    return out


def entry_rows(u, mode, universe_name: str, daily: dict, hourly: dict) -> list[dict[str, Any]]:
    out = []
    for trig in r2entry.TRIGGERS:
        for w in (1,) if trig == "open" else (1, 3):
            fills = []
            for t, b in daily.items():
                if t not in hourly:
                    continue
                s, e = bounds(b, *mode["span"])
                sig = atoms.author_signal(b, ("R1", 3)).copy()
                sig[:s] = False
                sig[e:] = False
                fills += r2entry.simulate(b, hourly[t], sig, trig, w, r2.costs(b, 1))
            got = [f for f in fills if f.filled]
            out.append(
                {
                    "name": f"H9 {universe_name} {trig} window {w}d",
                    "signals": len(fills),
                    "fill_rate": round(len(got) / len(fills), 3) if fills else None,
                    "net_bp_per_trade": round(float(np.mean([f.pnl for f in got])) * 1e4, 2)
                    if got
                    else None,
                    "R_per_trade": round(float(np.mean([f.r for f in got])), 3) if got else None,
                    "stop_dist_pct": round(
                        float(np.mean([(f.entry - f.stop) / f.entry for f in got])) * 100, 3
                    )
                    if got
                    else None,
                    "fills": [
                        (f.signal_day, f.filled, round(f.pnl, 5), round(f.entry, 4)) for f in fills
                    ],
                }
            )
    base = {x[0]: x for x in out[0]["fills"]}
    for row in out[1:]:
        missed = [
            d for d, filled, _, _ in row["fills"] if not filled and base.get(d, (0, 0, 0))[2] > 0
        ]
        row["missed_winners_vs_open"] = len(missed)
    for row in out:
        row.pop("fills")
    return out


def modes(dates: dict[str, Any], kind: str) -> tuple[dict, dict]:
    if kind == "holdout":
        dh, hh = dates["daily_holdout"], dates["hourly_holdout"]
        return (
            {"kind": "holdout", "span": (dh[0], dh[1]), "windows": {"holdout": tuple(dh)}},
            {"kind": "holdout", "span": (hh[0], hh[1]), "windows": {"holdout": tuple(hh)}},
        )
    out = []
    for blocks in (dates["daily_wf"], dates["hourly_wf"]):
        pre = (pd.Timestamp(blocks[0][0]) - pd.Timedelta(days=1)).strftime("%Y-%m-%d")
        out.append(
            {
                "kind": "discovery",
                "span": (None, blocks[-1][1]),
                "windows": {
                    "in_sample": (None, pre),
                    "walk_forward": (blocks[0][0], blocks[-1][1]),
                },
            }
        )
    return out[0], out[1]


def sections(u: dict, d_mode: dict, h_mode: dict, dwf: list, kind: str) -> dict[str, Any]:
    out = {
        "H1": lambda: h1(u, h_mode),
        "alignment_table": lambda: alignment_table(u, h_mode),
        "H2_H10": lambda: h2_h10(u, d_mode),
        "book": lambda: book_rows(u, d_mode),
        "H9": lambda: entry_rows(u, d_mode, "stocks", u["1D"], u["1H"]),
    }
    if kind == "discovery":
        out["H1_htf_lag1"] = lambda: h1(u, h_mode, h_lag=1)
        out["H5"] = lambda: magnitude_rows(u, d_mode)
        out["H6"] = lambda: meta_rows(u, d_mode, dwf)
    return out


def main(argv: list[str]) -> int:
    cmd = argv[1] if len(argv) > 1 else "structure"
    if not load.stocks_ready():
        print("stocks\\READY.txt missing: stock exports not ready")
        return 2
    OUT.mkdir(parents=True, exist_ok=True)
    if cmd == "structure":
        masks = first_valid_dates(UNIVERSES["all39"])
        u = universe(UNIVERSES["all39"], masks)
        prim = {tf: {t: b for t, b in d.items() if t in R.STOCKS} for tf, d in u.items()}
        dates = frozen_dates(prim)
        payload = {"files": structure(u), "shell_first_valid": masks, "frozen_dates": dates}
        (OUT / "stocks_structure.json").write_text(json.dumps(payload, indent=1), encoding="utf-8")
        print(
            json.dumps(
                {"shell_first_valid": {k: v for k, v in masks.items() if v}, **dates}, indent=1
            )
        )
        return 0
    meta = json.loads((OUT / "stocks_structure.json").read_text())
    dates, masks = meta["frozen_dates"], meta["shell_first_valid"]
    if cmd == "holdout":
        if (OUT / "stocks_holdout_done.txt").exists():
            print("holdout already scored (one shot)")
            return 3
        if not (OUT / "PRE_HOLDOUT_DECISION.txt").exists():
            print("write and commit the pre-holdout decision first")
            return 4
    elif cmd != "discovery":
        return 1
    d_mode, h_mode = modes(dates, cmd)
    for uname, tickers in UNIVERSES.items():
        u = universe(tickers, masks)
        for name, fn in sections(u, d_mode, h_mode, dates["daily_wf"], cmd).items():
            path = OUT / f"stocks_{cmd}_{uname}_{name}.json"
            if path.exists():
                continue
            print(f"== {uname} {name}", flush=True)
            path.write_text(json.dumps(fn(), indent=1, default=str), encoding="utf-8")
    if cmd == "holdout":
        (OUT / "stocks_holdout_done.txt").write_text("scored once", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))

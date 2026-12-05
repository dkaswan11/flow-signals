"""Render evaluation.json (+ holdout.json when scored) into markdown tables and a small CSV.

python scripts/startupio_report.py  -> reports/startupio_tables.md, reports/startupio_finalists.csv
"""

from __future__ import annotations

import csv
import json
import sys
from pathlib import Path
from typing import Any

from flow_signals import preregister_startupio as P
from flow_signals.startupio import search

RESULTS = search.CACHE.parent
OUT_MD = Path("reports/startupio_tables.md")
OUT_CSV = Path("reports/startupio_finalists.csv")
HEADER = (
    "#",
    "row",
    "spec",
    "IS trades",
    "IS win",
    "IS net bp",
    "IS R",
    "IS PF",
    "IS Sharpe",
    "IS maxDD",
    "WF trades",
    "WF net bp",
    "WF Sharpe",
    "WF CI daily bp",
    "holdout trades",
    "holdout net bp 1x / 2x",
    "DSR",
    "null p",
    "lag bp k=-1/0/1/2",
    "plateau",
    "verdict",
)


def short(spec: Any) -> str:
    s = json.dumps(spec)
    for a, b in (
        ('"', ""),
        ("[", "("),
        ("]", ")"),
        ("entry, ", ""),
        ("author, ", ""),
        ("exit, ", ""),
    ):
        s = s.replace(a, b)
    return s


def verdict(r: dict[str, Any], hold: dict[str, Any] | None) -> tuple[str, list[str]]:
    failed = [k for k, v in r["checks_pre_holdout"].items() if v is not True and v != "True"]
    if r.get("exploratory"):
        failed.append("exploratory (crypto 1H never KEEP)")
    if hold is None:
        return "DROP", [*failed, "holdout not scored"]
    h1, h2 = hold.get("1x", {}), hold.get("2x", {})
    key = "min_holdout_trades_1h" if "1H" in r["scope"] else "min_holdout_trades_1d"
    ok = (
        h1.get("net_bp_per_trade", 0) > 0
        and h2.get("net_bp_per_trade", 0) > 0
        and h1.get("trades", 0) >= P.KEEP[key]
    )
    if not ok:
        failed.append("holdout")
    return ("KEEP" if not failed else "DROP"), failed


def table_row(k: int, r: dict[str, Any], h: dict[str, Any] | None) -> tuple[str, dict[str, Any]]:
    v, failed = verdict(r, h)
    lag, i, w = r["lag_bp_per_trade"], r["is"], r["wf"]
    h1 = h["1x"] if h else {}
    h2 = h["2x"] if h else {}
    cells = [
        k,
        r["name"],
        short(r["spec"]),
        i["trades"],
        i["win_rate"],
        i["net_bp_per_trade"],
        i["net_R_per_trade"],
        i["profit_factor"],
        i["sharpe"],
        i["max_dd"],
        w.get("trades", 0),
        w.get("net_bp_per_trade", 0),
        w.get("sharpe", 0),
        w.get("ci95_daily_bp"),
        h1.get("trades", "n/a"),
        f"{h1.get('net_bp_per_trade', 'n/a')} / {h2.get('net_bp_per_trade', 'n/a')}",
        r["dsr"],
        r["null_p"],
        f"{lag['-1']}/{lag['0']}/{lag['1']}/{lag['2']}",
        r["plateau"],
        v + (f" ({', '.join(failed)})" if failed else ""),
    ]
    rec = {
        "row": r["name"],
        "spec": short(r["spec"]),
        "is_trades": i["trades"],
        "is_net_bp": i["net_bp_per_trade"],
        "is_sharpe": i["sharpe"],
        "wf_trades": w.get("trades", 0),
        "wf_net_bp": w.get("net_bp_per_trade", 0),
        "wf_sharpe": w.get("sharpe", 0),
        "holdout_trades": h1.get("trades", ""),
        "holdout_net_bp_1x": h1.get("net_bp_per_trade", ""),
        "holdout_net_bp_2x": h2.get("net_bp_per_trade", ""),
        "holdout_net_bp_us_retail": (h or {}).get("us_retail", {}).get("net_bp_per_trade", ""),
        "dsr": r["dsr"],
        "null_p": r["null_p"],
        "lag_k1_bp": lag["1"],
        "verdict": v,
        "failed": "; ".join(failed),
    }
    return "| " + " | ".join(str(c) for c in cells) + " |", rec


def scope_lines(rep: dict[str, Any]) -> list[str]:
    out = ["", "## Scopes", ""]
    for scope, s in rep["scopes"].items():
        wf, nl = s["walk_forward"], s["best_of_n_null"]
        out.append(
            f"- **{scope}**: full pick {short(s['full_pick'])} (train Sharpe "
            f"{s['full_pick_train_sharpe']}); WF OOS Sharpe {wf['sharpe']}, {wf['trades']} trades, "
            f"{wf['net_bp_per_trade']} bp/trade, CI {wf['ci95_daily_bp']}; "
            f"best-of-N null p {nl['p']} "
            f"(null best q50/q90/q99 {nl['null_best_q50_q90_q99']}, {nl['n_configs']} configs); "
            f"PBO {s['pbo_stage_a']}; decay {s['selection_decay']}"
        )
    for name, a in rep["author"].items():
        wf = a["r_family_wf"]
        out.append(
            f"- **R-family {name}**: full pick {short(a['r_family_full_pick'])}; WF Sharpe "
            f"{wf.get('sharpe')}, {wf.get('trades')} trades, {wf.get('net_bp_per_trade')} bp/trade"
        )
    out += ["", "## Exit and management families (WF period, first-fold top-K entries)", ""]
    for scope, s in rep["scopes"].items():
        ranked = sorted(s["families_wf"].items(), key=lambda kv: -kv[1]["median_vs_plain_bp"])
        best = ", ".join(f"{k} {v['median_vs_plain_bp']:+}" for k, v in ranked[:5])
        worst = ", ".join(f"{k} {v['median_vs_plain_bp']:+}" for k, v in ranked[-5:])
        out.append(f"- **{scope}** (median bp/trade vs plain 2ATR/2R): best {best}; worst {worst}")
    return out


def main() -> int:
    rep = json.loads((RESULTS / "evaluation.json").read_text(encoding="utf-8"))
    hold_path = RESULTS / "holdout.json"
    hold = json.loads(hold_path.read_text(encoding="utf-8")) if hold_path.exists() else {}
    rows = sorted(rep["rows"], key=lambda r: -r["wf"].get("sharpe", 0.0))
    lines = [
        f"Cumulative trials used for DSR: {rep['n_trials_cumulative']:,}",
        "",
        "| " + " | ".join(HEADER) + " |",
        "|" + "---|" * len(HEADER),
    ]
    recs = []
    for k, r in enumerate(rows, 1):
        line, rec = table_row(k, r, hold.get(r["name"]))
        lines.append(line)
        recs.append(rec)
    lines += scope_lines(rep)
    OUT_MD.parent.mkdir(exist_ok=True)
    OUT_MD.write_text("\n".join(lines) + "\n", encoding="utf-8")
    with OUT_CSV.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(recs[0]))
        writer.writeheader()
        writer.writerows(recs)
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    sys.exit(main())

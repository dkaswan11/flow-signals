"""Collect round-2 stock results into reports/startupio_round2_rows.csv and markdown tables.

    python scripts/startupio_r2_report.py  (writes reports/startupio_round2_rows.csv and _tables.md)
"""

from __future__ import annotations

import csv
import json
import sys
from pathlib import Path
from typing import Any

from flow_signals.startupio import load

RES = load.DATA_DIR / "results_r2"
OUT_CSV = Path("reports/startupio_round2_rows.csv")
OUT_MD = Path("reports/startupio_round2_tables.md")
UNIVERSES = ("primary24", "all39")
SECTIONS = ("H1", "alignment_table", "H2_H10", "book")


def load_json(kind: str, uni: str, sec: str) -> list[dict[str, Any]]:
    p = RES / f"stocks_{kind}_{uni}_{sec}.json"
    return json.loads(p.read_text()) if p.exists() else []


def pick(d: dict | None, *keys: str) -> list[Any]:
    return [(d or {}).get(k) for k in keys]


def rows() -> list[dict[str, Any]]:
    out = []
    for uni in UNIVERSES:
        for sec in SECTIONS:
            hold = {r["name"]: r for r in load_json("holdout", uni, sec)}
            for r in load_json("discovery", uni, sec):
                h = hold.get(r["name"], {}).get("holdout")
                i, w = r.get("in_sample"), r.get("walk_forward")
                ub = r.get("walk_forward_universe_bh", {})
                rb = r.get("random_baseline_wf", {})
                out.append(
                    {
                        "universe": uni,
                        "row": r["name"],
                        "aligned_tfs": r.get("aligned_tfs", ""),
                        "is_trades": (i or {}).get("trades"),
                        "is_bp": (i or {}).get("net_bp_per_trade"),
                        "is_sharpe": (i or {}).get("sharpe"),
                        "wf_trades": (w or {}).get("trades"),
                        "wf_eff": (w or {}).get("eff_trades"),
                        "wf_win": (w or {}).get("win_rate"),
                        "wf_bp": (w or {}).get("net_bp_per_trade"),
                        "wf_R": (w or {}).get("R_per_trade"),
                        "wf_sharpe": (w or {}).get("sharpe"),
                        "wf_max_dd": (w or {}).get("max_dd"),
                        "wf_ci_daily_bp": (w or {}).get("ci95_daily_bp"),
                        "wf_excess_vs_ew_bp": r.get("walk_forward_excess_vs_ew_bp", ""),
                        "ew_wf_sharpe": ub.get("sharpe"),
                        "random_p90_bp": rb.get("random_p90_bp"),
                        "lag1_bp": (r.get("wf_lag1") or {}).get("net_bp_per_trade"),
                        "cost2x_bp": (r.get("wf_cost2x") or {}).get("net_bp_per_trade"),
                        "dsr_n2": (r.get("dsr") or {}).get("dsr_rule"),
                        "dsr_cumulative": (r.get("dsr") or {}).get("dsr_cumulative"),
                        "hold_trades": (h or {}).get("trades"),
                        "hold_bp": (h or {}).get("net_bp_per_trade"),
                        "hold_sharpe": (h or {}).get("sharpe"),
                        "hold_max_dd": (h or {}).get("max_dd"),
                    }
                )
    return out


def table(rs: list[dict[str, Any]], cols: tuple[str, ...]) -> list[str]:
    lines = ["| " + " | ".join(cols) + " |", "|" + "---|" * len(cols)]
    lines += ["| " + " | ".join(str(r.get(c, "")) for c in cols) + " |" for r in rs]
    return lines


def main() -> int:
    rs = rows()
    OUT_CSV.parent.mkdir(exist_ok=True)
    with OUT_CSV.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rs[0]))
        w.writeheader()
        w.writerows(rs)
    md = []
    for uni in UNIVERSES:
        sub = [r for r in rs if r["universe"] == uni]
        md += [f"### Alignment ladder ({uni}, long E1, 60m trigger)", ""]
        md += table(
            [r for r in sub if r["aligned_tfs"] != ""],
            (
                "aligned_tfs",
                "is_trades",
                "is_bp",
                "wf_trades",
                "wf_win",
                "wf_bp",
                "wf_R",
                "wf_sharpe",
                "wf_max_dd",
                "random_p90_bp",
                "hold_trades",
                "hold_bp",
                "hold_sharpe",
            ),
        )
        md += ["", f"### Hypothesis rows ({uni})", ""]
        md += table(
            [r for r in sub if r["aligned_tfs"] == ""],
            (
                "row",
                "is_bp",
                "is_sharpe",
                "wf_trades",
                "wf_eff",
                "wf_bp",
                "wf_sharpe",
                "ew_wf_sharpe",
                "wf_ci_daily_bp",
                "random_p90_bp",
                "lag1_bp",
                "cost2x_bp",
                "dsr_n2",
                "dsr_cumulative",
                "hold_trades",
                "hold_bp",
                "hold_sharpe",
            ),
        )
        md.append("")
    OUT_MD.write_text("\n".join(md) + "\n", encoding="utf-8")
    print(f"{len(rs)} rows")
    return 0


if __name__ == "__main__":
    sys.exit(main())

"""H8: fidelity of a generic OHLCV approximation against the real exports (enabler, not a trade).

    python scripts/startupio_proxy_fidelity.py  -> data\\startupio\\results_r2\\H8_fidelity.json

Generic formulas only (momentum differences, a buy-pressure share, swing-low confirmation); never a
reconstruction of the vendor code. Each mapping is fitted on the first half of a file's indicator
VALUES (structure, not trade outcomes) and scored on the second half. Bars are frozen in
preregister_startupio_r2.H8_FIDELITY_BARS.
"""

from __future__ import annotations

import json
import sys

import numpy as np
import pandas as pd

from flow_signals import preregister_startupio_r2 as R
from flow_signals.startupio import atoms, load

OUT = load.DATA_DIR / "results_r2" / "H8_fidelity.json"
SWING_K = 3


def ema(x: pd.Series, n: int) -> pd.Series:
    return x.ewm(span=n, adjust=False).mean()


def features(f: pd.DataFrame, atr: np.ndarray) -> pd.DataFrame:
    c = f["close"]
    a = pd.Series(atr, index=f.index)
    cols = {f"roc{k}": c.pct_change(k) for k in (3, 5, 10, 20)}
    for s, slow in ((5, 20), (10, 30), (12, 26)):
        cols[f"macd{s}_{slow}"] = (ema(c, s) - ema(c, slow)) / a
    delta = c.diff()
    up = delta.clip(lower=0).ewm(alpha=1 / 14, adjust=False).mean()
    dn = (-delta).clip(lower=0).ewm(alpha=1 / 14, adjust=False).mean()
    cols["rsi14"] = 100 - 100 / (1 + up / dn.replace(0, np.nan)) - 50
    return pd.DataFrame(cols)


def fit_predict(x: pd.DataFrame, y: pd.Series, half: int) -> np.ndarray:
    ok = x.notna().all(axis=1) & y.notna()
    tr = ok.to_numpy() & (np.arange(len(y)) < half)
    a = np.c_[np.ones(tr.sum()), x[tr].to_numpy()]
    beta, *_ = np.linalg.lstsq(a, y[tr].to_numpy(), rcond=None)
    pred = np.c_[np.ones(len(x)), x.fillna(0).to_numpy()] @ beta
    return np.where(ok, pred, np.nan)


def mountain_levels(f: pd.DataFrame, half: int) -> np.ndarray:
    rng = (f["high"] - f["low"]).replace(0, np.nan)
    share = ema(((f["close"] - f["low"]) / rng).fillna(0.5), 50) * 100
    lvl = f["flow_level"].to_numpy()
    cuts = [np.quantile(share[:half], (lvl[:half] < k).mean()) for k in (1, 2, 3, 4)]
    return np.digitize(share, cuts)


def event_f1(real: np.ndarray, proxy: np.ndarray, lo: int) -> float:
    r, p = np.flatnonzero(real[lo:]) + lo, np.flatnonzero(proxy[lo:]) + lo
    if not len(r) or not len(p):
        return 0.0
    hit_p = np.mean([np.min(np.abs(r - i)) <= 1 for i in p])
    hit_r = np.mean([np.min(np.abs(p - i)) <= 1 for i in r])
    return float(2 * hit_p * hit_r / (hit_p + hit_r)) if hit_p + hit_r else 0.0


def one(sym: str, tf: str) -> dict:
    ex = load.load(sym, tf)
    f = ex.frame.iloc[R.WARMUP[tf] :].reset_index(drop=True)
    b = atoms.from_export(load.Export(sym, tf, f))
    half = len(f) // 2
    fv = f["flow_value"]
    fv_hat = pd.Series(fit_predict(features(f, b.atr), fv, half))
    test = np.arange(len(f)) >= half
    m = test & fv.notna().to_numpy() & fv_hat.notna().to_numpy()
    corr = float(np.corrcoef(fv[m], fv_hat[m])[0, 1])
    sign = float((np.sign(fv[m]) == np.sign(fv_hat[m])).mean())
    low = f["low"].to_numpy()
    swing = np.zeros(len(f), dtype=bool)
    for t in range(2 * SWING_K, len(f)):
        j = t - SWING_K
        swing[t] = low[j] <= low[j - SWING_K : t + 1].min()
    proxy_blue = swing & (fv_hat.diff().to_numpy() > 0)
    f1 = event_f1(f["cont_up"].to_numpy() == 1, proxy_blue, half)
    cu = np.flatnonzero(f["cont_up"].to_numpy() == 1)
    ds = f["dyn_support"].to_numpy()
    base = np.array([low[max(0, t - 5) : t + 1].min() for t in cu])
    ratio = ds[cu] / base
    fitted = np.nanmedian(ratio[cu < half])
    err = np.abs(base[cu >= half] * fitted / ds[cu[cu >= half]] - 1.0)
    lv = mountain_levels(f, half)
    agree = float((lv[half:] == f["flow_level"].to_numpy()[half:]).mean())
    out = {
        "flow_value_corr": round(corr, 3),
        "flow_value_sign_agreement": round(sign, 3),
        "event_f1": round(f1, 3),
        "dyn_support_median_err": round(float(np.nanmedian(err)), 4),
        "mountain_agreement": round(agree, 3),
    }
    bars = R.H8_FIDELITY_BARS
    out["passes"] = {
        "flow_value_corr": out["flow_value_corr"] >= bars["flow_value_corr"],
        "event_f1": out["event_f1"] >= bars["event_f1"],
        "dyn_support_median_err": out["dyn_support_median_err"] <= bars["dyn_support_median_err"],
        "mountain_agreement": out["mountain_agreement"] >= bars["mountain_agreement"],
    }
    return out


def main() -> int:
    res = {f"{s}_{tf}": one(s, tf) for s, tf in load.FILES}
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(res, indent=1), encoding="utf-8")
    for k, v in res.items():
        print(
            k,
            {kk: vv for kk, vv in v.items() if kk != "passes"},
            "all pass" if all(v["passes"].values()) else "FAIL",
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())

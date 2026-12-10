"""H6 meta-labeling (numpy only): L2 logistic regression and a depth-3 tree trained walk-forward on
proposals whose outcomes ended before the test block (purge + embargo)."""

from __future__ import annotations

import numpy as np


def standardize(x_train: np.ndarray, x_test: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    mu = np.nanmean(x_train, axis=0)
    sd = np.nanstd(x_train, axis=0)
    sd = np.where(sd > 0, sd, 1.0)
    return np.nan_to_num((x_train - mu) / sd), np.nan_to_num((x_test - mu) / sd)


def logistic_fit(x: np.ndarray, y: np.ndarray, c: float = 1.0, iters: int = 50) -> np.ndarray:
    """Newton/IRLS with an L2 penalty 1/(2C) on the weights (not the intercept)."""

    a = np.c_[np.ones(len(x)), x]
    w = np.zeros(a.shape[1])
    reg = np.eye(a.shape[1]) / c
    reg[0, 0] = 0.0
    for _ in range(iters):
        p = 1.0 / (1.0 + np.exp(-np.clip(a @ w, -30, 30)))
        grad = a.T @ (p - y) + reg @ w
        hess = a.T @ (a * (p * (1 - p))[:, None]) + reg + 1e-9 * np.eye(len(w))
        step = np.linalg.solve(hess, grad)
        w -= step
        if np.abs(step).max() < 1e-8:
            break
    return w


def logistic_predict(w: np.ndarray, x: np.ndarray) -> np.ndarray:
    return 1.0 / (1.0 + np.exp(-np.clip(np.c_[np.ones(len(x)), x] @ w, -30, 30)))


def _gini(y: np.ndarray) -> float:
    if not len(y):
        return 0.0
    p = y.mean()
    return 2 * p * (1 - p)


def tree_fit(x: np.ndarray, y: np.ndarray, depth: int = 3, min_leaf: int = 20) -> dict:
    node = {"p": float(y.mean()) if len(y) else 0.5}
    if depth == 0 or len(y) < 2 * min_leaf:
        return node
    best = None
    for j in range(x.shape[1]):
        qs = np.unique(np.quantile(x[:, j], np.linspace(0.1, 0.9, 9)))
        for thr in qs:
            left = x[:, j] <= thr
            nl, nr = left.sum(), (~left).sum()
            if nl < min_leaf or nr < min_leaf:
                continue
            score = (nl * _gini(y[left]) + nr * _gini(y[~left])) / len(y)
            if best is None or score < best[0]:
                best = (score, j, thr, left)
    if best is None or best[0] >= _gini(y):
        return node
    _, j, thr, left = best
    node.update(
        feature=j,
        thr=float(thr),
        left=tree_fit(x[left], y[left], depth - 1, min_leaf),
        right=tree_fit(x[~left], y[~left], depth - 1, min_leaf),
    )
    return node


def tree_predict(node: dict, x: np.ndarray) -> np.ndarray:
    out = np.empty(len(x))
    for i, row in enumerate(x):
        n = node
        while "feature" in n:
            n = n["left"] if row[n["feature"]] <= n["thr"] else n["right"]
        out[i] = n["p"]
    return out


def walk_forward_take(
    entry_day: np.ndarray,
    exit_day: np.ndarray,
    x: np.ndarray,
    y: np.ndarray,
    blocks: list[tuple[str, str]],
    model: str,
    embargo_days: int = 5,
    c: float = 1.0,
) -> tuple[np.ndarray, np.ndarray]:
    """(take, tested) for proposals in each test block; the model is trained only on
    proposals whose EXIT is at least `embargo_days` calendar days before the block starts. Threshold
    = the training base rate (take when the predicted win probability beats it)."""

    take = np.zeros(len(y), dtype=bool)
    tested = np.zeros(len(y), dtype=bool)
    for lo, hi in blocks:
        cut = (np.datetime64(lo) - np.timedelta64(embargo_days, "D")).astype(str)
        tr = exit_day.astype(str) < cut
        te = (entry_day >= lo) & (entry_day <= hi)
        if tr.sum() < 40 or te.sum() == 0:
            continue
        xtr, xte = standardize(x[tr], x[te])
        base = y[tr].mean()
        if model == "logit":
            p = logistic_predict(logistic_fit(xtr, y[tr], c), xte)
        else:
            p = tree_predict(tree_fit(xtr, y[tr]), xte)
        take[te] = p > base
        tested[te] = True
    return np.where(tested, take, False), tested

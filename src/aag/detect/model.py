"""A gradient-boosted scorer with a drift check. Retrained on a schedule, or early when the score
distribution moves (population stability index above the configured limit)."""

from __future__ import annotations

import numpy as np
from sklearn.ensemble import HistGradientBoostingClassifier

from .. import config


class Scorer:
    def __init__(self) -> None:
        self.clf: HistGradientBoostingClassifier | None = None
        self.edges: np.ndarray | None = None
        self.ref: np.ndarray | None = None
        self.trained_day = -1
        self.fits = 0

    @property
    def ready(self) -> bool:
        return self.clf is not None

    def fit(self, X: np.ndarray, y: np.ndarray, day: int, w: np.ndarray | None = None) -> bool:
        if len(y) < 200 or y.min() == y.max():
            return False
        m = config.defence()["model"]
        clf = HistGradientBoostingClassifier(max_iter=int(m["max_iter"]), learning_rate=float(m["learning_rate"]), max_leaf_nodes=int(m["max_leaf_nodes"]), random_state=0)
        clf.fit(X, y, sample_weight=w)
        self.clf = clf
        s = clf.predict_proba(X)[:, 1]
        self.edges = np.quantile(s, np.linspace(0, 1, 11)[1:-1])
        self.ref = np.bincount(np.searchsorted(self.edges, s), minlength=10) / len(s)
        self.trained_day = day
        self.fits += 1
        return True

    def score(self, X: np.ndarray) -> np.ndarray:
        assert self.clf is not None
        if len(X) == 0:
            return np.empty(0)
        return self.clf.predict_proba(X)[:, 1]

    def psi(self, scores: np.ndarray) -> float:
        if self.edges is None or self.ref is None or len(scores) < 50:
            return 0.0
        cur = np.bincount(np.searchsorted(self.edges, scores), minlength=10) / len(scores)
        a, b = np.clip(cur, 1e-4, None), np.clip(self.ref, 1e-4, None)
        return float(np.sum((a - b) * np.log(a / b)))

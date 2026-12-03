"""A column table of equal-length numpy arrays: events, features and outcomes."""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

import numpy as np


class Table:
    def __init__(self, **cols: Any) -> None:
        self.cols: dict[str, np.ndarray] = {k: np.asarray(v) for k, v in cols.items()}
        lens = {len(v) for v in self.cols.values()}
        assert len(lens) <= 1, f"columns differ in length: { {k: len(v) for k, v in self.cols.items()} }"

    @property
    def n(self) -> int:
        return len(next(iter(self.cols.values()))) if self.cols else 0

    def __getitem__(self, k: str) -> np.ndarray:
        return self.cols[k]

    def __setitem__(self, k: str, v: Any) -> None:
        v = np.asarray(v)
        assert not self.cols or len(v) == self.n, k
        self.cols[k] = v

    def __contains__(self, k: str) -> bool:
        return k in self.cols

    def take(self, idx: Any) -> Table:
        return Table(**{k: v[idx] for k, v in self.cols.items()})

    @staticmethod
    def concat(tables: Iterable[Table]) -> Table:
        ts = [t for t in tables if t.n]
        if not ts:
            return Table()
        keys = list(ts[0].cols)
        return Table(**{k: np.concatenate([t.cols[k] for t in ts]) for k in keys})

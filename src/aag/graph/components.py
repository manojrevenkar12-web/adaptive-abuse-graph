"""Links signups that share a salted device fingerprint, or a quiet /24 prefix in the same 15 minutes.
Busy prefixes (VPN exits, Tor exits, carrier NAT) never link: thousands of real users share them."""

from __future__ import annotations

import numpy as np
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components


def _chain_edges(keys: np.ndarray, rows: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Connect consecutive rows that share a key (a chain is enough for connectivity)."""
    if len(rows) < 2:
        return np.empty(0, np.int64), np.empty(0, np.int64)
    order = np.argsort(keys, kind="stable")
    k, r = keys[order], rows[order]
    same = k[1:] == k[:-1]
    return r[:-1][same], r[1:][same]


def bucket_key(prefix: np.ndarray, t: np.ndarray) -> np.ndarray:
    return prefix.astype(np.int64) * 100_000 + np.floor(t * 4).astype(np.int64)


def components(dhash: np.ndarray, prefix: np.ndarray, t: np.ndarray, quiet: np.ndarray) -> np.ndarray:
    n = len(dhash)
    if n == 0:
        return np.empty(0, np.int64)
    rows = np.arange(n)
    a1, b1 = _chain_edges(dhash, rows)
    q = rows[quiet]
    a2, b2 = _chain_edges(bucket_key(prefix[q], t[q]), q)
    a, b = np.concatenate([a1, a2]), np.concatenate([b1, b2])
    m = coo_matrix((np.ones(len(a), np.int8), (a, b)), shape=(n, n))
    _, labels = connected_components(m, directed=False)
    return labels.astype(np.int64)


def lookup(keys: np.ndarray, values: np.ndarray, query: np.ndarray, missing: int = -1) -> np.ndarray:
    """For each query key, the value of any row with that key (or missing)."""
    if len(keys) == 0:
        return np.full(len(query), missing, np.int64)
    uk, idx = np.unique(keys, return_index=True)
    pos = np.searchsorted(uk, query).clip(0, len(uk) - 1)
    hit = uk[pos] == query
    return np.where(hit, values[idx[pos]], missing)

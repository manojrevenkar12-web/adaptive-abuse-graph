"""Features at decision time. Only events before the decision are visible; prefix counts are released with
Laplace noise; devices are salted hashes. Graph features come from components built on past signups."""

from __future__ import annotations

import numpy as np

from ..graph.components import bucket_key, components
from ..privacy.minimise import Privacy
from ..world.table import Table

SIGNUP_FEATURES = [
    "net_residential", "net_mobile", "net_vpn", "net_tor", "net_datacenter",
    "name_entropy", "log_fill_seconds", "fingerprint_consistency", "hour_sin", "hour_cos",
    "prefix_1h", "prefix_24h", "prefix_7d", "device_seen",
]  # fmt: skip
GRAPH_FEATURES = ["cluster_size", "cluster_new_24h", "cluster_abuse_share", "cluster_labelled", "cluster_per_device"]
LOGIN_FEATURES = [
    "net_residential", "net_mobile", "net_vpn", "net_tor", "net_datacenter",
    "known_prefix", "new_device", "hour_sin", "hour_cos", "prefix_attempts_1h", "prefix_failures_1h", "account_attempts_24h",
]  # fmt: skip
QUIET_PREFIX_7D = 40.0


def _window_counts(hkey: np.ndarray, ht: np.ndarray, qkey: np.ndarray, qt: np.ndarray, span: float) -> np.ndarray:
    """For each query: events with the same key in [t - span, t), among history and earlier queries."""
    _, inv = np.unique(np.concatenate([hkey, qkey]), return_inverse=True)  # small ints: exact in float64
    keys = inv.astype(np.float64) * 1e4 + np.concatenate([ht, qt])
    s = np.sort(keys)
    q = inv[len(hkey) :].astype(np.float64) * 1e4 + qt
    return (np.searchsorted(s, q, side="left") - np.searchsorted(s, q - span, side="left")).astype(float)


class KeyIndex:
    """Past events indexed by key and time, built once per context; counts for queries are binary searches."""

    def __init__(self, keys: np.ndarray, t: np.ndarray, values: np.ndarray | None = None) -> None:
        self.uk, first, inv = np.unique(keys, return_index=True, return_inverse=True)
        self.s = np.sort(inv.astype(np.float64) * 1e4 + t)
        self.first_value = values[first] if values is not None else None

    def _rank(self, q: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        if not len(self.uk):
            return np.zeros(len(q), np.int64), np.zeros(len(q), bool)
        r = np.searchsorted(self.uk, q).clip(0, len(self.uk) - 1)
        return r, self.uk[r] == q

    def count(self, qkey: np.ndarray, qt: np.ndarray, span: float) -> np.ndarray:
        r, hit = self._rank(qkey)
        v = r.astype(np.float64) * 1e4 + qt
        past = np.where(hit, np.searchsorted(self.s, v) - np.searchsorted(self.s, v - span), 0)
        return past + _window_counts(np.empty(0, np.int64), np.empty(0), qkey, qt, span)

    def value(self, qkey: np.ndarray, missing: int = -1) -> np.ndarray:
        assert self.first_value is not None
        r, hit = self._rank(qkey)
        return np.where(hit, self.first_value[r] if len(self.uk) else missing, missing)


def _onehot(net: np.ndarray) -> np.ndarray:
    return np.eye(5)[net]


class SignupContext:
    """Everything the defence knows about past signups at time `cutoff`."""

    def __init__(self, hist: Table, cutoff: float, privacy: Privacy, g: np.random.Generator) -> None:
        self.hist, self.cutoff, self.privacy, self.g = hist, cutoff, privacy, g
        n = hist.n
        if n:
            up, inv, cnt = np.unique(hist["prefix"], return_inverse=True, return_counts=True)
            noisy7 = privacy.noisy(cnt, g)
            self.quiet_prefixes = up[noisy7 < QUIET_PREFIX_7D]
            quiet = noisy7[inv] < QUIET_PREFIX_7D
            comp = components(hist["dhash"], hist["prefix"], hist["t"], quiet)
            k = int(comp.max()) + 1
            lab = hist["label"]
            self.size = np.bincount(comp, minlength=k).astype(float)
            self.new24 = np.bincount(comp, weights=(hist["t"] >= cutoff - 24).astype(float), minlength=k)
            self.lab_n = np.bincount(comp, weights=(lab >= 0).astype(float), minlength=k)
            self.lab_abuse = np.bincount(comp, weights=(lab == 1).astype(float), minlength=k)
            dev_first = np.zeros(n, bool)
            dev_first[np.unique(hist["dhash"], return_index=True)[1]] = True
            self.devices = np.bincount(comp, weights=dev_first.astype(float), minlength=k).clip(1)
            self.comp = comp
            self.by_dev = KeyIndex(hist["dhash"], hist["t"], comp)
            self.by_bucket = KeyIndex(bucket_key(hist["prefix"], hist["t"]), hist["t"], comp)
        else:
            self.quiet_prefixes = np.empty(0, np.int64)
            self.comp = np.empty(0, np.int64)
            self.size = self.new24 = self.lab_n = self.lab_abuse = self.devices = np.zeros(0)
        e = np.empty(0, np.int64)
        self.pidx = KeyIndex(hist["prefix"] if n else e, hist["t"] if n else np.empty(0))
        self.didx = KeyIndex(hist["dhash"] if n else e, hist["t"] if n else np.empty(0))

    def cluster_of(self, batch: Table) -> np.ndarray:
        h = self.hist
        if not h.n:
            return np.full(batch.n, -1, np.int64)
        by_dev = self.by_dev.value(batch["dhash"])
        quiet = np.isin(batch["prefix"], self.quiet_prefixes)
        by_pre = self.by_bucket.value(bucket_key(batch["prefix"], batch["t"]))
        by_pre = np.where(quiet, by_pre, -1)
        pick_pre = (by_dev < 0) | ((by_pre >= 0) & (self.size[by_pre.clip(0)] > self.size[by_dev.clip(0)]))
        return np.where(pick_pre, by_pre, by_dev)

    def featurize(self, batch: Table, graph: bool) -> np.ndarray:
        h = self.hist
        hour = np.mod(batch["t"], 24.0)
        ang = 2 * np.pi * hour / 24.0
        cols = [
            _onehot(batch["net"]),
            batch["entropy"][:, None],
            np.log(batch["fill_s"])[:, None],
            batch["fp_consistency"][:, None],
            np.sin(ang)[:, None],
            np.cos(ang)[:, None],
        ]
        for span in (1.0, 24.0, 24.0 * 7):
            c = self.pidx.count(batch["prefix"], batch["t"], span)
            cols.append(np.log1p(np.clip(self.privacy.noisy(c, self.g), 0, None))[:, None])
        cols.append(np.log1p(self.didx.count(batch["dhash"], batch["t"], 24.0 * 400))[:, None])
        if graph:
            c = self.cluster_of(batch)
            ok = c >= 0
            ci = c.clip(0)
            z = lambda a: np.where(ok, a[ci], 0.0) if h.n else np.zeros(batch.n)  # noqa: E731
            share = np.where(ok, (z(self.lab_abuse) + 0.1) / (z(self.lab_n) + 0.5), 0.2) if h.n else np.full(batch.n, 0.2)
            cols += [
                np.log1p(z(self.size))[:, None],
                np.log1p(z(self.new24))[:, None],
                share[:, None],
                np.log1p(z(self.lab_n))[:, None],
                (z(self.size) / np.where(ok, z(self.devices), 1).clip(1))[:, None],
            ]
        return np.hstack(cols)


class LoginContext:
    def __init__(self, hist: Table, privacy: Privacy, g: np.random.Generator) -> None:
        self.hist, self.privacy, self.g = hist, privacy, g

    def featurize(self, batch: Table) -> np.ndarray:
        h = self.hist
        hp, ht = (h["prefix"], h["t"]) if h.n else (np.empty(0, np.int64), np.empty(0))
        hf = h["failed"] if h.n else np.empty(0, bool)
        ang = 2 * np.pi * np.mod(batch["t"], 24.0) / 24.0
        att = _window_counts(hp, ht, batch["prefix"], batch["t"], 1.0)
        fail = _window_counts(hp[hf], ht[hf], batch["prefix"], batch["t"], 1.0) if h.n else np.zeros(batch.n)
        ha = h["account"] if h.n else np.empty(0, np.int64)
        acc = _window_counts(ha, ht, batch["account"], batch["t"], 24.0)
        nz = lambda c: np.log1p(np.clip(self.privacy.noisy(c, self.g), 0, None))[:, None]  # noqa: E731
        return np.hstack([
            _onehot(batch["net"]), batch["known_prefix"][:, None].astype(float), batch["new_device"][:, None].astype(float),
            np.sin(ang)[:, None], np.cos(ang)[:, None], nz(att), nz(fail), np.log1p(acc)[:, None],
        ])  # fmt: skip

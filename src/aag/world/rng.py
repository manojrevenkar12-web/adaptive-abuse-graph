"""Every random draw is keyed by (seed, name, ...), so every design sees the same luck."""

from __future__ import annotations

import hashlib

import numpy as np


def key(*parts: object) -> int:
    h = hashlib.blake2b("|".join(map(str, parts)).encode(), digest_size=8)
    return int.from_bytes(h.digest(), "little")


def rng(*parts: object) -> np.random.Generator:
    return np.random.default_rng(key(*parts))

"""What the detectors may see: a /24 prefix, never the address; a device fingerprint salted per period, so
links break when the salt rotates; per-prefix counts released with Laplace noise. No message content."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from .. import config


@dataclass(frozen=True)
class Privacy:
    device_salt_days: int
    dp_epsilon: float | None  # None: exact counts

    @staticmethod
    def deployed() -> Privacy:
        p = config.privacy()
        eps = p["dp_epsilon_per_count"]
        return Privacy(int(p["device_salt_days"]), None if eps is None else float(eps))

    def device_hash(self, device: np.ndarray, day: np.ndarray, seed: int) -> np.ndarray:
        """A keyed hash of the fingerprint and the salt period. Same device, same period: same hash."""
        epoch = (day // self.device_salt_days).astype(np.uint64)
        x = device.astype(np.uint64) ^ (epoch * np.uint64(0x9E3779B97F4A7C15)) ^ np.uint64(seed * 0x632BE5AB)
        x ^= x >> np.uint64(33)
        x *= np.uint64(0xFF51AFD7ED558CCD)
        x ^= x >> np.uint64(33)
        return (x >> np.uint64(1)).astype(np.int64)

    def noisy(self, counts: np.ndarray, g: np.random.Generator) -> np.ndarray:
        """Laplace mechanism, sensitivity 1 (one person adds one event to one count)."""
        if self.dp_epsilon is None:
            return counts.astype(float)
        return counts + g.laplace(0.0, 1.0 / self.dp_epsilon, len(counts))

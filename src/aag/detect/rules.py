"""The status quo: hand-written limits, the kind most mail services start with."""

from __future__ import annotations

import numpy as np

from ..world.population import DC, TOR, VPN
from ..world.table import Table

# column positions in the signup feature matrix (see context.SIGNUP_FEATURES)
PREFIX_1H, DEVICE_SEEN = 10, 13
LOGIN_FAIL_1H = 10


def signup_rules(b: Table, X: np.ndarray) -> np.ndarray:
    a = np.full(b.n, "allow", dtype=object)
    net = b["net"]
    burst = np.expm1(X[:, PREFIX_1H])
    dev = np.expm1(X[:, DEVICE_SEEN])
    a[(net == VPN) | (net == TOR)] = "captcha"
    a[(burst > 10) & (net != VPN) & (net != TOR)] = "captcha"
    a[burst > 30] = "block"
    a[net == DC] = "block"
    a[dev >= 5] = "block"
    return a


def login_rules(b: Table, X: np.ndarray) -> np.ndarray:
    a = np.full(b.n, "allow", dtype=object)
    a[(~b["known_prefix"]) & b["new_device"]] = "step_up"
    a[b["net"] == TOR] = "step_up"
    a[np.expm1(X[:, LOGIN_FAIL_1H]) > 20] = "block"
    return a

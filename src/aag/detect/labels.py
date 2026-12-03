"""What the defence believes about past signups on a given day. Labels arrive late and some are lies:
attackers file "not spam" from their own accounts. Trusted labels ignore that feedback and the defence's
own takedowns, so the model does not learn from what it already decided."""

from __future__ import annotations

import numpy as np

from .. import config
from ..world.table import Table

NEVER = 10**6


def signup_labels(h: Table, day: int, trusted: bool) -> np.ndarray:
    """-1 unknown, 0 legit, 1 abuse, as known at the end of `day - 1`."""
    if not h.n:
        return np.empty(0, np.int8)
    lab = config.world()["labels"]
    delay, quiet = int(lab["delay_days"]), int(lab["presumed_legit_after_days"])
    out = np.full(h.n, -1, np.int8)
    rev = h["review_day"] < day
    abuse = (rev & (h["verdict"] == 1)) | (h["catch_day"] + delay < day)
    if not trusted:
        abuse |= h["takedown_day"] < day
    legit = (rev & (h["verdict"] == 0)) | (h["created"] & (h["day"] + quiet < day) & ~abuse & (h["takedown_day"] >= day))
    if not trusted:
        legit |= h["feedback_day"] < day
    out[legit] = 0
    if trusted:
        out[abuse] = 1
    else:
        out[abuse & ~(h["feedback_day"] < day)] = 1  # "not spam" feedback wins: this is how poisoning works
    return out


def login_labels(h: Table, day: int) -> np.ndarray:
    if not h.n:
        return np.empty(0, np.int8)
    out = np.full(h.n, -1, np.int8)
    out[h["no_such_account"] & (h["day"] < day)] = 1  # attempts on accounts that do not exist
    out[h["reported_day"] < day] = 1  # a user reported the takeover
    out[h["succeeded"] & (h["day"] + 3 < day) & (h["reported_day"] >= day)] = 0
    return out

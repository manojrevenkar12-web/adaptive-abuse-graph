"""Real users of a privacy-first mail service: signups and logins. Many arrive through VPN or Tor.

Observable network classes: 0 residential, 1 mobile (carrier NAT), 2 VPN exit, 3 Tor exit, 4 datacenter.
A residential proxy is observed as residential."""

from __future__ import annotations

import numpy as np

from .. import config
from .rng import key, rng
from .table import Table

NETS = ["residential", "mobile", "vpn", "tor", "datacenter"]
RES, MOB, VPN, TOR, DC = range(5)
OFFSET = 1_000_000
DC_ATTACKER = 60  # the first prefixes of the datacenter pool are cheap hosting the attackers rent


def pool_size(net: int) -> int:
    return int(config.world()["pools"][NETS[net]])


def draw_prefix(g: np.random.Generator, net: np.ndarray) -> np.ndarray:
    out = np.empty(len(net), dtype=np.int64)
    for c in range(5):
        m = net == c
        lo = DC_ATTACKER if c == DC else 0
        out[m] = c * OFFSET + g.integers(lo, pool_size(c), m.sum())
    return out


def legit_signups(seed: int, split: str, day: int) -> Table:
    w = config.world()["legit"]
    g = rng(seed, split, "legit_signup", day)
    n = int(g.poisson(w["signups_per_day"]))
    mix = np.array([w["net_mix"][k] for k in NETS])
    net = g.choice(5, n, p=mix / mix.sum())
    restricted = g.random(n) < w["restricted_country_share"]
    net[restricted] = np.where(g.random(restricted.sum()) < 0.6, TOR, VPN)
    hour = np.mod(g.normal(14.0, 4.5, n), 24.0)
    return Table(
        t=day * 24.0 + hour,
        day=np.full(n, day),
        net=net,
        prefix=draw_prefix(g, net),
        device=g.integers(1, 2**62, n, dtype=np.int64),
        entropy=g.beta(2.0, 5.0, n),
        fill_s=g.lognormal(np.log(45.0), 0.5, n),
        fp_consistency=g.beta(8.0, 2.0, n),  # how well the browser's signals agree with each other
        abuse=np.zeros(n, bool),
        campaign=np.full(n, -1),
        solver=np.zeros(n, bool),
        sms=np.zeros(n, bool),
        poison=np.zeros(n, bool),
        sleep=np.zeros(n, dtype=np.int64),
        restricted=restricted,
    )


def _account_home(accounts: np.ndarray, seed: int) -> tuple[np.ndarray, np.ndarray]:
    """Each account's usual network class and prefix, fixed per account."""
    w = config.world()["legit"]
    mix = np.cumsum([w["net_mix"][k] for k in NETS])
    mix = mix / mix[-1]
    u = np.array([(key(seed, "home", int(a)) % 10_000) / 10_000 for a in accounts])
    net = np.searchsorted(mix, u, side="right").clip(0, 4)
    pref = np.array([key(seed, "home_prefix", int(a)) for a in accounts], dtype=np.uint64)
    sizes = np.array([pool_size(int(c)) - (DC_ATTACKER if c == DC else 0) for c in net], dtype=np.uint64)
    lo = np.where(net == DC, DC_ATTACKER, 0)
    prefix = net * OFFSET + lo + (pref % sizes).astype(np.int64)
    return net, prefix


KNOWN_PREFIX = np.array([0.92, 0.85, 0.35, 0.05, 0.8])  # VPN and Tor users rotate exits


def reused_password(seed: int, accounts: np.ndarray) -> np.ndarray:
    share = float(config.world()["legit"]["password_reuse"])
    return np.array([(key(seed, "reuse", int(a)) % 10_000) < share * 10_000 for a in accounts])


def legit_logins(seed: int, split: str, day: int) -> Table:
    w = config.world()
    g = rng(seed, split, "legit_login", day)
    n = int(g.poisson(w["legit"]["logins_per_day"]))
    acct = g.integers(0, int(w["existing_accounts"]), n)
    net, home = _account_home(acct, seed)
    known = g.random(n) < KNOWN_PREFIX[net]
    prefix = np.where(known, home, draw_prefix(g, net))
    hour = np.mod(g.normal(13.0, 5.0, n), 24.0)
    return Table(
        t=day * 24.0 + hour,
        day=np.full(n, day),
        account=acct,
        net=net,
        prefix=prefix,
        device=g.integers(1, 2**62, n, dtype=np.int64),
        known_prefix=known,
        new_device=g.random(n) < float(w["legit"]["new_device_login"]),
        account_exists=np.ones(n, bool),
        pw_valid=np.ones(n, bool),
        mailbox=np.ones(n, bool),
        abuse=np.zeros(n, bool),
        campaign=np.full(n, -1),
    )

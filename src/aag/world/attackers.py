"""Attacker campaigns. Each one picks a tactic, pays for it, and changes tactic when probing the live defence
says another one earns more per euro. Bulk-signup campaigns create spam accounts; takeover campaigns stuff
leaked credentials into the login form."""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from typing import Any

import numpy as np

from .. import config
from .population import DC, DC_ATTACKER, OFFSET, RES, TOR, VPN, draw_prefix, reused_password
from .rng import rng
from .table import Table

PROXY_STRIDE = 293  # proxy exits are spread across the residential address space
INFRA_NET = {"datacenter": DC, "residential_proxy": RES, "vpn": VPN, "tor": TOR}


@dataclass(frozen=True)
class Tactic:
    infra: str
    fp_reuse: int
    names: str = "random"
    timing: str = "bot"
    browser: str = "cheap"
    pacing: str = "burst"
    solver: bool = False
    sms: bool = False
    sleep: int = 0

    def label(self) -> str:
        parts = [self.infra.replace("_", " "), f"{self.fp_reuse}/fingerprint"]
        if self.names == "mimic":
            parts.append("human-like names")
        if self.timing == "human":
            parts.append("human timing")
        if self.browser == "antidetect":
            parts.append("antidetect browser")
        if self.pacing == "spread":
            parts.append("spread over the day")
        if self.solver:
            parts.append("CAPTCHA farm")
        if self.sms:
            parts.append("SMS numbers")
        if self.sleep:
            parts.append(f"sleeps {self.sleep}d")
        return ", ".join(parts)

    def base_cost(self) -> float:
        c = config.attackers()["costs"]
        cost = float(c["infra"][self.infra]) + float(c["new_fingerprint"]) / self.fp_reuse
        cost += float(c["mimic_names"]) if self.names == "mimic" else 0.0
        cost += float(c["human_timing"]) if self.timing == "human" else 0.0
        cost += float(c["antidetect_browser"]) if self.browser == "antidetect" else 0.0
        return cost

    def mutations(self, kind: str) -> list[Tactic]:
        space = config.attackers()["tactic_space"]
        dims = ["infra", "fp_reuse"] if kind == "takeover" else ["infra", "fp_reuse", "names", "timing", "browser", "pacing", "solver", "sms"]
        out = []
        for d in dims:
            for v in space[d]:
                if kind == "takeover" and d == "infra" and v not in ("datacenter", "residential_proxy"):
                    continue
                if v != getattr(self, d):
                    out.append(replace(self, **{d: v}))
        return out


# expected effect of each defender action on an attempt, from the attacker's point of view
def pass_and_cost(t: Tactic, actions: np.ndarray, kind: str) -> tuple[np.ndarray, np.ndarray]:
    c = config.attackers()["costs"]
    p = np.ones(len(actions))
    cost = np.zeros(len(actions))
    a = actions
    cost[a == "pow_low"] += float(c["pow_low"])
    cost[a == "pow_high"] += float(c["pow_high"])
    cap = a == "captcha"
    p[cap] = 0.85 if t.solver else 0.05
    cost[cap] += float(c["captcha_solver"]) if t.solver else 0.0
    st = a == "step_up"
    if kind == "takeover":
        p[st] = 0.05  # needs access to the victim's recovery mailbox
    else:
        p[st] = 0.9 if t.sms else 0.0
        cost[st] += float(c["sms_verification"]) if t.sms else 0.0
    p[a == "review"] = 0.2
    p[a == "block"] = 0.0
    return p, cost


@dataclass
class Campaign:
    cid: int
    kind: str  # bulk_signup | takeover
    start: int
    end: int
    budget: float
    tactic: Tactic
    poison: bool
    history: list[dict[str, Any]] = field(default_factory=list)
    est_cost: float = 0.0
    paused: bool = False

    def active(self, day: int) -> bool:
        return self.start <= day < self.end

    def value(self) -> float:
        a = config.attackers()
        return float(a["value_per_takeover"]) if self.kind == "takeover" else float(a["value_per_active_account"])

    def volume(self, cost: float) -> int:
        """Attempts a day: the budget buys them, the infrastructure caps them."""
        return min(int(self.budget / max(cost, 1e-4)), 4000)

    def attempts(self) -> int:
        n = self.volume(self.est_cost or self.tactic.base_cost())
        return max(1, int(n * 0.05)) if self.paused else n


def schedule(seed: int, split: str, days: int) -> list[Campaign]:
    a = config.attackers()
    g = rng(seed, split, "campaigns")
    out: list[Campaign] = []
    held = a["heldout_new_tactics"] if split == "heldout" else None
    for kind, k in a["campaigns_per_season"].items():
        lo, hi = a["budgets"][kind]
        for _ in range(int(k)):
            start = int(g.integers(0, max(1, days - 6)))
            end = min(days, start + int(g.integers(7, 16)))
            if kind == "takeover":
                tactic = Tactic(infra="datacenter", fp_reuse=40)
            else:
                st = dict(a["start_tactic"])
                if held:
                    st["infra"] = str(g.choice(held["start_infra_mix"]))
                    st.update(names="mimic", timing="human", pacing="spread")
                tactic = Tactic(**st, sleep=int(held["sleep_days"]) if held else 0)
            out.append(Campaign(len(out), kind, start, end, float(g.uniform(lo, hi)), tactic, kind == "bulk_signup" and bool(g.random() < float(a["poison_share"]))))
    return out


def _prefixes(g: np.random.Generator, t: Tactic, n: int) -> np.ndarray:
    net = INFRA_NET[t.infra]
    k = max(1, n // max(1, t.fp_reuse) + 1)
    if net == DC:
        base = DC * OFFSET + g.integers(0, DC_ATTACKER, k)
    elif t.infra == "residential_proxy":
        base = RES * OFFSET + PROXY_STRIDE * g.integers(0, int(config.world()["pools"]["residential_proxy"]), k)
    else:
        base = draw_prefix(g, np.full(max(1, n // max(1, t.fp_reuse) + 1), net))
    return np.repeat(base, t.fp_reuse)[:n]


def signups(seed: int, split: str, c: Campaign, day: int, n: int, tactic: Tactic | None = None, tag: str = "live") -> Table:
    t = tactic or c.tactic
    g = rng(seed, split, "bulk", c.cid, day, tag, t)
    net = np.full(n, INFRA_NET[t.infra])
    burst = (float(g.uniform(0, 22)) + g.uniform(0, 2, n)) % 24
    hour = burst if t.pacing == "burst" else np.mod(g.normal(14.0, 4.5, n), 24.0)
    dev = np.repeat(g.integers(1, 2**62, n // t.fp_reuse + 1, dtype=np.int64), t.fp_reuse)[:n]
    return Table(
        t=day * 24.0 + hour,
        day=np.full(n, day),
        net=net,
        prefix=_prefixes(g, t, n),
        device=dev,
        entropy=g.beta(2.0, 5.0, n) if t.names == "mimic" else g.beta(6.0, 2.0, n),
        fill_s=g.lognormal(np.log(38.0), 0.6, n) if t.timing == "human" else g.lognormal(np.log(4.0), 0.3, n),
        fp_consistency=g.beta(6.0, 2.5, n) if t.browser == "antidetect" else g.beta(2.0, 3.0, n),
        abuse=np.ones(n, bool),
        campaign=np.full(n, c.cid),
        solver=np.full(n, t.solver),
        sms=np.full(n, t.sms),
        poison=np.full(n, c.poison),
        sleep=np.full(n, t.sleep, dtype=np.int64),
        restricted=np.zeros(n, bool),
    )


def logins(seed: int, split: str, c: Campaign, day: int, n: int, tactic: Tactic | None = None, tag: str = "live") -> Table:
    t = tactic or c.tactic
    w = config.world()
    g = rng(seed, split, "stuff", c.cid, day, tag, t)
    exists = g.random(n) < 0.6
    acct = np.where(exists, g.integers(0, int(w["existing_accounts"]), n), int(w["existing_accounts"]) + g.integers(0, 10**6, n))
    pw = exists & reused_password(seed, acct)
    return Table(
        t=day * 24.0 + g.uniform(0, 24, n),
        day=np.full(n, day),
        account=acct,
        net=np.full(n, INFRA_NET[t.infra]),
        prefix=_prefixes(g, t, n),
        device=np.repeat(g.integers(1, 2**62, n // t.fp_reuse + 1, dtype=np.int64), t.fp_reuse)[:n],
        known_prefix=np.zeros(n, bool),
        new_device=np.ones(n, bool),
        account_exists=exists,
        pw_valid=pw,
        mailbox=g.random(n) < 0.05,
        abuse=np.ones(n, bool),
        campaign=np.full(n, c.cid),
    )

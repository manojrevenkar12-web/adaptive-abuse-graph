"""An agent that turns suspicious clusters into blocking rules. A model writes the rule; code decides whether
it ships: the rule is backtested on the last days of traffic, run on a canary share of matching signups,
and rolled back if the canary hits look like real users."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any, Protocol

import numpy as np

from .. import config
from ..world.rng import rng
from ..world.table import Table


@dataclass
class Cluster:
    cid: int
    size: int
    new_24h: int
    mean_score: float
    devices: list[int]
    prefixes: list[int]
    quiet_prefixes: list[int]
    explanation: dict[str, Any]


@dataclass
class Rule:
    rid: int
    devices: frozenset[int]
    prefixes: frozenset[int]
    ranges: frozenset[int]  # /16 ranges (prefix // 256): what an over-eager rule blocks
    created: int
    source: str  # which cluster and what kind of proposal (for the report)
    state: str = "proposed"  # proposed -> rejected | canary -> live | rolled_back
    reason: str = ""
    canary_hits: int = 0
    canary_legit_like: int = 0
    live_hits: int = 0
    legit_blocked: int = 0  # ground truth, used only by the report
    history: list[str] = field(default_factory=list)

    def matches(self, b: Table) -> np.ndarray:
        hit = np.isin(b["dhash"], list(self.devices)) | np.isin(b["prefix"], list(self.prefixes))
        if self.ranges:
            hit |= np.isin(b["prefix"] // 256, list(self.ranges))
        return hit


class Planner(Protocol):
    def propose(self, clusters: list[Cluster], others: list[Cluster], day: int) -> list[tuple[Cluster, frozenset[int], frozenset[int], frozenset[int], str]]: ...


class SimulatedPlanner:
    """Stands in for a language model with known error rates: usually right, sometimes too broad
    (blocks whole shared prefixes), sometimes looking at the wrong cluster."""

    def __init__(self, seed: int, split: str) -> None:
        self.seed, self.split = seed, split
        self.p = config.defence()["agent"]["simulated_planner"]

    def propose(self, clusters: list[Cluster], others: list[Cluster], day: int) -> list[tuple[Cluster, frozenset[int], frozenset[int], frozenset[int], str]]:
        out = []
        none: frozenset[int] = frozenset()
        for c in clusters:
            u = float(rng(self.seed, self.split, "planner", day, c.cid).random())
            if u < float(self.p["correct"]):
                out.append((c, frozenset(c.devices), frozenset(c.quiet_prefixes), none, "precise"))
            elif u < float(self.p["correct"]) + float(self.p["overbroad"]):
                out.append((c, none, frozenset(c.prefixes), frozenset(p // 256 for p in c.prefixes), "overbroad"))
            elif others:
                o = others[int(rng(self.seed, self.split, "wrong", day, c.cid).integers(0, len(others)))]
                out.append((c, frozenset(o.devices), frozenset(o.quiet_prefixes), none, "wrong cluster"))
        return out


SYSTEM = (
    "You write blocking rules for an anti-abuse team at a privacy-first mail service. For each cluster, return the "
    "salted device hashes and /24 prefixes that identify it. Never include a prefix marked busy: VPN exits, Tor exits and "
    'carrier NAT are shared by many real users. Answer with JSON: {"rules": [{"cluster": id, "devices": [...], "prefixes": [...], "ranges": []}]}.'
)


class LLMPlanner:
    """Asks a model through any client with `messages.create` (the Anthropic SDK shape). Code still gates every rule."""

    def __init__(self, client: Any, model: str = "claude-sonnet-5-5") -> None:
        self.client, self.model = client, model

    def propose(self, clusters: list[Cluster], others: list[Cluster], day: int) -> list[tuple[Cluster, frozenset[int], frozenset[int], frozenset[int], str]]:
        if not clusters:
            return []
        body = [{"cluster": c.cid, "size": c.size, "new_24h": c.new_24h, "mean_score": round(c.mean_score, 3), "devices": c.devices[:50],
                 "quiet_prefixes": c.quiet_prefixes[:50], "busy_prefixes": sorted(set(c.prefixes) - set(c.quiet_prefixes))[:50], "why": c.explanation} for c in clusters]  # fmt: skip
        msg = self.client.messages.create(model=self.model, max_tokens=2000, system=SYSTEM, messages=[{"role": "user", "content": json.dumps(body)}])
        text = "".join(getattr(part, "text", "") for part in msg.content)
        try:
            rules = json.loads(text[text.index("{") : text.rindex("}") + 1])["rules"]
        except (ValueError, KeyError):
            return []
        by_id = {c.cid: c for c in clusters}
        out = []
        for r in rules:
            c = by_id.get(int(r.get("cluster", -1)))
            if c is not None:
                out.append((c, frozenset(int(x) for x in r.get("devices", [])), frozenset(int(x) for x in r.get("prefixes", [])), frozenset(int(x) for x in r.get("ranges", [])), "model"))
        return out


class RuleDesk:
    """Proposes, gates, canaries and rolls back rules."""

    def __init__(self, planner: Planner, gated: bool) -> None:
        self.planner, self.gated = planner, gated
        self.cfg = config.defence()["agent"]
        self.rules: list[Rule] = []

    def active(self) -> list[Rule]:
        return [r for r in self.rules if r.state in ("canary", "live")]

    def apply(self, b: Table) -> np.ndarray:
        """Rows a rule blocks. A canary rule blocks only its canary share of matching rows."""
        hit = np.zeros(b.n, bool)
        canary = (b["eid"] % 1000) < int(float(self.cfg["canary_share"]) * 1000)
        for r in self.active():
            m = r.matches(b)
            if r.state == "canary":
                m &= canary
            hit |= m
        return hit

    def record(self, b: Table, scores: np.ndarray) -> None:
        """After a block of decisions: count hits per rule (canary hits that look like real users count against it)."""
        canary = (b["eid"] % 1000) < int(float(self.cfg["canary_share"]) * 1000)
        for r in self.active():
            m = r.matches(b)
            if r.state == "canary":
                m &= canary
                r.canary_hits += int(m.sum())
                r.canary_legit_like += int((m & (scores < 0.3)).sum())
            else:
                r.live_hits += int(m.sum())
            r.legit_blocked += int((m & ~b["abuse"]).sum())

    def end_of_day(self, day: int, clusters: list[Cluster], others: list[Cluster], recent: Table, recent_labels: np.ndarray, recent_scores: np.ndarray, busy: set[int] | None = None) -> None:
        for r in self.active():
            if r.state == "canary" and r.created < day:
                if r.canary_legit_like > int(self.cfg["rollback_legit_loss"]):
                    r.state, r.reason = "rolled_back", f"{r.canary_legit_like} canary hits looked like real users"
                else:
                    r.state = "live"
        known = {d for r in self.active() for d in r.devices}
        fresh = [c for c in clusters if not (set(c.devices) & known)][: int(self.cfg["proposals_per_day"])]
        for c, devs, prefs, ranges, kind in self.planner.propose(fresh, others, day):
            r = Rule(len(self.rules), devs, prefs, ranges, day, f"cluster {c.cid} ({c.size} signups), {kind}")
            shared = (set(prefs) & busy) | {p for p in busy if p // 256 in ranges} if busy else set()
            if not devs and not prefs and not ranges:
                r.state, r.reason = "rejected", "empty rule"
            elif self.gated and shared:
                r.state, r.reason = "rejected", f"covers {len(shared)} shared prefixes (VPN, Tor or carrier NAT)"
            elif not self.gated:
                r.state = "live"
            else:
                m = r.matches(recent)
                n = int(m.sum())
                legit_like = int((m & ((recent_labels == 0) | ((recent_labels < 0) & (recent_scores < 0.3)))).sum())
                g = self.cfg["gate"]
                if n < int(g["min_matches"]):
                    r.state, r.reason = "rejected", f"backtest matched {n} signups, needs {g['min_matches']}"
                elif legit_like / n > float(g["max_legit_share"]):
                    r.state, r.reason = "rejected", f"backtest: {legit_like} of {n} matches look like real users"
                else:
                    r.state = "canary"
            self.rules.append(r)

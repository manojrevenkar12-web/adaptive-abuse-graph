"""One season of the simulated service under one defence design. Legit traffic is identical for every design;
attackers see only what each design does to their probes, and adapt to it."""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any

import numpy as np

from .. import config
from ..detect.context import GRAPH_FEATURES, SIGNUP_FEATURES, LoginContext, SignupContext
from ..detect.labels import NEVER, login_labels, signup_labels
from ..detect.model import Scorer
from ..detect.rules import DEVICE_SEEN, login_rules, signup_rules
from ..privacy.minimise import Privacy
from ..respond.agent import Cluster, RuleDesk, SimulatedPlanner
from ..respond.policy import cost_logins, cost_signups, privacy_user, threshold_logins, threshold_signups
from ..world import attackers as atk
from ..world.population import legit_logins, legit_signups
from ..world.rng import rng
from ..world.table import Table

BLOCKS = 6
CLUSTER_SHARE = len(SIGNUP_FEATURES) + GRAPH_FEATURES.index("cluster_abuse_share")
HOURS = 24 // BLOCKS


@dataclass(frozen=True)
class Design:
    name: str
    model: bool = True
    graph: bool = False
    policy: str = "threshold"  # threshold | cost
    trusted: bool = False
    takedown: bool = False
    agent: str | None = None  # gated | ungated
    retrain: bool = True
    ramp: bool = False  # sending limit for new accounts


DESIGNS = {
    "rules": Design("rules", model=False),
    "model": Design("model"),
    "graph": Design("graph", graph=True, takedown=True),
    "platform": Design("platform", graph=True, policy="cost", trusted=True, takedown=True, agent="gated", ramp=True),
    "platform_no_gate": Design("platform_no_gate", graph=True, policy="cost", trusted=True, takedown=True, agent="ungated", ramp=True),
    "platform_naive_labels": Design("platform_naive_labels", graph=True, policy="cost", trusted=False, takedown=True, agent="gated", ramp=True),
    "platform_no_ramp": Design("platform_no_ramp", graph=True, policy="cost", trusted=True, takedown=True, agent="gated"),
    "platform_static": Design("platform_static", graph=True, policy="cost", trusted=True, takedown=True, agent="gated", retrain=False, ramp=True),
}


def _with_draws(t: Table, seed: int, split: str, day: int, tag: str, base: int) -> Table:
    g = rng(seed, split, "draws", tag, day)
    t["eid"] = base + np.arange(t.n)
    t["u1"], t["u2"], t["u3"] = g.random(t.n), g.random(t.n), g.random(t.n)
    return t


class Season:
    def __init__(self, seed: int, split: str, design: Design, privacy: Privacy | None = None) -> None:
        self.seed, self.split, self.d = seed, split, design
        self.priv = privacy or Privacy.deployed()
        w = config.world()
        self.days, self.burn = int(w["days"]), int(w["burn_in_days"])
        self.window = int(config.defence()["graph"]["window_days"])
        self.lab = w["labels"]
        self.campaigns = atk.schedule(seed, split, self.days)
        self.su: list[Table] = []  # signups per day, with decisions and outcomes
        self.sx: list[np.ndarray] = []  # their features at decision time
        self.li: list[Table] = []
        self.lx: list[np.ndarray] = []
        self.scorer, self.lscorer = Scorer(), Scorer()
        self.desk = RuleDesk(SimulatedPlanner(seed, split), gated=design.agent == "gated") if design.agent else None
        self.g = rng(seed, split, "noise", design.name, self.priv)
        self.latency_ms: list[float] = []
        self.daily: list[dict[str, Any]] = []
        self.tactics: list[dict[str, Any]] = []
        self.ctx_eod: SignupContext | None = None
        self.retrains = {"scheduled": 0, "drift": 0}
        self.takedowns = {"clusters": 0, "accounts": 0, "legit": 0}

    # ---- history ----
    def _hist(self, day: int, extra: Table | None = None) -> Table:
        parts = self.su[max(0, day - self.window) : day] + ([extra] if extra is not None and extra.n else [])
        h = Table.concat(parts)
        if h.n:
            h["label"] = signup_labels(h, day, self.d.trusted)
        return h

    # ---- decisions ----
    def decide_signups(self, b: Table, X: np.ndarray, review_budget: int, probe: bool = False) -> tuple[np.ndarray, np.ndarray]:
        p = self.scorer.score(X) if (self.d.model and self.scorer.ready) else np.full(b.n, np.nan)
        if np.isnan(p).all():
            a = signup_rules(b, X)
        elif self.d.policy == "cost":
            a, _ = cost_signups(p, b["net"], 0 if probe else review_budget, self._evidence(X))
        else:
            a = threshold_signups(p)
        if self.desk is not None:
            a[self.desk.apply(b)] = "block"
        if not probe and self.d.model:
            a[b["u3"] < 0.02] = "review"  # a random sample of every decision, blocks included, goes to an analyst: labels without selection bias
        return a, p

    def _evidence(self, X: np.ndarray) -> np.ndarray:
        """Evidence beyond the score: the device opened several accounts, or the cluster is mostly confirmed abuse."""
        g = config.defence()["privacy_guard"]
        ev = np.expm1(X[:, DEVICE_SEEN]) >= float(g["evidence_device_seen"])
        if self.d.graph:
            ev |= X[:, CLUSTER_SHARE] >= float(g["evidence_cluster_abuse_share"])
        return ev

    def decide_logins(self, b: Table, X: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        p = self.lscorer.score(X) if (self.d.model and self.lscorer.ready) else np.full(b.n, np.nan)
        if np.isnan(p).all():
            return login_rules(b, X), p
        return (cost_logins(p, b["net"]) if self.d.policy == "cost" else threshold_logins(p)), p

    # ---- attackers ----
    def _adapt(self, day: int) -> None:
        a = config.attackers()
        nprobe, margin = int(a["probe_signups"]), float(a["switch_margin"])
        for c in self.campaigns:
            if not c.active(day):
                continue
            if day == c.start or self.ctx_eod is None:
                c.est_cost = c.tactic.base_cost()
                continue
            best: tuple[float, atk.Tactic, float] | None = None
            cur, cur_cost = 0.0, c.tactic.base_cost()
            for t in [c.tactic, *c.tactic.mutations(c.kind)]:
                if c.kind == "bulk_signup":
                    pb = atk.signups(self.seed, self.split, c, day, nprobe, t, tag="probe")
                    pb["dhash"] = self.priv.device_hash(pb["device"], pb["day"], self.seed)
                    pb["eid"], pb["u3"] = np.arange(pb.n) + 10**9, np.ones(pb.n)
                    X = self.ctx_eod.featurize(pb, self.d.graph)
                    acts, _ = self.decide_signups(pb, X, 0, probe=True)
                    win = 1.0
                else:
                    pb = atk.logins(self.seed, self.split, c, day, nprobe, t, tag="probe")
                    X = LoginContext(self._login_hist(day), self.priv, self.g).featurize(pb)
                    acts, _ = self.decide_logins(pb, X)
                    win = 0.6 * float(config.world()["legit"]["password_reuse"])
                pas, extra = atk.pass_and_cost(t, acts, c.kind)
                cost = t.base_cost() + float(extra.mean())
                value = c.value() * (float(config.defence()["sending_ramp"]["attacker_value_share"]) if self.d.ramp and c.kind == "bulk_signup" else 1.0)
                profit = c.volume(cost) * (float(pas.mean()) * win * value - cost)  # expected profit per day
                if t == c.tactic:
                    cur, cur_cost = profit, cost
                if best is None or profit > best[0]:
                    best = (profit, t, cost)
            assert best is not None
            if best[0] > cur + margin * abs(cur):
                c.tactic, cur, cur_cost = best[1], best[0], best[2]
            c.est_cost = cur_cost
            c.paused = cur <= 0.0

    def _login_hist(self, day: int, extra: Table | None = None) -> Table:
        return Table.concat(self.li[max(0, day - 1) : day] + ([extra] if extra is not None and extra.n else []))

    # ---- one day ----
    def run_day(self, day: int) -> None:
        dcfg = config.defence()
        self._adapt(day)
        live = [c for c in self.campaigns if c.active(day)]
        bulk = [atk.signups(self.seed, self.split, c, day, c.attempts()) for c in live if c.kind == "bulk_signup"]
        su = Table.concat([legit_signups(self.seed, self.split, day), *bulk])
        su = su.take(np.argsort(su["t"], kind="stable"))
        su = _with_draws(su, self.seed, self.split, day, "su", day * 10**7)
        su["dhash"] = self.priv.device_hash(su["device"], su["day"], self.seed)
        n = su.n
        for col, v in (("action", np.full(n, "", dtype=object)), ("score", np.full(n, np.nan)), ("created", np.zeros(n, bool)), ("review_day", np.full(n, NEVER)),
                       ("verdict", np.full(n, -1, np.int8)), ("catch_day", np.full(n, NEVER)), ("takedown_day", np.full(n, NEVER)), ("feedback_day", np.full(n, NEVER)),
                       ("cost", np.zeros(n))):  # fmt: skip
            su[col] = v
        X_all = np.zeros((n, 0))
        cap = int(self.lab["analyst_capacity_per_day"])
        used = 0
        hour = np.mod(su["t"], 24.0)
        done = Table()
        for blk in range(BLOCKS):
            idx = np.flatnonzero((hour >= blk * HOURS) & (hour < (blk + 1) * HOURS))
            b = su.take(idx)
            ctx = SignupContext(self._hist(day, done), day * 24.0 + blk * HOURS, self.priv, self.g)
            t0 = time.perf_counter()
            X = ctx.featurize(b, self.d.graph)
            budget = max(0, (cap - used) // (BLOCKS - blk) - int(0.02 * b.n))
            act, p = self.decide_signups(b, X, budget)
            if b.n:
                self.latency_ms.append(1000 * (time.perf_counter() - t0) / b.n * 1000)
            reviewed = act == "review"
            over = np.flatnonzero(reviewed)[max(0, cap - used) :]
            act[over] = "allow"  # nobody to review it: the account opens
            reviewed = act == "review"
            used += int(reviewed.sum())
            self._resolve(b, act, p, day)
            if self.desk is not None:
                self.desk.record(b, np.nan_to_num(p, nan=0.5))
            for col in ("action", "score", "created", "review_day", "verdict", "cost"):
                su[col][idx] = b[col]
            if X_all.shape[1] == 0:
                X_all = np.zeros((n, X.shape[1]))
            X_all[idx] = X
            done = su.take(np.flatnonzero(hour < (blk + 1) * HOURS))
        poison = su["abuse"] & su["created"] & su["poison"]
        su["feedback_day"][poison] = day + su["sleep"][poison] + 1
        self.su.append(su)
        self.sx.append(X_all)
        self._logins(day)
        self._end_of_day(day, dcfg)

    def _resolve(self, b: Table, act: np.ndarray, p: np.ndarray, day: int) -> None:
        from ..respond.policy import abandon

        n = b.n
        acc = float(self.lab["analyst_accuracy"])
        reviewed = act == "review"
        truth = b["abuse"]
        verdict = np.where(b["u2"] < acc, truth, ~truth).astype(np.int8)
        lose = np.zeros(n)
        for a in np.unique(act):
            m = act == a
            lose[m] = abandon(str(a), b["net"][m])
        legit_ok = (b["u1"] >= lose) & ~(reviewed & (verdict == 1))
        pas = np.ones(n)
        cost = np.zeros(n)
        for cid in np.unique(b["campaign"][truth]):
            m = truth & (b["campaign"] == cid)
            c = self.campaigns[int(cid)]
            pr, ex = atk.pass_and_cost(c.tactic, act[m], c.kind)
            pas[m], cost[m] = pr, ex + c.tactic.base_cost()
        pas[reviewed] = 1.0  # a review stops an attacker only through the analyst's verdict
        abuse_ok = (b["u1"] < pas) & ~(reviewed & (verdict == 1)) & (act != "block")
        b["created"] = np.where(truth, abuse_ok, legit_ok)
        b["action"], b["score"], b["cost"] = act, p, cost
        b["review_day"] = np.where(reviewed, day, NEVER)
        b["verdict"] = np.where(reviewed, verdict, -1).astype(np.int8)

    def _logins(self, day: int) -> None:
        live = [c for c in self.campaigns if c.active(day) and c.kind == "takeover"]
        li = Table.concat([legit_logins(self.seed, self.split, day), *[atk.logins(self.seed, self.split, c, day, c.attempts()) for c in live]])
        li = li.take(np.argsort(li["t"], kind="stable"))
        li = _with_draws(li, self.seed, self.split, day, "li", day * 10**7)
        n = li.n
        for col, v in (("action", np.full(n, "", dtype=object)), ("failed", np.zeros(n, bool)), ("succeeded", np.zeros(n, bool)), ("takeover", np.zeros(n, bool)),
                       ("no_such_account", ~li["account_exists"]), ("reported_day", np.full(n, NEVER)), ("lost", np.zeros(n, bool)), ("cost", np.zeros(n))):  # fmt: skip
            li[col] = v
        X_all = np.zeros((n, 0))
        hour = np.mod(li["t"], 24.0)
        abandon = float(config.defence()["login"]["legit_step_up_abandon"])
        for blk in range(BLOCKS):
            idx = np.flatnonzero((hour >= blk * HOURS) & (hour < (blk + 1) * HOURS))
            b = li.take(idx)
            ctx = LoginContext(self._login_hist(day, li.take(np.flatnonzero(hour < blk * HOURS))), self.priv, self.g)
            X = ctx.featurize(b)
            act, _ = self.decide_logins(b, X)
            atk_pass = np.where(act == "allow", 1.0, np.where(act == "step_up", b["mailbox"].astype(float), 0.0))
            legit_pass = np.where(act == "allow", True, np.where(act == "step_up", b["u1"] >= abandon, False))
            passed = np.where(b["abuse"], b["u1"] < atk_pass, legit_pass)
            ok = passed & b["account_exists"] & b["pw_valid"]
            cost = np.zeros(b.n)
            for cid in np.unique(b["campaign"][b["abuse"]]):
                m = b["abuse"] & (b["campaign"] == cid)
                cost[m] = self.campaigns[int(cid)].tactic.base_cost()
            for col, v in (("action", act), ("failed", ~ok), ("succeeded", ok), ("takeover", ok & b["abuse"]), ("lost", ~passed & ~b["abuse"]), ("cost", cost)):
                li[col][idx] = v
            li["reported_day"][idx] = np.where(ok & b["abuse"] & (b["u2"] < 0.7), day + 3, NEVER)
            if X_all.shape[1] == 0:
                X_all = np.zeros((n, X.shape[1]))
            X_all[idx] = X
        self.li.append(li)
        self.lx.append(X_all)

    def _end_of_day(self, day: int, dcfg: dict[str, Any]) -> None:
        # spam from accounts attackers opened, until the content filter or a takedown stops them
        spam_per = float(config.world()["spam"]["messages_per_active_account_per_day"])
        catch = float(config.world()["spam"]["downstream_catch_per_day"])
        spam = 0.0
        for d0 in range(max(0, day - 30), day + 1):
            s = self.su[d0]
            act = s["abuse"] & s["created"] & (s["catch_day"] == NEVER) & (s["takedown_day"] > day) & (d0 + s["sleep"] <= day)
            if not act.any():
                continue
            if self.d.ramp:
                r = config.defence()["sending_ramp"]
                young = day - d0 < int(r["new_account_days"])
                spam += (float(r["messages_per_day"]) if young else spam_per) * float(act.sum())
            else:
                spam += spam_per * float(act.sum())
            u = rng(self.seed, self.split, "catch", d0, day).random(s.n)
            rate = np.where(s["poison"], catch * 0.4, catch)
            s["catch_day"][act & (u < rate)] = day
        # end-of-day view of the graph: takedowns, agent rules, attacker probes tomorrow
        ctx = SignupContext(self._hist(day + 1), (day + 1) * 24.0, self.priv, self.g)
        self.ctx_eod = ctx
        h = ctx.hist
        if self.d.takedown and h.n and day >= self.burn:
            gcfg = dcfg["graph"]
            share = ctx.lab_abuse / np.maximum(ctx.lab_n, 1)
            bad = (ctx.size >= int(gcfg["min_component_takedown"])) & (ctx.lab_n >= 2) & (share >= float(gcfg["takedown_abuse_share"]))
            self._takedown(day, h, bad[ctx.comp])
            self.takedowns["clusters"] += int(bad.sum())
        if self.desk is not None and h.n and day >= self.burn and self.scorer.ready:
            self._agent(day, ctx)
        self._retrain(day)
        self._record(day, spam)

    def _takedown(self, day: int, h: Table, member: np.ndarray) -> None:
        """Suspend every open account in a cluster that is mostly confirmed abuse."""
        lo = max(0, day + 1 - self.window)
        off = 0
        for d0 in range(lo, day + 1):
            s = self.su[d0]
            m = member[off : off + s.n] & s["created"] & (s["takedown_day"] == NEVER) & (s["catch_day"] == NEVER)
            s["takedown_day"][m] = day
            self.takedowns["accounts"] += int(m.sum())
            self.takedowns["legit"] += int((m & ~s["abuse"]).sum())
            off += s.n

    def _agent(self, day: int, ctx: SignupContext) -> None:
        assert self.desk is not None
        h = ctx.hist
        k = len(ctx.size)
        score = np.nan_to_num(h["score"], nan=0.5)
        mean = np.bincount(ctx.comp, weights=score, minlength=k) / np.maximum(ctx.size, 1)
        cand = np.flatnonzero((ctx.size >= 5) & (ctx.new24 >= 3) & (mean > 0.5))
        cand = cand[np.argsort(-(mean[cand] * ctx.size[cand]))][:10]
        quiet = set(ctx.quiet_prefixes.tolist())

        def summary(c: int) -> Cluster:
            m = ctx.comp == c
            prefs = sorted(set(h["prefix"][m].tolist()))
            return Cluster(int(c), int(ctx.size[c]), int(ctx.new24[c]), float(mean[c]), sorted(set(h["dhash"][m].tolist())), prefs, [p for p in prefs if p in quiet],
                           {"devices": int(ctx.devices[c]), "labelled_abuse": int(ctx.lab_abuse[c]), "labelled": int(ctx.lab_n[c])})  # fmt: skip

        others_ids = np.flatnonzero((ctx.size >= 2) & (mean < 0.3))[:20]
        recent = Table.concat(self.su[max(0, day - int(config.defence()["agent"]["gate"]["backtest_days"]) + 1) : day + 1])
        busy = set(np.unique(h["prefix"]).tolist()) - quiet
        self.desk.end_of_day(day, [summary(int(c)) for c in cand], [summary(int(c)) for c in others_ids], recent, signup_labels(recent, day + 1, True), np.nan_to_num(recent["score"], nan=0.5), busy)

    def _retrain(self, day: int) -> None:
        if not self.d.model or day + 1 < self.burn:
            return
        m = config.defence()["model"]
        due = not self.scorer.ready or (self.d.retrain and day - self.scorer.trained_day >= int(m["retrain_every_days"]))
        drift = False
        if self.scorer.ready and self.d.retrain and not due:
            drift = self.scorer.psi(np.nan_to_num(self.su[day]["score"], nan=0.5)) > float(m["drift_psi_retrain"])
        if not (due or drift):
            return
        lo = max(0, day + 1 - 2 * self.window)
        h = Table.concat(self.su[lo : day + 1])
        X = np.vstack([x for x in self.sx[lo : day + 1]])
        y = signup_labels(h, day + 1, self.d.trusted)
        ok = y >= 0
        if self.scorer.fit(X[ok], y[ok], day):
            self.retrains["drift" if drift else "scheduled"] += 1
        lh = Table.concat(self.li[lo : day + 1])
        LX = np.vstack(self.lx[lo : day + 1])
        ly = login_labels(lh, day + 1)
        self.lscorer.fit(LX[ly >= 0], ly[ly >= 0], day)

    def _record(self, day: int, spam: float) -> None:
        s, li = self.su[day], self.li[day]
        legit = ~s["abuse"]
        priv = legit & privacy_user(s["net"])
        challenged = ~np.isin(s["action"], ["allow", "pow_low"])
        if self.d.ramp:  # real new accounts that run into the sending limit once
            challenged = challenged | (s["created"] & (s["u3"] > 1 - float(config.defence()["sending_ramp"]["legit_hit_share"])))
        row = {
            "day": day,
            "legit": int(legit.sum()),
            "legit_lost": int((legit & ~s["created"]).sum()),
            "legit_challenged": int((legit & challenged).sum()),
            "privacy_legit": int(priv.sum()),
            "privacy_lost": int((priv & ~s["created"]).sum()),
            "abuse_attempts": int(s["abuse"].sum()),
            "abuse_created": int((s["abuse"] & s["created"]).sum()),
            "spam": spam,
            "reviews": int((s["action"] == "review").sum()),
            "attacker_spend": float(s["cost"].sum() + li["cost"].sum()),
            "logins": int((~li["abuse"]).sum()),
            "login_challenged": int((~li["abuse"] & (li["action"] != "allow")).sum()),
            "login_lost": int(li["lost"].sum()),
            "takeover_attempts": int(li["abuse"].sum()),
            "takeovers": int(li["takeover"].sum()),
        }
        self.daily.append(row)
        for c in self.campaigns:
            if c.active(day):
                m = s["campaign"] == c.cid if c.kind == "bulk_signup" else li["campaign"] == c.cid
                won = int((s["created"] & m).sum()) if c.kind == "bulk_signup" else int((li["takeover"] & m).sum())
                spend = float(s["cost"][m].sum()) if c.kind == "bulk_signup" else float(li["cost"][m].sum())
                self.tactics.append({"day": day, "campaign": c.cid, "kind": c.kind, "tactic": c.tactic.label(), "attempts": int(m.sum()), "won": won, "spend": round(spend, 2), "paused": c.paused})

    def run(self) -> dict[str, Any]:
        for day in range(self.days):
            self.run_day(day)
        return self.summary()

    def summary(self) -> dict[str, Any]:
        rows = [r for r in self.daily if r["day"] >= self.burn]
        tot = {k: float(sum(r[k] for r in rows)) for k in rows[0] if k != "day"}
        harm = config.defence()
        legit_takedown = self.takedowns["legit"]
        out: dict[str, Any] = {
            "totals": tot,
            "legit_loss_share": (tot["legit_lost"] + legit_takedown) / max(tot["legit"], 1),
            "privacy_loss_share": tot["privacy_lost"] / max(tot["privacy_legit"], 1),
            "legit_challenge_share": tot["legit_challenged"] / max(tot["legit"], 1),
            "abuse_created_share": tot["abuse_created"] / max(tot["abuse_attempts"], 1),
            "spam_per_1k_legit": 1000 * tot["spam"] / max(tot["legit"], 1),
            "eur_per_abusive_account": tot["attacker_spend"] / max(tot["abuse_created"] + tot["takeovers"], 1),
            "analyst_minutes": tot["reviews"] * float(self.lab["analyst_minutes_per_review"]),
            "login_challenge_share": tot["login_challenged"] / max(tot["logins"], 1),
            "takedowns": dict(self.takedowns),
            "retrains": dict(self.retrains),
            "latency_us_per_signup_p50": float(np.median(self.latency_ms)) if self.latency_ms else 0.0,
            "daily": self.daily,
            "tactics": self.tactics,
            "harm_eur": tot["spam"] * float(harm["damage"]["spam_message"]) + tot["takeovers"] * float(harm["damage"]["takeover"]),
            "friction_eur": (tot["legit_lost"] + legit_takedown) * float(harm["friction_cost"]["lost_signup"]) + tot["legit_challenged"] * float(harm["friction_cost"]["challenge"]),
        }
        if self.desk is not None:
            rules = self.desk.rules
            out["agent"] = {
                "proposed": len(rules),
                "rejected": sum(r.state == "rejected" for r in rules),
                "rolled_back": sum(r.state == "rolled_back" for r in rules),
                "live": sum(r.state == "live" for r in rules),
                "legit_blocked": sum(r.legit_blocked for r in rules),
                "hits": sum(r.live_hits + r.canary_hits for r in rules),
                "by_kind": {k: sum(1 for r in rules if r.source.endswith(k)) for k in ("precise", "overbroad", "wrong cluster")},
                "rejected_by_kind": {k: sum(1 for r in rules if r.source.endswith(k) and r.state in ("rejected", "rolled_back")) for k in ("precise", "overbroad", "wrong cluster")},
                "examples": [{"source": r.source, "state": r.state, "reason": r.reason, "hits": r.live_hits + r.canary_hits, "legit_blocked": r.legit_blocked} for r in rules[:40]],
            }
        return out

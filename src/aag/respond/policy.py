"""Turning a probability into an action. The platform picks the action with the lowest expected cost:
harm if an attacker gets through, against friction for a real user, which costs more for VPN and Tor users."""

from __future__ import annotations

import numpy as np

from .. import config
from ..world.population import TOR, VPN

SIGNUP_ACTIONS = ["allow", "pow_low", "pow_high", "captcha", "step_up", "review", "block"]
LOGIN_ACTIONS = ["allow", "step_up", "block"]
# what the defence assumes an attacker gets through (attackers with CAPTCHA farms and SMS numbers exist)
ASSUMED_PASS = {"allow": 1.0, "pow_low": 1.0, "pow_high": 1.0, "captcha": 0.85, "step_up": 0.5, "review": 0.05, "block": 0.0}


def abandon(action: str, net: np.ndarray) -> np.ndarray:
    v = config.defence()["legit_abandon"][action]
    if isinstance(v, dict):
        out = np.full(len(net), float(v["default"]))
        out[net == VPN] = float(v["vpn"])
        out[net == TOR] = float(v["tor"])
        return out
    return np.full(len(net), float(v))


def privacy_user(net: np.ndarray) -> np.ndarray:
    return (net == VPN) | (net == TOR)


def friction(action: str, net: np.ndarray) -> np.ndarray:
    f = config.defence()["friction_cost"]
    mult = np.where(privacy_user(net), float(f["privacy_user_multiplier"]), 1.0)
    challenge = 0.0 if action in ("allow", "pow_low") else float(f["challenge"])
    return abandon(action, net) * float(f["lost_signup"]) * mult + challenge


def threshold_signups(p: np.ndarray) -> np.ndarray:
    a = np.full(len(p), "pow_low", dtype=object)
    a[p > 0.4] = "pow_high"
    a[p > 0.7] = "captcha"
    a[p > 0.9] = "block"
    return a


def cost_signups(p: np.ndarray, net: np.ndarray, review_budget: int, evidence: np.ndarray | None = None) -> tuple[np.ndarray, np.ndarray]:
    """Returns actions and each row's expected cost. Review goes to the rows where it saves the most.
    Privacy guard: a VPN/Tor user is blocked or phone-verified only with evidence beyond the score."""
    harm = float(config.defence()["damage"]["bulk_signup"])
    names = [a for a in SIGNUP_ACTIONS if a != "review"]
    costs = np.stack([p * harm * ASSUMED_PASS[a] + (1 - p) * friction(a, net) for a in names], axis=1)
    guarded = privacy_user(net) & ~(evidence if evidence is not None else np.zeros(len(p), bool))
    for a in ("block", "step_up"):
        costs[guarded, names.index(a)] = np.inf
    best = costs.argmin(axis=1)
    act = np.array(names, dtype=object)[best]
    best_cost = costs[np.arange(len(p)), best]
    if review_budget > 0 and len(p):
        rc = p * harm * ASSUMED_PASS["review"] + (1 - p) * friction("review", net)
        rc[guarded] = np.inf
        gain = best_cost - rc
        top = np.argsort(-gain)[:review_budget]
        top = top[gain[top] > 0]
        act[top] = "review"
        best_cost[top] = rc[top]
    return act, best_cost


def threshold_logins(p: np.ndarray) -> np.ndarray:
    a = np.full(len(p), "allow", dtype=object)
    a[p > 0.5] = "step_up"
    a[p > 0.95] = "block"
    return a


def cost_logins(p: np.ndarray, net: np.ndarray) -> np.ndarray:
    d = config.defence()
    harm = float(d["damage"]["takeover"]) * 0.03  # the share of stuffed credentials that work
    f = d["friction_cost"]
    mult = np.where(privacy_user(net), float(f["privacy_user_multiplier"]), 1.0)
    allow = p * harm
    step = p * harm * 0.05 + (1 - p) * (float(d["login"]["legit_step_up_abandon"]) * float(f["lost_signup"]) * mult + float(f["challenge"]))
    block = (1 - p) * float(d["login"]["legit_block_ticket_cost"]) * mult
    return np.array(LOGIN_ACTIONS, dtype=object)[np.stack([allow, step, block], 1).argmin(1)]

import numpy as np

from aag.world import attackers as atk
from aag.world.population import TOR, VPN, legit_logins, legit_signups


def test_same_seed_same_traffic() -> None:
    a, b = legit_signups(5, "dev", 2), legit_signups(5, "dev", 2)
    assert np.array_equal(a["prefix"], b["prefix"]) and np.array_equal(a["t"], b["t"])
    assert not np.array_equal(a["prefix"][:50], legit_signups(5, "heldout", 2)["prefix"][:50])
    assert legit_logins(5, "dev", 2).n > 0


def test_real_users_include_privacy_users() -> None:
    s = legit_signups(5, "dev", 0)
    share = np.isin(s["net"], [VPN, TOR]).mean()
    assert 0.1 < share < 0.35
    assert (s["net"][s["restricted"]] >= VPN).all()


def test_tactics_change_one_thing_and_cost_money() -> None:
    t = atk.Tactic(infra="datacenter", fp_reuse=40)
    muts = t.mutations("bulk_signup")
    assert all(sum(getattr(m, f) != getattr(t, f) for f in ("infra", "fp_reuse", "names", "timing", "browser", "pacing", "solver", "sms")) == 1 for m in muts)
    mimic = atk.Tactic(infra="residential_proxy", fp_reuse=1, names="mimic", timing="human", browser="antidetect")
    assert mimic.base_cost() > 10 * t.base_cost()


def test_attacker_signups_follow_their_tactic() -> None:
    c = atk.schedule(1, "dev", 9)[0]
    s = atk.signups(1, "dev", c, 0, 200, atk.Tactic(infra="tor", fp_reuse=40))
    assert (s["net"] == TOR).all() and s["abuse"].all()
    assert len(np.unique(s["device"])) <= 6
    h = atk.signups(1, "dev", c, 0, 200, atk.Tactic(infra="vpn", fp_reuse=1, names="mimic", timing="human"))
    assert len(np.unique(h["device"])) == 200 and np.median(h["fill_s"]) > 20


def test_actions_cost_attackers_and_stop_them() -> None:
    t = atk.Tactic(infra="tor", fp_reuse=1, solver=True)
    p, c = atk.pass_and_cost(t, np.array(["allow", "captcha", "step_up", "block"], dtype=object), "bulk_signup")
    assert p.tolist() == [1.0, 0.85, 0.0, 0.0] and c[1] > 0

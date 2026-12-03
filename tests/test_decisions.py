import numpy as np

from aag.detect.labels import NEVER, signup_labels
from aag.respond.policy import cost_signups
from aag.world.population import RES, TOR, VPN
from aag.world.table import Table


def _h() -> Table:
    n = 4
    return Table(
        day=np.zeros(n, int), created=np.array([True, True, True, True]), review_day=np.full(n, NEVER), verdict=np.full(n, -1, np.int8),
        catch_day=np.array([NEVER, NEVER, NEVER, 0]), takedown_day=np.array([NEVER, 0, NEVER, NEVER]), feedback_day=np.array([NEVER, NEVER, 1, 1]),
    )  # fmt: skip


def test_trusted_labels_ignore_feedback_and_own_takedowns() -> None:
    lab = signup_labels(_h(), 20, trusted=True)
    assert lab.tolist() == [0, -1, 0, 1]


def test_naive_labels_take_feedback_over_the_filter() -> None:
    lab = signup_labels(_h(), 20, trusted=False)
    assert lab.tolist() == [0, 1, 0, 0]  # row 3 was caught by the filter but its owner said "not spam"


def test_privacy_guard_never_blocks_vpn_or_tor_on_a_score_alone() -> None:
    p = np.array([0.999, 0.999, 0.999, 0.999])
    net = np.array([TOR, VPN, RES, TOR])
    act, _ = cost_signups(p, net, review_budget=0, evidence=np.array([False, False, False, True]))
    assert act[0] not in ("block", "step_up") and act[1] not in ("block", "step_up")
    assert act[2] == "block" and act[3] == "block"


def test_low_scores_are_let_through() -> None:
    act, _ = cost_signups(np.array([0.01, 0.02]), np.array([RES, TOR]), 0)
    assert set(act) <= {"allow", "pow_low"}

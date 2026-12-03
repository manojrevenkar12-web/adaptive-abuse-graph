import json
from types import SimpleNamespace

import numpy as np

from aag.respond.agent import Cluster, LLMPlanner, RuleDesk
from aag.world.table import Table


class Fixed:
    def __init__(self, rules):
        self.rules = rules

    def propose(self, clusters, others, day):
        return [(clusters[0], *r) for r in self.rules] if clusters else []


def _cluster() -> Cluster:
    return Cluster(1, 30, 30, 0.9, [11, 12], [500, 501, 900], [500, 501], {})


def _recent(n_bad: int = 30, n_good: int = 200) -> tuple[Table, np.ndarray, np.ndarray]:
    dh = np.concatenate([np.full(n_bad, 11), np.arange(1000, 1000 + n_good)])
    pre = np.concatenate([np.full(n_bad, 500), np.full(n_good, 900)])
    t = Table(dhash=dh, prefix=pre, eid=np.arange(n_bad + n_good), abuse=np.r_[np.ones(n_bad, bool), np.zeros(n_good, bool)])
    labels = np.r_[np.ones(n_bad, np.int8), np.zeros(n_good, np.int8)]
    scores = np.r_[np.full(n_bad, 0.95), np.full(n_good, 0.05)]
    return t, labels, scores


E: frozenset[int] = frozenset()


def test_precise_rule_passes_backtest_then_canary_then_live() -> None:
    desk = RuleDesk(Fixed([(frozenset({11}), frozenset({500}), E, "precise")]), gated=True)
    t, lab, sc = _recent()
    desk.end_of_day(5, [_cluster()], [], t, lab, sc, busy={900})
    assert desk.rules[0].state == "canary"
    desk.end_of_day(6, [], [], t, lab, sc, busy={900})
    assert desk.rules[0].state == "live"


def test_rule_on_shared_prefixes_is_rejected() -> None:
    desk = RuleDesk(Fixed([(E, frozenset({500, 900}), frozenset({900 // 256}), "overbroad")]), gated=True)
    t, lab, sc = _recent()
    desk.end_of_day(5, [_cluster()], [], t, lab, sc, busy={900})
    assert desk.rules[0].state == "rejected" and "shared" in desk.rules[0].reason


def test_rule_that_hits_real_users_fails_the_backtest() -> None:
    desk = RuleDesk(Fixed([(frozenset({11}), frozenset({900}), E, "wrong cluster")]), gated=True)
    t, lab, sc = _recent()
    desk.end_of_day(5, [_cluster()], [], t, lab, sc, busy=set())
    assert desk.rules[0].state == "rejected" and "look like real users" in desk.rules[0].reason


def test_canary_that_hits_real_looking_users_is_rolled_back() -> None:
    desk = RuleDesk(Fixed([(frozenset({11}), frozenset({500}), E, "precise")]), gated=True)
    t, lab, sc = _recent()
    desk.end_of_day(5, [_cluster()], [], t, lab, sc, busy=set())
    r = desk.rules[0]
    r.canary_legit_like = 10
    desk.end_of_day(6, [], [], t, lab, sc, busy=set())
    assert r.state == "rolled_back"


def test_ungated_desk_ships_everything() -> None:
    desk = RuleDesk(Fixed([(E, frozenset({900}), E, "overbroad")]), gated=False)
    t, lab, sc = _recent()
    desk.end_of_day(5, [_cluster()], [], t, lab, sc, busy={900})
    assert desk.rules[0].state == "live"
    assert desk.apply(t).sum() == 200


def test_llm_planner_reads_the_model_answer() -> None:
    answer = {"rules": [{"cluster": 1, "devices": [11], "prefixes": [500], "ranges": []}]}
    client = SimpleNamespace(messages=SimpleNamespace(create=lambda **kw: SimpleNamespace(content=[SimpleNamespace(text="Here: " + json.dumps(answer))])))
    out = LLMPlanner(client).propose([_cluster()], [], 3)
    assert out[0][1] == frozenset({11}) and out[0][2] == frozenset({500})
    bad = SimpleNamespace(messages=SimpleNamespace(create=lambda **kw: SimpleNamespace(content=[SimpleNamespace(text="no json")])))
    assert LLMPlanner(bad).propose([_cluster()], [], 3) == []

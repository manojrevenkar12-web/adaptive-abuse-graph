import json

import pytest

from aag import config
from aag.lab import report, study
from aag.lab.season import DESIGNS, Season


@pytest.fixture(scope="module")
def runs() -> dict:
    return {d: Season(3, "dev", DESIGNS[d]).run() for d in ("rules", "platform", "platform_no_gate")}


def test_every_design_sees_the_same_real_users(runs) -> None:
    a, b = runs["rules"]["totals"], runs["platform"]["totals"]
    assert a["legit"] == b["legit"] and a["logins"] == b["logins"]


def test_season_produces_metrics_and_agent_log(runs) -> None:
    p = runs["platform"]
    assert 0 <= p["legit_loss_share"] <= 1 and p["totals"]["abuse_attempts"] > 0
    assert "agent" in p and p["retrains"]["scheduled"] + p["retrains"]["drift"] >= 1
    assert all(r["state"] in ("rejected", "canary", "live", "rolled_back") for r in p["agent"]["examples"])


def test_seasons_are_reproducible() -> None:
    a = Season(4, "dev", DESIGNS["graph"]).run()["totals"]
    b = Season(4, "dev", DESIGNS["graph"]).run()["totals"]
    assert a == b


def test_heldout_refuses_to_run_twice(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(config, "REPORTS", tmp_path)
    (tmp_path / study.LOCK).write_text(json.dumps({"ran": "2026-12-03"}))
    with pytest.raises(study.HeldOutLocked):
        study.run_heldout_once(1)


def test_report_without_results(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(config, "REPORTS", tmp_path)
    assert "aag run dev" in report.markdown()

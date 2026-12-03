"""Seeds x designs, pooled; the gates; the privacy sweep; the held-out split, run once behind a lock."""

from __future__ import annotations

import json
import multiprocessing as mp
import os
import platform
from datetime import UTC, datetime
from typing import Any

import numpy as np

from .. import config
from ..privacy.minimise import Privacy
from .season import DESIGNS, Season

LOCK = "heldout.lock"
KEEP = ("totals", "legit_loss_share", "privacy_loss_share", "legit_challenge_share", "abuse_created_share", "spam_per_1k_legit", "eur_per_abusive_account",
        "analyst_minutes", "login_challenge_share", "takedowns", "retrains", "latency_us_per_signup_p50", "harm_eur", "friction_eur", "agent", "daily")  # fmt: skip


class HeldOutLocked(RuntimeError):
    pass


def _one(job: tuple[int, str, str, int | None, float | None, bool]) -> tuple[tuple[int, str, str], dict[str, Any]]:
    seed, split, design, salt, eps, tactics = job
    priv = Privacy(salt, eps) if salt is not None else None
    r = Season(seed, split, DESIGNS[design], priv).run()
    out = {k: r[k] for k in KEEP if k in r}
    if tactics:
        out["tactics"] = r["tactics"]
    tag = f"salt={salt},eps={eps}" if salt is not None else "deployed"
    return (seed, design, tag), out


def _run(jobs: list[tuple[int, str, str, int | None, float | None, bool]], workers: int) -> dict[tuple[int, str, str], dict[str, Any]]:
    if workers <= 1:
        return dict(_one(j) for j in jobs)
    os.environ["OMP_NUM_THREADS"] = "1"  # one thread per worker: OpenMP spinning across processes slows everything down
    with mp.get_context("spawn").Pool(workers) as pool:  # spawn: forking after BLAS/OpenMP threads start can hang
        return dict(pool.map(_one, jobs, chunksize=1))


def _pool(results: list[dict[str, Any]]) -> dict[str, Any]:
    t: dict[str, float] = {}
    for r in results:
        for k, v in r["totals"].items():
            t[k] = t.get(k, 0.0) + v
    td = sum(r["takedowns"]["legit"] for r in results)
    out: dict[str, Any] = {
        "totals": t,
        "legit_loss_share": (t["legit_lost"] + td) / max(t["legit"], 1),
        "privacy_loss_share": t["privacy_lost"] / max(t["privacy_legit"], 1),
        "legit_challenge_share": t["legit_challenged"] / max(t["legit"], 1),
        "abuse_created_share": t["abuse_created"] / max(t["abuse_attempts"], 1),
        "spam_millions": t["spam"] / 1e6,
        "eur_per_abusive_account": t["attacker_spend"] / max(t["abuse_created"] + t["takeovers"], 1),
        "analyst_hours": sum(r["analyst_minutes"] for r in results) / 60,
        "login_challenge_share": t["login_challenged"] / max(t["logins"], 1),
        "takedown_legit": td,
        "takedown_accounts": sum(r["takedowns"]["accounts"] for r in results),
        "harm_eur": sum(r["harm_eur"] for r in results),
        "friction_eur": sum(r["friction_eur"] for r in results),
        "latency_us_per_signup_p50": float(np.median([r["latency_us_per_signup_p50"] for r in results])),
        "retrains": {k: sum(r["retrains"][k] for r in results) for k in ("scheduled", "drift")},
    }
    if all("agent" in r for r in results):
        a = [r["agent"] for r in results]
        out["agent"] = {k: sum(x[k] for x in a) for k in ("proposed", "rejected", "rolled_back", "live", "legit_blocked", "hits")}
        out["agent"]["by_kind"] = {k: sum(x["by_kind"][k] for x in a) for k in a[0]["by_kind"]}
        out["agent"]["stopped_by_kind"] = {k: sum(x["rejected_by_kind"][k] for x in a) for k in a[0]["rejected_by_kind"]}
        out["agent"]["examples"] = a[0]["examples"][:12]
    return out


def _paired_ci(per: dict[str, list[dict[str, Any]]], design: str, metric: str, samples: int, seed: int = 0) -> tuple[float, float, float]:
    """Relative change of a daily total against the status quo, with a bootstrap over (seed, day) pairs."""
    a = np.array([[d[metric] for d in r["daily"] if d["day"] >= int(config.world()["burn_in_days"])] for r in per[design]], dtype=float).ravel()
    b = np.array([[d[metric] for d in r["daily"] if d["day"] >= int(config.world()["burn_in_days"])] for r in per["rules"]], dtype=float).ravel()
    g = np.random.default_rng(seed)
    idx = g.integers(0, len(a), (samples, len(a)))
    rel = 1 - a[idx].sum(1) / np.maximum(b[idx].sum(1), 1e-9)
    return float(1 - a.sum() / max(b.sum(), 1e-9)), float(np.quantile(rel, 0.025)), float(np.quantile(rel, 0.975))


def gates(pooled: dict[str, Any], per: dict[str, list[dict[str, Any]]]) -> dict[str, Any]:
    g = config.lab()["gates"]
    n = int(config.lab()["bootstrap"]["samples"])
    p, r = pooled["platform"], pooled["rules"]
    spam = _paired_ci(per, "platform", "spam", n)
    ato = _paired_ci(per, "platform", "takeovers", n)
    rows = [
        {"gate": "Spam delivered vs status quo", "value": spam[0], "ci": spam[1:], "limit": f"≥ {g['spam_reduction_vs_rules']:.0%} less", "pass": spam[0] >= float(g["spam_reduction_vs_rules"])},
        {
            "gate": "Account takeovers vs status quo",
            "value": ato[0],
            "ci": ato[1:],
            "limit": f"≥ {g['takeovers_reduction_vs_rules']:.0%} fewer",
            "pass": ato[0] >= float(g["takeovers_reduction_vs_rules"]),
        },
        {"gate": "Real signups lost", "value": p["legit_loss_share"], "limit": f"≤ {g['legit_loss_max']:.0%}", "pass": p["legit_loss_share"] <= float(g["legit_loss_max"])},
        {
            "gate": "Real VPN and Tor signups lost",
            "value": p["privacy_loss_share"],
            "limit": f"≤ {g['privacy_user_loss_max']:.0%}",
            "pass": p["privacy_loss_share"] <= float(g["privacy_user_loss_max"]),
        },
    ]
    return {"rows": rows, "pass": all(x["pass"] for x in rows), "status_quo_privacy_loss": r["privacy_loss_share"]}


def machine() -> dict[str, Any]:
    cpu = platform.processor() or platform.machine()
    try:
        with open("/proc/cpuinfo", encoding="utf-8") as f:
            for line in f:
                if line.startswith("model name"):
                    cpu = line.split(":", 1)[1].strip()
                    break
    except OSError:
        pass
    return {"cpu": cpu, "python": platform.python_version()}


def run_split(split: str, workers: int = 2, sweep: bool = True) -> dict[str, Any]:
    seeds = config.seeds()[split]
    jobs: list[tuple[int, str, str, int | None, float | None, bool]] = [(s, split, d, None, None, s == seeds[0]) for s in seeds for d in DESIGNS]
    pcfg = config.privacy()
    base = Privacy.deployed()
    sweep_jobs: list[tuple[int, str, str, int | None, float | None, bool]] = []
    if sweep and split == "dev":
        for salt in pcfg["sweep"]["device_salt_days"]:
            if salt != base.device_salt_days:
                sweep_jobs.append((seeds[0], split, "platform", int(salt), base.dp_epsilon, False))
        for eps in pcfg["sweep"]["dp_epsilon_per_count"]:
            if eps != base.dp_epsilon:
                sweep_jobs.append((seeds[0], split, "platform", base.device_salt_days, None if eps is None else float(eps), False))
    res = _run(jobs + sweep_jobs, workers)
    per = {d: [res[(s, d, "deployed")] for s in seeds] for d in DESIGNS}
    pooled = {d: _pool(rs) for d, rs in per.items()}
    privacy_rows = []
    if sweep_jobs:
        deployed = res[(seeds[0], "platform", "deployed")]
        cands = [(base.device_salt_days, base.dp_epsilon, deployed)] + [(j[3], j[4], res[(seeds[0], "platform", f"salt={j[3]},eps={j[4]}")]) for j in sweep_jobs]
        for salt, eps, r in cands:
            t = r["totals"]
            privacy_rows.append({"device_salt_days": salt, "dp_epsilon": eps, "deployed": salt == base.device_salt_days and eps == base.dp_epsilon,
                                 "abuse_created": t["abuse_created"], "legit_loss_share": r["legit_loss_share"], "privacy_loss_share": r["privacy_loss_share"]})  # fmt: skip
        privacy_rows.sort(key=lambda x: (x["device_salt_days"], -(x["dp_epsilon"] or 1e9)))
    first = {d: res[(seeds[0], d, "deployed")] for d in DESIGNS}
    return {
        "split": split,
        "seeds": seeds,
        "machine": machine(),
        "designs": pooled,
        "gates": gates(pooled, per),
        "privacy_sweep": privacy_rows,
        "daily": {d: first[d]["daily"] for d in ("rules", "graph", "platform")},
        "tactics": {d: first[d].get("tactics", []) for d in ("rules", "model", "platform")},
    }


def write(split: str, res: dict[str, Any]) -> None:
    config.REPORTS.mkdir(exist_ok=True)
    (config.REPORTS / f"{split}.json").write_text(json.dumps(res, indent=1, default=float) + "\n", encoding="utf-8")


def run_heldout_once(workers: int = 2) -> dict[str, Any]:
    lock = config.REPORTS / LOCK
    if lock.exists():
        raise HeldOutLocked(f"the held-out split already ran ({lock.read_text(encoding='utf-8').strip()}); add new seeds for a new held-out run")
    res = run_split("heldout", workers, sweep=False)
    write("heldout", res)
    lock.write_text(json.dumps({"ran": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"), "seeds": res["seeds"]}) + "\n", encoding="utf-8")
    return res

"""Turns reports/*.json into REPORT.md, the README results block and the console's data file. Never hand-edit them."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .. import config

START, END = "<!-- results:start -->", "<!-- results:end -->"


def _load(split: str) -> dict[str, Any] | None:
    p = config.REPORTS / f"{split}.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None


def _pct(x: float, d: int = 1) -> str:
    return f"{100 * x:.{d}f}%"


def labels() -> dict[str, str]:
    return {d["name"]: d["label"] for d in config.lab()["designs"]}


def design_table(res: dict[str, Any]) -> list[str]:
    lab = labels()
    base = res["designs"]["rules"]
    out = [
        "| Design | Spam delivered | vs status quo | Account takeovers | Real signups lost | VPN/Tor signups lost | Real signups challenged | Analyst hours | Attacker € per abusive account |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for name, d in res["designs"].items():
        t = d["totals"]
        rel = "" if name == "rules" else f"{100 * (t['spam'] / max(base['totals']['spam'], 1) - 1):+.0f}%"
        bold = "**" if name == "platform" else ""
        out.append(
            f"| {bold}{lab.get(name, name)}{bold} | {t['spam'] / 1e6:.1f} M | {rel} | {t['takeovers']:.0f} | {_pct(d['legit_loss_share'])} | {_pct(d['privacy_loss_share'])} | "
            f"{_pct(d['legit_challenge_share'])} | {d['analyst_hours']:.0f} | {d['eur_per_abusive_account']:.3f} |"
        )
    return out


def gate_table(res: dict[str, Any]) -> list[str]:
    out = ["| Gate (platform) | Result | 95% CI | Limit | |", "|---|---:|---:|---|---|"]
    for r in res["gates"]["rows"]:
        ci = f"{_pct(r['ci'][0], 0)} to {_pct(r['ci'][1], 0)}" if "ci" in r else ""
        val = f"{_pct(r['value'], 0)} less" if "ci" in r else _pct(r["value"])
        out.append(f"| {r['gate']} | {val} | {ci} | {r['limit']} | {'pass' if r['pass'] else '**fail**'} |")
    return out


def agent_table(res: dict[str, Any]) -> list[str]:
    out = ["| Agent | Rules proposed | Stopped by code (gate or rollback) | Live | Real signups the rules blocked |", "|---|---:|---:|---:|---:|"]
    for name in ("platform", "platform_no_gate"):
        a = res["designs"][name].get("agent")
        if a:
            stopped = a["rejected"] + a["rolled_back"]
            kind = "Gated: backtest, shared-prefix check, canary" if name == "platform" else "Ungated: every proposal goes live"
            out.append(f"| {kind} | {a['proposed']} | {stopped} | {a['live']} | {a['legit_blocked']} |")
    a = res["designs"]["platform"].get("agent")
    if a:
        k = a["by_kind"]
        s = a["stopped_by_kind"]
        errs = f"{k['overbroad']} over-broad proposals ({s['overbroad']} stopped), {k['wrong cluster']} aimed at the wrong cluster ({s['wrong cluster']} stopped)"
        out += ["", f"Simulated planner, gated run: {errs}; {k['precise']} precise ({s['precise']} stopped for too little evidence)."]
    return out


def privacy_table(res: dict[str, Any]) -> list[str]:
    rows = res.get("privacy_sweep") or []
    if not rows:
        return []
    out = ["| Device salt rotates every | Noise on prefix counts (ε per count) | Abusive accounts opened | Real signups lost | VPN/Tor signups lost |", "|---:|---:|---:|---:|---:|"]
    for r in rows:
        eps = "none (exact)" if r["dp_epsilon"] is None else f"{r['dp_epsilon']:g}"
        mark = " (deployed)" if r["deployed"] else ""
        out.append(f"| {r['device_salt_days']} days{mark} | {eps} | {r['abuse_created']:,.0f} | {_pct(r['legit_loss_share'], 2)} | {_pct(r['privacy_loss_share'], 2)} |")
    return out


def tactics_table(res: dict[str, Any]) -> list[str]:
    tac = res.get("tactics") or {}
    out = ["| Campaign | Against the status quo, it ended on | Against the platform, it ended on |", "|---|---|---|"]
    if "rules" not in tac or "platform" not in tac:
        return []

    def last(rows: list[dict[str, Any]]) -> dict[int, dict[str, Any]]:
        d: dict[int, dict[str, Any]] = {}
        for r in rows:
            d[r["campaign"]] = r
        return d

    a, b = last(tac["rules"]), last(tac["platform"])
    for cid in sorted(a):
        ra, rb = a[cid], b.get(cid)
        if rb is None:
            continue
        fa = f"{ra['tactic']}{' (paused: not profitable)' if ra['paused'] else ''}"
        fb = f"{rb['tactic']}{' (paused: not profitable)' if rb['paused'] else ''}"
        out.append(f"| {cid} ({ra['kind'].replace('_', ' ')}) | {fa} | {fb} |")
    return out


def headline(res: dict[str, Any]) -> list[str]:
    p, r = res["designs"]["platform"], res["designs"]["rules"]
    g, nr = res["designs"]["graph"], res["designs"].get("platform_no_ramp")
    pt, rt = p["totals"], r["totals"]
    lines = [
        f"- Spam delivered: **{pt['spam'] / 1e6:.1f} M** against {rt['spam'] / 1e6:.1f} M under the status quo; account takeovers **{pt['takeovers']:.0f}** against {rt['takeovers']:.0f}.",
        f"- Real signups lost: **{_pct(p['legit_loss_share'])}** against {_pct(r['legit_loss_share'])}; "
        f"VPN and Tor signups lost: **{_pct(p['privacy_loss_share'])}** against {_pct(r['privacy_loss_share'])}.",
        f"- Model + graph without the cost policy and privacy guard lost {_pct(g['privacy_loss_share'])} of VPN/Tor signups.",
    ]
    if nr:
        lines.append(f"- Without the sending limit for new accounts, the same platform delivered {nr['totals']['spam'] / 1e6:.1f} M spam.")
    a = p.get("agent")
    u = res["designs"].get("platform_no_gate", {}).get("agent")
    if a and u:
        lines.append(f"- The rule agent: ungated, its rules blocked **{u['legit_blocked']:,}** real signups; gated, **{a['legit_blocked']:,}**.")
    return lines


def _section(res: dict[str, Any], title: str) -> list[str]:
    m = res["machine"]
    return [f"### {title}", "", f"Seeds {', '.join(map(str, res['seeds']))}; days after the burn-in only. Run on {m['cpu']}, Python {m['python']}.", "", *headline(res), "",
            *gate_table(res), "", *design_table(res), ""]  # fmt: skip


def markdown() -> str:
    dev, ho = _load("dev"), _load("heldout")
    if dev is None:
        return "No results yet: run `aag run dev`.\n"
    out = ["## Results (generated by `aag report`)", ""]
    out += _section(ho, "Held-out split: new seeds, attackers start human-like on residential proxies and VPN, accounts sleep 5 days, run once") if ho else ["The held-out split has not run yet.", ""]
    out += _section(dev, "Development split")
    out += ["### The rule agent: a model writes the rule, code decides", "", *agent_table(dev), ""]
    pt = privacy_table(dev)
    if pt:
        out += ["### Privacy against detection (platform, first development seed)", "", *pt, ""]
    tt = tactics_table(dev)
    if tt:
        out += ["### How attackers adapted (first development seed, each campaign's last tactic)", "", *tt, ""]
    p = dev["designs"]["platform"]
    out += ["### Operations", "", f"- Retraining: {p['retrains']['scheduled']} scheduled, {p['retrains']['drift']} triggered by score drift (PSI), across seeds.",
            f"- Scoring cost: {p['latency_us_per_signup_p50']:.0f} µs per signup (median per decision batch, features + model), Python on one core.",
            f"- Cluster takedowns suspended {p['takedown_accounts']:,} accounts, {p['takedown_legit']} of them real users.", ""]  # fmt: skip
    return "\n".join(out)


def write_all() -> list[Path]:
    md = markdown()
    rep = config.ROOT / "REPORT.md"
    rep.write_text("# Anti-abuse lab report\n\nGenerated by `aag report` from `reports/*.json`. Do not edit by hand.\n\n" + md, encoding="utf-8")
    written = [rep]
    readme = config.ROOT / "README.md"
    if readme.exists():
        s = readme.read_text(encoding="utf-8")
        if START in s and END in s:
            readme.write_text(s[: s.index(START) + len(START)] + "\n" + md + "\n" + s[s.index(END) :], encoding="utf-8")
            written.append(readme)
    if (config.ROOT / "web").exists():
        d = config.ROOT / "web" / "public" / "data"
        d.mkdir(parents=True, exist_ok=True)
        data = {"dev": _load("dev"), "heldout": _load("heldout"), "labels": labels(), "gates": config.lab()["gates"]}
        (d / "report.json").write_text(json.dumps(data) + "\n", encoding="utf-8")
        written.append(d / "report.json")
    return written

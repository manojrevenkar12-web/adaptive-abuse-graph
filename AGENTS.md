# AGENTS.md

Anti-abuse lab for a privacy-first mail service. A simulated service with real users (many on VPN and Tor) and attacker campaigns that adapt to every defence. Eight defence designs run on the same luck; gates fixed in config decide whether the platform ships.

## Invariants

1. **Truth stays in the world.** `world/` knows who is an attacker. Detectors (`detect/`, `graph/`, `respond/`) never read `abuse`, `campaign`, `solver`, `sms`, `poison` or `restricted`; they see `privacy/minimise.py` outputs only. The report may read truth to score designs.
2. **Data minimisation.** Detectors see a /24 prefix, never an address; device fingerprints only as hashes salted per period (`config/privacy.yml`); per-prefix counts only with Laplace noise. No message content anywhere.
3. **Same luck for every design.** Every draw is keyed by `(seed, name, ...)` in `world/rng.py`. Real users and their draws are identical across designs; attackers differ only because they adapt to what each design does.
4. **Decisions are causal.** Features for a signup use only events before it (`detect/context.py`). Labels arrive late (`detect/labels.py`). The model never trains on its own takedowns when labels are trusted.
5. **A model writes rules, code ships them.** `respond/agent.py`: every proposed rule is checked for shared VPN/Tor/NAT prefixes, backtested on recent traffic, run on a canary share and rolled back on real-looking hits. The planner is swappable (simulated or any `messages.create` client).
6. **Privacy guard.** The cost policy may not block or phone-verify a VPN/Tor user on a score alone; it needs device or cluster evidence (`config/defence.yml: privacy_guard`).
7. **Gates before held-out.** `config/lab.yml: gates` is committed before `aag run heldout`. The held-out split runs once; `reports/heldout.lock` is committed once and CI checks it.
8. **Reports are generated.** `REPORT.md`, the README block between `<!-- results:start -->` and `<!-- results:end -->`, and `web/public/data/report.json` come from `aag report`.

## Commands

```bash
pip install -e ".[dev]"
pytest -q                          # small world, about 20 s
ruff check src tests && ruff format --check src tests && mypy src
aag run dev                        # 3 seeds x 8 designs + privacy sweep, 2 workers
aag gate dev
aag run heldout                    # once
aag report
cd web && npm ci && npm run dev
```

## Conventions

- Settings in `config/*.yml`; each package reads only its own files.
- Python 3.12+, type hints, ruff line length 200, mypy clean.
- Commits authored by Manoj Kumar Prakash.

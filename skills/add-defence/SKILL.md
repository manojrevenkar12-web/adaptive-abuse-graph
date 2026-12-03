---
name: add-defence
description: Add a signal, action or design and measure it against adaptive attackers.
---

1. A new signal: compute it in `detect/context.py` from minimised data only (invariant 2), add its name to the feature list, and test that it uses past events only.
2. A new action: add it to `respond/policy.py` with its friction per network class and its effect on attackers in `world/attackers.py::pass_and_cost`.
3. A new design: add a `Design` in `lab/season.py` and a label in `config/lab.yml`.
4. Attackers will probe it: check `REPORT.md` for what they switched to, not only the totals.

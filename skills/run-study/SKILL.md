---
name: run-study
description: Run the development study, read the gates, regenerate the reports.
---

1. `pytest -q` passes.
2. `aag run dev` (about 10 minutes on 2 cores). It writes `reports/dev.json`.
3. `aag report`, then read `REPORT.md`: the gate table first, then which design wins on spam, takeovers and lost real users, and what the attackers switched to.
4. To change a gate or a cost, edit `config/`, commit with the reason, and rerun dev. Never run held-out to check a change.

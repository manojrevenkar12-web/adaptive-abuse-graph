# 5. The held-out split runs once

## Context
Costs, thresholds and gates are easy to tune until the numbers look right.

## Decision
The held-out split uses new seeds and attackers the development split never showed: campaigns start human-like on residential proxies or VPN exits, and their accounts stay quiet for 5 days before spamming, so labels arrive later. `aag run heldout` runs after the gates are committed, writes `reports/heldout.lock`, and refuses to run again.

## Consequences
If a gate fails on held-out, the failure stays in the report with its cause.

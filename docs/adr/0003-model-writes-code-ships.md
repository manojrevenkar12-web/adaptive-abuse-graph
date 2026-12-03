# 3. A model writes blocking rules; code decides whether they ship

## Context
A language model can read a suspicious cluster and write a rule faster than an analyst. It can also generalise a cluster's prefixes to whole ranges that include VPN exits and carrier NAT, or describe the wrong cluster.

## Decision
Every rule is checked in code: rejected if it touches a shared prefix, backtested on the last 3 days (at least 15 matches, at most 2% of them real-looking), then run on a 10% canary for a day and rolled back if more than 3 canary hits look real. The planner in CI is simulated with known error rates; `LLMPlanner` takes any client with `messages.create`.

## Consequences
The ungated ablation shows what the checks are worth in real signups blocked. Gated rules ship less often.

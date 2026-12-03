# 1. Attackers adapt to each design

## Context
A detector measured against a fixed attack looks better than it is. Real campaigns test the defence and change infrastructure, fingerprints, names, timing, CAPTCHA farms and SMS numbers.

## Decision
Each campaign probes the live defence every day with 40 synthetic attempts per candidate tactic (its current one and every one-step change), estimates daily profit (budget-limited volume times expected pass rate times value, minus cost), and switches when another tactic earns 10% more. A campaign whose best profit is not positive pauses.

## Consequences
Designs are compared on the attacks they provoke. The report shows each campaign's last tactic per design. Results depend on the attacker economics in `config/attackers.yml`, which are assumptions.

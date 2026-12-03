# 2. A score alone never blocks a VPN or Tor user; new accounts earn their sending limit

## Context
Attackers that use VPN and Tor exits with human-like names, timing and browsers look like the service's most privacy-conscious users. A classifier learns that Tor looks like abuse: the model and graph designs lost far more real Tor/VPN signups than the status quo.

## Decision
The cost-based policy may block or phone-verify a VPN/Tor user only with evidence beyond the score: the device opened several accounts, or the user's cluster is mostly confirmed abuse. Instead of asking who people are, the platform limits what a new account can do: at most 10 messages a day for its first week.

## Consequences
More abusive accounts open, but each is worth much less to an attacker. The `platform_no_ramp` ablation measures what the limit alone contributes. About 3% of real new accounts run into the limit once; the report counts them as challenged.

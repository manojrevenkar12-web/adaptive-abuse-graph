# 4. Labels arrive late, some are lies, and blocked traffic needs reviewing too

## Context
Signups the defence blocks are never labelled, so a model trained only on what got through never learns what it blocked. Attackers also file "not spam" from their own accounts. And a model that trains on its own takedowns grades itself.

## Decision
2% of all decisions, blocks included, go to analysts at random. Trusted labels come from analysts and the downstream content filter, with a 2-day delay; user feedback and the platform's own takedowns are excluded. The `platform_naive_labels` ablation takes feedback and takedowns as labels.

## Consequences
About 1 in 50 real users waits for a review. The label pipeline is a named, tested function.

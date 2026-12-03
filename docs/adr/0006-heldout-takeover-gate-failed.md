# 6. Held-out: the takeover gate failed, and why

## What happened
On the held-out split the platform met three of its four gates (spam 60% less, real signups lost 0.2%, VPN/Tor signups lost 0.3%) and failed the takeover gate: 173 account takeovers against 176 under the status quo.

## Cause
In both held-out seeds, takeover campaigns started during the burn-in, while the status-quo rules were deciding. When the burn-in ended, the platform replaced those rules with a freshly trained login model. Takeover reports arrive three days late, so the first model had seen few confirmed takeovers and let stuffed credentials through for about three days (days 6 to 8). From day 9 on, the platform allowed no takeovers in either seed. In the development seeds the campaigns started later, so the same gap never showed.

## Decision
The result stays as it came out. The code is unchanged, so the reported numbers reproduce. The fix to test next, on new held-out seeds: keep the status-quo login rules as a floor while the login model is younger than the label delay, and switch over only when the model has seen confirmed takeovers.

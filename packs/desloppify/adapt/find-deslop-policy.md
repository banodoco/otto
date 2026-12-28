---
description: How a workspace answers the deslop-policy binding: the scoring scope, zones and thresholds the tool measures against, and the evidence an approved rebaseline cites.
---

# Find the deslop policy

This is the `deslop-policy` binding's instruction sheet. The pack asks the
question once; **the workspace owns the answer**, which lives in
`bindings/desloppify/answer.json` and is never written by the pack, by an
upgrade or by a removal.

## What the answer must say

- `zones` — the zones that are scored. Name them explicitly rather than saying
  "everything": `test` is scored by default here rather than excluded, and a
  workspace that excludes it must say so and say why.
- `weights` — the declared weight of one finding in each zone. A subjective or
  holistic regression must not be able to hide behind a large mechanical
  backlog, so the heavier zones are the ones that move the score most.
- `threshold` — the floor a run must stay at or above. It is declared, not
  inferred, so a run below it is a finding rather than a judgement call.
- `exceptions` — every authorized deviation from the scope, each with the dated
  evidence that authorizes it (`wontfix`, suppression, exclusion, a zone
  override or a floor change). An exception with no evidence reference is not an
  answer.

## How the tool reads it

The declared tool reads the policy from its declared state directory
(`state/` under its input root, unless `--state` names another) and nowhere
else. It never reads an ambient `.desloppify` directory and it never writes
workspace engine state, so the same bytes produce the same score on any machine
and in any checkout depth. Engine configuration is generated one way, in a
disposable, explicitly rooted scan environment.

## When the answer changes

Scores are comparable only under matching tool and policy identities. A changed
scope is an **approved measured rebaseline**: re-measure with the tool, record
the new number, and change the ratchet floor only through the same owner
approval any other floor change needs. Never edit the floor to match a number
you did not measure.

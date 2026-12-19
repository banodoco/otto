---
description: Change the one authoritative home of a rule, choose its core, template or workspace layer, and record its proof.
skill: true
---

# Improve workspace guidance

## When to use

When a recorded failure or owner-authorized need calls for changing guidance, a template, a check, a command or a generated view, whether in Otto itself or in a workspace built on it.

## Outcome

The failure is corrected at its one authoritative home, in the right layer, with consistent navigation and regression evidence.

## Inputs

The recorded failure or need, one authoritative source, neighboring references, existing tests and permission to change the machinery.

## Procedure

Decide the layer, identify the owning source, make the smallest coherent change, run the relevant checks and record the fix without duplicating policy.

Words follow the [glossary](../glossary.md). The reasons behind these steps are the [design principles](../principles.md).

## Completion

Documentation and generated views remain consistent, original regressions are covered and the change's proof is recorded in the layer that owns it.

## Which layer: core, template or workspace

Use [Build on Otto](building-on-otto.md) to place the capability. File core and template improvements in `banodoco/otto`; file workspace policy in its own intake. When both need work, split the mechanism from the policy.

**Evidence stays where it happened.** A workspace that found a failure keeps that story in an overlay that links up to Otto's statement of the rule, as astrid-dev's principles page does. The rule itself has one home. Product or mission philosophy stays in the workspace's vision and strategy.

**A workspace never patches a copy of Otto's guidance.** If Otto's rule is wrong for everyone, fix it in Otto. If it is wrong only locally, add a local rule that the workspace's guidance names. While an Otto fix is pending, a local workaround names its Otto issue and is removed at the next pin bump.

## Scope

1. Start from a recorded failure: a process ledger entry, an issue or an accepted card. No failure, no change.

2. Decide the layer (above). Then classify the rule by the [author guidance](../stand-up.md#author-guidance) and [operating contract](../operating-contract.md). Find and change its one authoritative home; replace copies with links, update dependent navigation and handoffs, and regenerate indexes and skills when affected.

3. If you add words, cut as many. Write the parent rule, not another case.

4. Change what a check accepts, or add a check, in a separate, announced change. List every pinned test and fixture it makes untrue, and how each changes. Never edit a test or fixture just to get a pass.

## Synthesize, don't react

Findings from a run, an audit or agent tests are evidence about the documents, not a to-do list. Answered one at a time, thirty misses become thirty patches and a longer, less coherent guide.

1. **Group by cause, not by symptom,** across every case before fixing any.
2. **Name each group's kind:**
   - **structural:** a fact has two homes, or none;
   - **precedence:** two documents apply and neither says which wins;
   - **missing parent idea:** many specific rules exist because one general rule was never written;
   - **sequence or priority:** the right steps, in a misleading order or weight;
   - **wording:** one document, unclear.
3. **State each group's parent idea** in one sentence a fresh session could apply to cases nobody listed. Prefer the parent that lets you delete specific rules.
4. **Fix the parents, then re-run.** A parent fix is right when re-running the same cases clears its whole group.
5. **Bring the owner the pyramid:** the governing thought first, then the parent ideas with the choice each needs, then the findings each settles. Not the list.

## Diagnosing role behaviour

Before you edit a role or workstream document, or blame the model, reproduce what the agent actually saw: the rendered start or wake prompt in exact bytes, and the tool and digest outputs it actually saw. A miss you cannot reproduce is a guess about a document no one read.

Run these five checks in order, and stop at the first that fails:

1. **What arrived.** Render the start or wake prompt and count its bytes. Look for a truncated or clamped prompt and for missing envelope fields — role, session, run, board, cursor.
2. **Which documents loaded.** Confirm the exact role and workstream files that resolved, with no silent fallback to a generic or wrong role.
3. **Whether the data was visible.** Confirm the check-in tools, board tails and repository allowlists actually surface the items the agent was expected to act on.
4. **Host, tooling and broker boundaries.** Check the CLI wrappers, credentials and permissions the task needed (`pr create`, `merge`) and the runtime it ran under (`uv`, venv, tokens).
5. **Model route strength.** Only once 1–4 are clean, ask whether the task exceeded the [execution route](../settings.md#default-execution-route) it was given.

Then classify the cause — **doc-gap**, **tool-fault** (the machinery, not the text or the actor, failed) or **actor-error** — fix it at its one authoritative home, and lock it with a behavioural regression case (a case under `dev/agent-tests/cases/`, or a unit test on the rendered prompt) so the next run proves it.

## Evidence and handoff

Prove a change to a role, workstream, start message or brief the way code is proved ([principle 11](../principles.md)). When the change alters what a session does, give a fresh low-cost session only what that role receives, and have a separate high-judgment session judge its report against the case. Stop after two rounds of fixes; what remains goes to the owner.

Run an audit when a process ledger entry from a run names friction in the guidance, or when the owner asks; never on a schedule. `N` helpers each map one area read-only (a skill, a guide, the templates). One high-judgment critic then verifies their claims against the code and judges them. The output is ledger entries or issues in the right layer, and at most one proposal, not edits.

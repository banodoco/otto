---
description: Change the one authoritative home of a workspace rule, decide whether the change belongs in Otto or in the workspace, and record its proof.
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

## Which layer: Otto or the workspace

Otto is how any workspace works. A workspace, such as astrid-dev or a marketing workspace, is how one organisation does its own work on top of it. Every improvement belongs to exactly one layer.

**The test:** would a new `otto new` workspace that has never seen this organisation need it?

- **Yes, it goes in Otto.** A principle, a run rule, a role or a generic workstream, a template or the starter, a check, view or command mechanism, a primitive in the transition vocabulary. File it as an issue on `banodoco/otto`; Otto's own `dev/` workspace triages it. Workspaces receive the fix by bumping their pin.
- **No, it stays in the workspace.** Its product, strategy and vision; its releases and their gates; its own records, names and policy rules (registered as named local rules); its host bindings and tools. File it in that workspace's own intake.
- **Both:** split it. The mechanism goes to Otto. The policy stays local, as configuration or a named rule that calls the mechanism.

**Evidence stays where it happened.** A workspace that found a failure keeps that story in an overlay that links up to Otto's statement of the rule, as astrid-dev's principles page does. The rule itself has one home.

**A workspace never patches a copy of Otto's guidance.** If Otto's rule is wrong for everyone, fix it in Otto. If it is wrong only locally, add a local rule that the workspace's guidance names. While an Otto fix is pending, a local workaround names its Otto issue and is removed at the next pin bump.

**Philosophy, by level:**

| Level | Question it answers | Home |
|---|---|---|
| Design principles | why the system is shaped this way | Otto [principles](../principles.md); a workspace overlay keeps its failures and examples |
| Improvement method | how to change the system safely | this page |
| Which layer | where a change belongs | this section |
| Product or mission philosophy | what the organisation is for | the workspace's own vision and strategy, never Otto |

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

## Evidence and handoff

Prove a change to a role, workstream, start message or brief the way code is proved ([principle 11](../principles.md)). When the change alters what a session does, give a fresh low-cost session only what that role receives, and have a separate high-judgment session judge its report against the case. Stop after two rounds of fixes; what remains goes to the owner.

Run an audit when a process ledger entry from a run names friction in the guidance, or when the owner asks; never on a schedule. `N` helpers each map one area read-only (a skill, a guide, the templates). One high-judgment critic then verifies their claims against the code and judges them. The output is ledger entries or issues in the right layer, and at most one proposal, not edits.

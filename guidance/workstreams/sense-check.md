---
description: Challenge a proposal before a consequential decision and record what the evidence changes.
parent: otto:workstreams/plan
applies_to: leader, orchestrator, manager
---

# Sense-check a proposal

## When to use

Use the team's planning thresholds when [planning a project](plan.md#challenge-a-proposal) or [amending an existing plan](amend-plan.md#procedure). For a consequential choice, ask a fresh reader who did not write the draft to challenge it before the decision. For a small reversible choice, record the reason briefly. Pick the check's route from the routing file, not from habit: see [choose the check](#choose-the-check).

## Outcome

The decision maker can see which assumptions held up, which changes matter and which questions still need a ruling.

## Inputs

Give the reader the exact draft and baseline, the requested outcome, original evidence, accepted constraints and alternatives. Identify the changed tasks, immediate consumers, live commitments and decisions already settled. Check the [judgement binding](../settings.md#judgment-bindings) and the scope of the request. Whatever the check is called, give the reader the layer boundary too: [build on Otto](building-on-otto.md) and the workspace's declared boundary document, before the code to test where the capability belongs and after it to test where the change landed.

## Procedure

1. Restate the outcome in the user's terms. Compare the proposal with reuse, a smaller change and leaving things alone. Identify anything that could be removed without losing the outcome.
2. Trace the most consequential assumption to its source. Walk one real case and one failure case through the proposed change. What could pass the proposed checks while failing the user? See the [handoff example](#handoff-example).
3. Check dependencies, ownership, proof and recovery. Identify the first affected consumer, what must wait for a decision and which independent work can continue. Test the layer placement against [build on Otto](building-on-otto.md) and the workspace's declared boundary document: core, template or workspace. A change that crossed a layer, or that left a boundary record stale, is a finding.
4. For each finding, cite the affected passage and evidence, explain the consequence and propose a correction or a question for the decision maker. Distinguish observed failures from uncertainties.
5. The proposer checks each finding against the source. Record its disposition and reason with the proposal, link the changed draft and name who can resolve each open decision.

## Completion

A fresh reader can trace the recommendation to the draft, evidence, dispositions and remaining decisions. A planning opinion grants no permission to start. Judging delivered work follows the [declared review procedure](review.md#select-review-stop). Preserve the recorded verdict, holds and every consumed round under the [operating contract](../operating-contract.md#review-and-promotion).

## Choose the check

Two checks read differently, and the workspace's `model-routing.yaml` names the route for each (see [judgment bindings](../settings.md#judgment-bindings) and the [route families](../settings.md#route-model-families)); nothing here fixes a model id.

- **A load-bearing or technical plan** — a contract, data model, protocol, security boundary, cross-repository ordering or shared interface — is judged on the `plan_judgment` route: a fresh, read-only, independent reader that returns ACCEPT or HOLD with numbered findings. Give it the draft, the baseline, the affected rows and the original evidence, and press on what could pass the proposed checks while failing the consumer.
- **A user-visible or editorial surface** — copy, layout, interaction, wording of a refusal — gets a taste check on the `T` route: a read-only reader judging against stated editorial intent. Split out any new behaviour first; a taste check never judges code correctness, recovery or an invariant, and never substitutes for a review stop.

Declare the check a plan needs in its `inputs.md` as the **Taste / UX check** line next to `Challenge` and `Review rounds`, so the reader, route and required outcome are agreed before any task starts. When the work is neither load-bearing nor user-visible, record that in one line instead of leaving the field blank.

## Handoff example

A proposal would close an assignment as soon as its author sends the result. Try a delivery where the recipient cannot open the file. The sender has a receipt, yet the next task cannot begin. Ask who verifies access, what evidence they leave and which other work can continue while access is restored.

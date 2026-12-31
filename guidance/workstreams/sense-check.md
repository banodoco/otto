---
description: Challenge a proposal before a consequential decision and record what the evidence changes.
skill: true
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

## Rule 0: tool-enabled live grounding

Every lens below runs **read-only with live repository tools** — `read`/`grep`/`glob` and the workspace's other read-only commands — against real checkouts at the accepted revisions, never a blind text-only summary of the draft. A finding cites the exact file and line it read, and an unread claim is an uncertainty, not a finding. Read-only means no writes, no branches and no dispatches: the reader advises, it does not act.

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

Scale how much runs to the change: a [complexity tier](#three-complexity-tiers) sets how many of the [seven lenses](#the-seven-lenses) apply.

## Three complexity tiers

Pick the tier from what the change touches, record it with the check, and let it set how many lenses run. A simple reversible change stays fast; a whole release earns the full set.

| Tier | Choose it when | Lenses |
| --- | --- | --- |
| **1 · scoped / reversible** | One repository, no shared engine, contract or protocol change. | Lens 1, plus Lens 4 when the change is user-visible. One pass. |
| **2 · load-bearing / multi-plan** | A new protocol, a shared writer, or two or three coupled plans. | A light Lens 0 pass against the relevant vision gaps, then Lenses 1, 2 and 3. |
| **3 · whole release / architectural inflection** | A multi-lane release, an engine swap, or a paradigm shift. | All seven lenses, a full Lens 0 vision-and-strategy check before the release locks, then the fresh-eyes convergence gate. |

Escalate a tier when the work turns out more coupled than it looked, and say why in one line. A multi-plan lane runs the joined Lens 2 + Lens 5 [lane rehearsal](#multi-plan-lane-rehearsal) inside the same round.

## The seven lenses

Run each lens as its own reader under Rule 0, so it stays sharp, and have it return numbered findings with a `file:line` citation. The route names are the workspace's, from `model-routing.yaml` ([judgment bindings](../settings.md#judgment-bindings) and the [route families](../settings.md#route-model-families)); nothing here fixes a model id.

0. **Vision and strategy alignment** — the workspace's strategy and judgment route (`plan_judgment`, a fresh read-only reader). Read the vision, principles, gaps and strategy documents (and the workspace's technical philosophy where present) beside the release or plan draft and judge whether the work advances the highest-leverage gaps, contradicts a stated principle, omits an obvious high-leverage addition, or leaves an older vision document unrevised where a new architectural ruling supersedes it.
1. **Codebase reality and technical fidelity** — `plan_judgment`, adversarial. Read the real target files to surface the singleton traps, disconnected pipelines and hidden couplings the draft assumes away.
2. **Cross-plan seams and execution sequencing** — `plan_judgment`, adversarial. Produce a concrete wave schedule (Wave 0 / Wave 1 / Wave 2 / next release), name the hard joins, and reserve each hot-path file to a single writer. Run a **card chokepoint check**: challenge every high-fanout gate, circular acceptance condition, redundant `RS1` edge and shared-file bottleneck, asking for the earliest consumed result — the protocol, fixture or interface a consumer can start against — on each flagged edge only.
3. **Anti-caution and anti-ceremony** — the workspace's systems-taste route (`architecture_taste`). Hunt unnecessary stop gates, hidden locks and process friction; remove each extra decision or wait under [one authoritative home](../operating-contract.md#one-authoritative-home) and name the concrete failure that returns.
4. **End-user-in-the-chair UX** — the `T` taste route, with two complementary passes for a Tier 3 UI release. Assume all of the scope ships and walk one chaotic real session over the live UI components to catch chrome clutter, focus traps, surprise jumps and flow killers.
5. **End-state elegance and deletion audit** — a dialectic pair: `architecture_taste` proposes the unification and the exact code deletions, then `plan_judgment` stress-tests it against over-abstraction. Name the existing code or handoff that dies so the system does not accumulate duplicate engines, registries or waits, applying the workspace's technical philosophy where present. Govern it by one rule: **unify identity, authority and evidence — not lifecycle, execution or state representation.**
6. **Fresh-eyes convergence gate** — mandatory after Tier 3 amendments, on the workspace's independent judgment route with zero prior conversation history. Verify the top-level release promises, the lane briefs, the plan prose and every `tasks.md` and `inputs.md` row agree, with no orphaned owner or stale hedge, before the PR is marked ready.

## Multi-plan lane rehearsal

For a multi-plan lane, run Lens 2 and Lens 5 as **one joined rehearsal** over the lane's consequential intersections and gates, inside the one round those lenses already run. Joining them adds no eighth lens, no new phase and no extra review round; they stay two readers with two jobs.

- **Lens 2 supplies the order.** Its wave schedule, hard joins, single writer reserved per hot-path file and earliest consumed result on each flagged chokepoint edge are the evidence for *what can start if the slowest plan disappears*: withhold the slowest plan's landing, name the cards that can still start, name the ones that genuinely stop, and keep landing order distinct from implementation dependency.
- **Lens 5 supplies the end state.** Its named deletions, moves and renames — down to the provider identity — are the evidence for *what survives when everything lands*: per shared, moved or retired surface, the current writer, the successor owner and the port/replace/exclude decision.
- **The two must agree.** Every chokepoint edge Lens 2 keeps is a surface Lens 5 gives a successor owner, and every surface Lens 5 retires is an edge Lens 2 orders ahead of its consumers. A surface with no successor owner, or an edge whose consumer is deleted first, is a finding rather than a scheduling detail. Lens 5's single rule still governs: unify identity, authority and evidence — not lifecycle, execution or state representation.

Record the rehearsal once, in the lane brief's **Plans and order** and **How it runs** sections, as the four rehearsal questions — what survives when everything lands, what can start if the slowest plan disappears, what are we integrating against, and what happens when the last review returns HOLD or the expensive proof is unavailable — whose exact content [Release and lane delivery](release-lane-delivery.md#rehearse-the-four-questions-before-the-lane-locks) fixes.

**Delta rehearsal.** Re-run only the affected intersections and consumers — not the lane — when the lane is first proposed, when a plan is added to or carried into a running lane, when the integration base changes, or when shared ownership materially changes. That reuses the consumer rehearsal in [Amend an existing plan](amend-plan.md#procedure) over the changed rows; existing holders, permissions and consumed review counts are preserved, and the delta is never a fresh review round.

## Anti-bloat taste filter

Reviewers advise; they add no scope. The proposer reads every finding and either **adopts** it or **declines** it with a one-line reason — timid, ceremonial and over-formal findings included — so the record shows the judgment instead of a silent pile-up of rounds. One round (all chosen lenses in parallel), then one verify. For Tier 3, the convergence gate is the verify. Anything still open goes to the decision maker, never a third round.

## Handoff example

A proposal would close an assignment as soon as its author sends the result. Try a delivery where the recipient cannot open the file. The sender has a receipt, yet the next task cannot begin. Ask who verifies access, what evidence they leave and which other work can continue while access is restored.

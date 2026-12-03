---
description: Shared authority, routing, proof and run rules.
---

# Shared run contract

## Review and promotion boundaries

Review rounds are proportional, not a default ritual: where the accepted plan sets any, end with them on the integrated candidate. **Reviews follow what the plan needs, never a route** (owner, 2 December 2026). A route label (`N`, `X`, `S`, `T`) chooses only the model and effort that do a card; it never adds or removes a review. A card gets a review of its own only where the accepted plan declares a review stop for it, because it changes what the work accepts, refuses or publishes (an integrity rule, a fence, a contract) or brings in code that a review has already judged unsound. Every other card, whatever its route, is proved by its own focused tests and waits for the next review stop or the final round. An early review costs a round now to save untangling later; spend it only where a late finding would be expensive.

An accepted plan may also set a review stop after a load-bearing part (see the Plan workstream, Task cards); a stop follows this same protocol on that part's integrated result, with its own agreed rounds, and the tasks built on it wait for it. The final review always runs after required scoped checks and before publishing or closing, by the `completion_reviewer`. The plan records how many rounds at most: the planner recommends a number from risk and complexity (as a guide, 0 for a simple, bounded project where ordinary PR review is enough; 1 for meaningful complexity; 2 or 3 only for cross-repository, multi-project delivery, security or data work) and the owner agrees. Each finding comes back as a task card (outcome, route, scope, dependencies, focused proof) and is done before the next round.

Stop after a round with no blocking findings; a blocking finding still open after the last agreed round goes straight to the orchestrator, who rules under the owner's delegation or takes it to the owner; a run with no orchestrator, or under fresh-packet dispatch, takes it to the owner. Do not pass with an unresolved blocking finding. Preserve an existing run's exact accepted review scope, stage, candidate, remaining rounds, and consumed count; never add stages, reset counts, silently change the reviewed candidate, or ask for sign-off after every task. Planning-only runs have no active review stage by default.

**Suggest reviews only where they earn their cost.** State your recommendation in every plan, including when it is none; don't wait to be asked.

- **A simple, bounded project needs no review rounds,** so leave the review row out. For meaningful complexity, recommend one round at the end, before any publishing task, which depends on it. Recommend more only as the [run contract](#review-and-promotion-boundaries)'s guide says, say why, and record the recommendation and the owner's agreed number on the `Review rounds` line in `inputs.md`.

- **Add a review stop after a load-bearing part** of a significant project: a contract, data model, protocol, security boundary or shared interface that later tasks build on, where a mistake found only at the end would mean redoing those tasks or would reach users. Put it right after that part, as its own row (`RS<n>`, named for what it reviews), with the later tasks that build on it depending on it. It uses the same protocol as the final review: rounds at most _n_, findings as task cards, done before the stop clears. Use it sparingly, typically only on larger projects (above about five days, or cross-repository) and at most one or two per plan. Each stop needs a stated reason: which later tasks it protects and what a late finding would cost. Record each stop and its agreed rounds in `inputs.md`, alongside the final review.

An iterate result is a feature candidate, not an integrated or promoted result. Its author does not integrate, independently review, promote or publish it, or claim that any of these happened. When integrated proof fails, route the repair to the same iterate loop, then recheck the integrated candidate. Advice does not waive a review or authorize execution/publication. Ask the owner only for a real authority, scope, or unresolved consequential choice.


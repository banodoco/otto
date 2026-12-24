# Review brief for Otto Lead

**Peter's request, 24 December 2026.** Make the organisation understandable as a consequence of doing the work. Find the simplest design that solves the failures, integrates with the systems being built and lets very different workspaces choose their own behaviours. After convergence, schedule as aggressively as feasible.

Read [the short proposal](plan.md) and [the cases](evidence.md) first. Use [the existing project map](inputs.md#existing-owners) and [proposed tasks](tasks.md) as hypotheses to challenge. This is a planning review.

## 1. Opus 5.6 directs the prior-art search

Follow [Peter’s review instruction](https://github.com/banodoco/otto/issues/174#issuecomment-8019735202). Run **Claude Opus 5.6 at high reasoning effort** on a dedicated worker with enough time outside the Lead check-in loop. Give Opus one focused question at a time. Finish and record each verdict before the next, preserving the existing #919 review order. Keep this project's verdict separate. Use compact evidence with links to the full sources. No model substitution, effort reduction or bundling to fit a timeout. If blocked, name the repair owner and a retry trigger, and keep the independent research moving.

Fan out a substantial parallel DeepSeek investigation within available capacity. Aim for ten focused investigations in waves if needed. Reuse the [three existing traces](https://github.com/banodoco/otto/issues/174#issuecomment-8018983114) and send scouts directly to unanswered questions. Each should bring back one concrete working precedent, one failure or limitation, source references at exact versions where possible and the smallest thing Otto could reuse or delete. Check actual code, pending changes and receiving pins. Use primary public sources for external comparisons. Keep private materials inside their permitted boundary.

| Track | Question for the scout |
| --- | --- |
| 1 · Otto history | Which RD, OC, task flow or transition acceptance case already covers this? Reproduce where it stops. |
| 2 · Astrid delivery | Where do product merge, record publication, dependent task eligibility and board delivery diverge? Trace a real close and a review. |
| 3 · Conversation | Can the current #919 proposal follow a correction, one answer to several requests and one request with distinct outcomes? |
| 4 · Identity and recovery | What do P2, declared effects, host replacement and the proposed stateless jobs already guarantee after a lost response or replay? |
| 5 · Attention | Compare BC, the relay, agenda, current check-in guidance and the three pending reporting changes. Which facts can be derived or omitted? |
| 6 · Project and lane reads | Reproduce the eight-PR filter failure and compare current digest, Momentum and Hub. How should coverage and ambiguous scope appear? |
| 7 · Established developer workflows | Study GitHub linked issues, PR timeline and project automation, plus another mature issue tracker. Where does a reference end and a state change begin? |
| 8 · Reliable delivery | Compare durable workflow recovery, transactional outbox and reconciliation patterns under partial success. Identify what Otto already has and what complexity can be avoided. |
| 9 · Human handoff | Compare mature incident handovers, decision records and notification practices. What requires interruption, a routine summary, or silence? |
| 10 · Extensibility | Exercise a fictional studio and a private workspace. A change to a caption, a cut, an unrelated note and a permission must have different effects. What belongs only in a workspace? |

Opus should compare the unchanged baseline, better instructions, improved readers and the smallest change to existing operations. Challenge both over-engineering and omissions. Return ACCEPT or HOLD on the direction and on the proposed project boundary, with numbered findings, evidence, blocking status, a simpler alternative and what to remove. A new mechanism needs a concrete counterexample to existing mechanisms.

## 2. Lead reconciles, then fresh Astra challenges

Record dispositions and update the actual project proposal. Give each accepted change one home, precise task, owner, dependency, proof and receiving version. Keep the original question visible if work moves. Preserve dissent and declined changes with reasons.

Then dispatch a fresh GPT-6.3 Astra reviewer against that exact revision. Have Astra independently reproduce the strongest cases, examine the implementation path, try wrong-recipient delivery, stale evidence, retries, partial publication, false-empty reads and a new holder. Require a separate verdict, numbered blockers, omissions, smallest fixes and tests. Resolve blockers and recheck the changed parts. Keep both review links and what changed between them.

## 3. Place the converged work immediately

Compare the active [Dispatch lanes](../../releases/dispatch-mechanism.md#lanes) with [Operational control](../../releases/operational-control.md#timeline) and the existing consumer adoption routes. First test Boards and hosts as the accountable home for the joined handoff, coordinating with Transitions and dispatch. Check current assignments, Comms and standing permissions order, protected gates and the unresolved Momentum and Actor agenda decisions. A draft lane has no automatic staffing.

Choose the earliest credible release, lane, accountable holder, first ready action and target date or observable trigger. Show independent work that can proceed in parallel, actual critical path, any displaced work and how to reduce the wait. Place the work in the authoritative queue and release records within your authority. If a specific approval is outstanding, name its owner and the earliest safe work that can proceed. Report the two verdicts, revised links and schedule on the originating Lead exchange.

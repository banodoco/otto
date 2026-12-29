# Tasks — Pulse reviews and verified follow-through

[Plan](plan.md) · [Inputs](inputs.md)

**Task ids:** PV-1 through PV-7, PV-T, RS1 and R, with remediation cards RS1.1 through RS1.5 and R.1.

**Critical path:** PV-1 → PV-2 → {PV-3, PV-4, PV-T} → PV-5 → PV-6 → RS1 → PV-7 → R. Keep the writer and evidence modules separate until PV-5.

**Test inventory:** Extend check-in, comms receipts, correspondence, Pulse claims, accountability, interventions, portfolio and effect tests. Reuse the [shared incident](../agent-test-rehearsals/hub-chat.md) and current [accountability case](../../agent-tests/cases/pulse-accountability-explanations.md).

| Task / outcome | Route | Depends on | Scope | Focused proof |
| --- | --- | --- | --- | --- |
| PV-1 Establish the recovery test | N | — | Take the shared starting data from before the owner nudge. Build deterministic checks for placement, follow-through and proof of progress. | Reproduce missing membership, the repair and the outstanding instruction without exposing later evidence. Distinguish #1152 from #1154. |
| PV-2 Define obligations and evidence | S | PV-1 | Specify event identity, supersession, recurrence, scope, recovery and custody across concurrent views. | Reverse fetch order, reuse a role across boards, replace a session and inject a hold during dispatch. One obligation, no duplicate attempt. |
| PV-3 Record the managed pass and response | X | PV-2 | Add delivery and settlement receipts, checked staging, slot reconciliation, silence and compatible parsing. | Crash after acceptance. Recover one permalink. Preserve a late change. Prove a new answer posts with unchanged counts. |
| PV-4 Reconcile post-repair outcomes | X | PV-2 | Recompute affected work on material changes, verify exact outcomes from source evidence and derive due actions by assignment. | Cold restart after a missed merge, expiry, regression and unrelated progress. A valid hold clears a reporting deadline without claiming startup. |
| PV-T Design the holder and supervisor interaction | T | PV-2 | Astra Max, read-only. Compare compact responses and parent views against a busy lane, a valid hold and a silent omission. Specify the simplest wording and what to show on demand. | A reader can name who saw what, who owes action and what proof is missing. Avoid redundant prompts, speculative alerts and exposure of hypotheses during blind review. |
| PV-5 Integrate the role views | X | PV-3, PV-4, PV-T | Expose the common response command, scoped filters, JSON and exception routing. Keep notices disabled by default during trial. | Shared board, multiple releases, missing parent, alias and role replacement. No invented uptake or double escalation. |
| PV-6 Verify presentation and compatibility | N | PV-5 | Implement examples and guidance from PV-T. Collect compatibility and regression evidence against the exact integrated candidate. | Old readers preserve gates and loops. Quoted controls do not trigger work. Blind pass one contains no hypotheses. |
| RS1 Inspect the integrated candidate (one round) | review | PV-6 | A fresh independent Astra Max reviewer checks the final build before any live trial. Inspect identity, holds, retries, proof and the controlled Hub Chat recovery. | ACCEPT or HOLD on the candidate SHA with numbered findings. Reject duplicate writes, invented uptake, unsafe starts or a placement-only success. |
| RS1.1 Authenticate delivery | X | RS1 | Distinguish shared-poster summaries from a checked receipt for a specific assignment. | Reuse a sender across assignments and verify that unsupported coverage remains unknown. |
| RS1.2 Preserve send recovery | X | RS1 | Check credentials, destination and ordinary check-in validity before freezing the proposed message. | A failed preflight permits correction. A lost acknowledgement recovers one post. |
| RS1.3 Inspect the actual implementation | X | RS1 | Validate the pull request, scope, timing and changed source against the instruction. | Reject misleading metadata, comments, unrelated edits and missing content. |
| RS1.4 Keep valid waits | X | RS1 | Read independent scoped hold evidence after restart and respect earlier deadlines. | A cold read preserves an evidenced wait and a release reopens it. |
| RS1.5 Preserve quiet repeats | X | RS1 | Compare changed carry and answers by meaning. | Three otherwise unchanged passes produce one post. A changed loop with unchanged counts still posts. |
| PV-7 Trial with the Otto Lead | X | RS1 | After satisfying any review findings, compare the ordinary lane and Lead check-ins in read-only mode. Then trial one authorized changed STATUS and parent readback. Record exact versions and rollback. | Prove every completion condition in the plan with no extra wake, fabricated incident or unintended recipient. |
| R Assess the observed outcome (one round) | review | PV-7 | A second fresh independent Astra Max reviewer inspects the final candidate and trial evidence. Start with raw observations, then compare the records and operator experience. | ACCEPT or HOLD before rollout beyond the trial. Show attribution, verified recovery, quiet repeats and correct exception routing without extra reporting work. |
| R.1 Require a reviewed source change | X | R | Bind this instruction to independently inspected file content. Reject logging and identity assignments as proof. | Test the real #1154 patch, no-op controls and mismatched bytes. Repeat the focused suite. |

## Build team

| Work | Cards | Requested model |
| --- | --- | --- |
| Normal | PV-1, PV-6 | Luna |
| Extra hard | PV-3, PV-4, PV-5, PV-7, RS1.1–RS1.5, R.1 | Terra |
| Super hard | PV-2 | Sol |
| Taste and interaction | PV-T | Astra Max |
| Independent closing assessments | RS1, R | Separate Astra Max sessions |

PV-T is design input to the build. Only RS1 and R consume review rounds, one each. The two reviewers must be independent of the authors and of each other. Record the evidence, served model and verdict on the plan’s task event ref. A HOLD pauses the affected rollout. Do not silently add another round.

The route column describes the work. At assignment confirm the actual model and effort against this table. Otto dev’s [fleet defaults](../../model-routing.yaml) differ. Bind the requested models for this project or identify a mismatch before dispatch. Keep unrelated workspace defaults unchanged.

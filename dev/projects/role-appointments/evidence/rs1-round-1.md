# RS1 round 1 — Role appointments ownership contract review

**Verdict: HOLD.** Ten findings — nine blocking and one non-blocking record fix — over identity, current-permission evidence, cross-controller declaration/board arbitration, the RT-2 inventory boundary, fleet/cost projection, opacity, the amended declaration preview, the operator CLI surface, the AP-2 evidence record and the promised common projection. Two of the Lead's named items are ruled on directly: **Finding 8** (migrate `otto appointments` under the single `otto role` surface; keep no parallel family) and **Finding 9** (the AP-2 evidence contradiction is confirmed).

**Reviewer:** `transitions-dispatch-RS1`, a fresh independent read-only route-`review` session (`aws/us.openai.gpt-6.3-astra`, AWS Bedrock), invoked natively on EC2 host `i-01f33dc6a1dc6197b` by `transitions-dispatch-orchestrator` on lane board [#175](https://github.com/banodoco/otto/issues/175). It wrote none of the project's work; this branch records its report verbatim (single lane writer).
**Date:** 31 December 2026.
**Review budget:** RS1 round 1 of 1 — consumed. This report adds no round.
**Repository:** `banodoco/otto`.
**Reviewed revision:** `ebd99bb280a13e2315c01a59c98b46d657a4f455` (integrated head after PR [#1363](https://github.com/banodoco/otto/pull/1363)); accepted project base `4fa1e789`.
**Covers:** AP-1 ([#1309](https://github.com/banodoco/otto/pull/1309)), AP-2 ([#1363](https://github.com/banodoco/otto/pull/1363)), the 31 December 2026 scope amendment and `AP-3a` ([#1353](https://github.com/banodoco/otto/pull/1353)).
**Report branch:** `review/role-appointments/RS1`, cut from that exact head.
**Authority:** otto-lead DECISION [`#175/8252375788`](https://github.com/banodoco/otto/issues/175#issuecomment-8252375788) (31 Dec 2026 11:13Z); lane brief `dev/releases/dispatch-mechanism/briefs/transitions-and-dispatch.md`.

Verdict: HOLD

## Review basis and proof limits

**RS1 — role-appointments, round 1 of 1.** Independent read-only review by `transitions-dispatch-RS1`, route `review`, for `transitions-dispatch-orchestrator` on #175. I wrote none of the work reviewed.

I verified that the detached checkout is at `ebd99bb280a13e2315c01a59c98b46d657a4f455`, the integrated head after #1363. The accepted project base is `4fa1e789`.

I reviewed the project plan, inputs, tasks, AP-1 specification and offline fixtures, AP-2 evidence, runtime projection, CLI handler, bootstrap and dispatch changes, focused tests and flag-allowlist changes. I separately assessed the 31 December amendment and AP-3a, which the earlier planning ACCEPT did not cover. I consulted the technical-philosophy strata rules, release and lane records, declared-transitions landing, existing launch and custody implementation, board provisioning and safe-send contract, and RT-2 inventory implementation.

This was static inspection only. I did not execute tests, fixtures, Otto commands, provider operations, Git races or board operations. The recorded AP-2 test results are the author's evidence, not independently reproduced results. Findings below distinguish defects in the delivered reader from requirements for subsequent writers. No file, ref, issue or pull request was changed.

**The underlying AP-1 ownership direction is sound.** A stable workspace identity, qualified role slot, single conditional document update, immutable receipts, separate allocation generation, explicit migration fencing and suspension on uncertain history are appropriate. The blocking problem is that the delivered reader does not consistently implement those distinctions, and the amended declaration/board boundary lacks a sufficient cross-controller arbitration contract.

## Finding 1. Use one canonical identity for declared roles and inspection

**Outcome:** Inspection resolves the same declared role, scoped binding and workspace identity that the managed writer will use. It cannot conflate independent workspaces, qualified lanes or unrelated record kinds, nor invent a declaration from operator input.

**Route:** S — ownership contract and resolver; AP-1/AP-2 correction before AP-3.

**Scope:** `otto/runtime/appointments.py:145–150,505–523,842–844,876–949,967–998,1047–1109`; `evidence/ap1.md`, Identity decision; `evidence/fixtures.py`.

AP-1 correctly rejects checkout names and delimiter-concatenated text as managed identity. AP-2 nevertheless defaults to the directory basename, constructs `workspace::role::target` through the legacy `slot_key`, drops the declared scope kind, and accepts a syntactically valid `role@kind:name` without establishing that the selected pack declares that role or binding.

Consequences include:

- Two distinct workspaces named `repo` can select the same legacy slot, while a renamed clone can select a different slot.
- Two releases containing a lane with the same short name cannot be distinguished through the bare target.
- A project and a lane with the same name can collide. Existing appointment lookup tries project first, then lane, regardless of the appointment's actual scope.
- Release and initiative records are not resolved through their authoritative shapes. The reader's fixed `plan.md` directory convention does not cover the workspace's release files or qualified lane briefs.
- A fabricated role reference can be reported as `declared-unbound`. Conversely, absence of an appointment is treated as proof of absence of a binding, even when a binding exists.
- List and inspect disagree about the scope of an unappointed declared role: list uses `kind:name`, inspect uses `name`.

Keep the legacy slot as an explicitly identified evidence key, not the managed identity. Use the selected declaration and binding resolver, with stable workspace identity and qualified scope. Distinguish undeclared, declared-but-unbound, bound-but-unappointed and ambiguous legacy evidence. Until a legacy record can be mapped, report the ambiguity rather than granting it managed significance.

**Depends on:** AP-1 identity decision and the amended role/binding contract. Does not require URS-2 or a new scheduler.

**Focused proof:** Two workspaces with the same basename; two differently named clones of one workspace; duplicate lane names under distinct releases; identical project/lane names; all four fixture roles and a custom declared role; undeclared role, missing binding and valid binding with no appointment. Require identical list/inspect identity and blocker results. Reject an inconsistent stored slot instead of trusting it.

**Blocks:** Yes — the shared writer must not be built against a conflicting public identity contract.

## Finding 2. Do not present local custody evidence as current permission to act

**Outcome:** A reader distinguishes a historical or locally corroborated receipt from independently verified current authority. Missing, inconsistent or stale evidence cannot produce a positive permission or an unsafe relaunch recommendation.

**Route:** S — AP-2 authority correction and AP-3 reader/writer contract.

**Scope:** `otto/runtime/appointments.py:383–480,584–623,749–815,847–873,1000–1020`; `otto/runtime/launch.py:2260–2289`; AP-1 interfaces 2–7 and migration fixtures M1–M4.

AP-2 reads two independent local documents and returns `allowed: true`, `holding` and “continue the assignment” from matching appointment ID, receipt and epoch. It does not establish the trusted workspace, writer epoch, assignment revision, current run, holds, allocation validity or shared history. This is precisely the evidence that AP-1 says becomes a cache after migration.

There are also immediate local-reader failure cases:

- Two clean homes can each carry a locally valid version-one claim for the same logical slot. Both readers will say their holder is permitted.
- A redeemed record and holder with both receipt IDs missing compare equal. With matching appointment ID and epoch, the reader can report permission despite having no receipt.
- A custody entry with a valid epoch but no holder is accepted by `parse_custody_document`; `_row` then calls `holder.get(...)` when `holder` is `None`.
- A custody-only slot disappears from an ordinary list because rows are constructed from appointments and requested declarations, not the union of custody and appointment evidence.
- A missing appointment document can produce “nothing is appointed here; launch a role” despite surviving custody. Expiry or a stale pending epoch can likewise recommend a new launch without reconciliation.

These are not requests to implement AP-3 writes early. Make the AP-2 reader honest about what it can prove. Preserve standalone local semantics where explicitly established; in managed or unresolved scope, distinguish local evidence from current authority and fail closed. Reconcile orphaned custody and require nonempty, consistent receipt and holder identities.

**Depends on:** Finding 1 and AP-1's trusted-reader contract. AP-3 supplies the authoritative shared reader when available.

**Focused proof:** Read conflicting independent homes; remove one document after claim; supply custody with no holder, missing receipt IDs and inconsistent holder identity; change the assignment or run; inspect an expired grant while another holder survives. Each must return a typed refusal or actionable uncertainty without granting permission, crashing or recommending an unfenced relaunch. A verified current holder must still be distinguishable from a predecessor's immutable receipt.

**Blocks:** Yes — the operator-facing authority result is unsafe even before managed writes are introduced.

## Finding 3. Specify cross-controller arbitration for declaration and board creation

**Outcome:** AP-3a has a concrete, enforceable one-writer protocol for declaration, board creation/adoption and publication across independent controller homes. A lost acknowledgment or conflicting operation cannot create a second issue or publish an unverified binding.

**Route:** S — AP-1 amendment/contract correction; AP-3a implementation owner.

**Scope:** `evidence/ap1.md`, proposed interface 0; `evidence/fixtures.py:25–43,107–125`; `inputs.md`, operating contract and adversarial cases; `otto/packs/boards/provisioning.py:155–211`; `otto/send.py:1–19`; `otto/effects.py:1294–1317`.

The amendment's ownership placement is reasonable: declaration and appointment belong together, schedule computation remains with URS, and board provisioning should reuse the existing effect. However, “reuse `otto board ensure`” is not itself a distributed exclusion guarantee.

The provisioning implementation locks the bindings file locally. The declared-transitions safe-send contract explicitly requires all callers, including separate clones, to use the same authoritative operation store; separate SQLite databases do not provide that guarantee. Two controllers with different files and different send stores can both observe an absent binding and issue a create. A stable marker alone does not serialize those requests.

The AP-1 fixture does not model that failure. Its simulated concurrency is two sequential calls against one dictionary; its simulated lost reply occurs after the receipt is already stored. It also keys receipts within each declaration and does not bind operation identity to the input digest. A changed board request with the same operation can replay an unrelated receipt, and the same operation can be reused under another identity.

Specify before implementing the writer:

- The canonical declaration/binding identity and the authority that conditionally reserves it before an external effect.
- One shared safe-send operation store or an equivalent exclusive writer spanning every participating controller; refusal when that guarantee is unavailable.
- A stable operation identity bound to the reviewed declaration, scope, board mode, destination and input digest.
- Durable intent, unknown-outcome reconciliation without resend, verified create/adopt result, and conditional publication of the resolved target.
- Recovery when the issue exists but publication failed, including a changed declaration or withdrawn parent authority during recovery.
- Boardless, adoption and existing-child paths that cannot silently acquire create authority or recursive delegation.

Do not introduce a second scope-to-board map or assume atomicity across Git and GitHub.

**Depends on:** AP-1 amended contract; AP-3's shared CAS and writer-epoch boundary; existing declared-transitions safe-send and board-provisioning contracts.

**Focused proof:** Two independent homes with separate bindings files race against one counting fake provider. Exercise the same request, different operation IDs for the same binding, conflicting content under one ID, and independent unsafe send stores. Drop the create response before recording confirmation; interrupt after confirmation but before binding publication; restart from the other home. Require exactly one verified issue or an explicit hold with the next check named. Prove adoption and boardless paths make zero create calls, and changed parent authority cannot publish a stale target.

**Blocks:** Yes — the new authority and board-creation boundary is part of RS1, not a detail to discover during managed writes.

## Finding 4. Use the RT-2 inventory contract and make live/offline selection real

**Outcome:** The operator's live inspection reaches the selected read-only inventory port when configured, while offline inspection cannot invoke a provider. Both use RT-2's existing coverage and reconciliation semantics, not a parallel provider protocol.

**Route:** X — AP-2 correction with Fleet/P4 port agreement; retain AP-4's separate host-operation work.

**Scope:** `otto/runtime/appointments.py:181–317,847–873`; `otto/cli/appointments.py:29–62`; `otto/bootstrap/ports.py:159–162`; `otto/hosts/worker_inventory.py:1–37`; `tests/test_role_appointments_inspect.py`, OfflineTests and ProviderInventoryTests.

The merged CLI forwards `live=True` but no transport or live observation source. Bootstrap supplies only the runtime module. Consequently, the shipped `--live` path falls through to `NoObservations`, whose reason says it was read offline. There is no configured live CLI path demonstrated by the handler tests.

The opposite boundary is also porous: a caller can pass `observations=ProviderInventory(transport)` with `live=False`; `_facts` invokes `source.observe(...)` unconditionally. The documented zero-provider-call guarantee therefore does not hold for all accepted library inputs.

Finally, the new `fetch_page` protocol and last-page reread are not RT-2's existing inventory contract. RT-2 reconciles the durable launch ledger to provider resources **and provider resources back to the ledger**, using the existing paginated/described listing, operation/attempt/generation identity, coverage and unresolved state. Rereading the last page is not that second direction. The custom reader can even accept a boundary reread with unchanged machine IDs but changed completeness or a newly present next cursor.

Use the existing approved inventory/readback seam through bootstrap or an agreed read-only adapter. Keep cached observations distinct from a live provider capability. An unavailable live capability should produce an explicit unavailable/unknown result and next action, not silently impersonate offline success. Do not change `deploy/aws/**` under this card.

**Depends on:** Fleet's RT-2 contract and P4's provider-port boundary. No paid qualification or AP-D2 authorization is needed for the offline proof.

**Focused proof:** Exercise the actual command parser and dispatch against a counting fake RT-2 adapter. Demonstrate offline list and inspect make zero calls, including when a live-capable source is supplied; live reaches the adapter; unavailable live configuration is explicit. Cover missing and changed pages, failed descriptions, retained unresolved operations, foreign resources and ambiguous matches. The read-only inspection must not persist sweep state or initiate provider mutations.

**Blocks:** Yes — AP-2's explicit fleet-boundary and live/offline acceptance criteria are not met.

## Finding 5. Preserve fleet ambiguity, allocation ownership and retained costs

**Outcome:** Inspection never hides an unmatched machine, assigns a machine to an unrelated role, or represents a retained or uncertain allocation as released.

**Route:** X — AP-2 projection correction; AP-4/AP-6 consume the corrected contract.

**Scope:** `otto/runtime/appointments.py:626–710,749–839,1000–1015,1111–1117,1178–1196`; plan, Machine choice and cleanup; RT-2 reconciliation contract.

`_machine_of` takes the first machine with matching workspace and target and allows an empty role to match any role. `_provider_only` removes every machine with matching workspace and target, without checking role, allocation, operation, attempt or generation. Therefore:

- A different-role machine with the same workspace and target can disappear from both the appointment row and the provider-only list.
- Two machines matching one apparent slot can collapse into one displayed machine with the other hidden.
- Multiple historical appointments can appear to share the same current machine.
- Inspecting one appointment can label machines belonging to other known appointments as provider-only because the reverse join is performed against just the inspected row.
- The human list's observed-machine count counts only provider-only rows, not all observed machines.

Separately, `_cleanup_for` calls `stopped`, `gone` and `terminated` alike `released`. Stopping retains storage; absence or an unverified “gone” state is not an allocation-release receipt. A completed job yields advice to dispose of the host without establishing allocation origin, exclusivity, generation, disposal policy or whether that job was only an attempt in a continuing role.

Join by verified allocation and operation identity, surface unmatched and ambiguous evidence, and distinguish job completion, host power state, allocation release and outstanding storage/cost. When ownership or policy is unavailable, the safe next action is reconciliation, not disposal.

**Depends on:** Finding 4; AP-1's separate appointment/allocation fences. AP-4 and AP-6 retain responsibility for enforcement and actual cleanup.

**Focused proof:** Same workspace/target with different roles; two provider resources for one operation; predecessor and successor with different allocations; a foreign or unowned machine; an independently provisioned or shared host; a completed task on a running host; a stopped host retaining disk; and an unconfirmed missing host. Assert no resource disappears, ambiguous ownership is explicit, and no release or disposal authority is inferred from job or host state alone.

**Blocks:** Yes — a misleading fleet projection defeats the required read-only safety rehearsal.

## Finding 6. Make public projections and refusals opaque end to end

**Outcome:** Neither successful output nor refusal output publishes raw private bindings, machine identifiers, credentials or arbitrary evidence text.

**Route:** N — AP-2 output-contract correction.

**Scope:** `otto/runtime/appointments.py:323–344,368–480,552–581,658–674,713–746,768–799,939–943`; `otto/cli/appointments.py:58–77`; `tests/test_role_appointments_inspect.py`, RedactionTests and RefusalTests.

The successful payload hashes the designated machine identifier and allocation payload, but other fields pass through arbitrary source values: for example `assignment.binding`, session and lease references, claimant, job, record-provided state, and some evidence references. The credential-pattern pass does not turn arbitrary private identifiers into opaque references. A machine identifier placed in a session or lease field need not match any credential pattern.

The refusal path is more direct: malformed timestamps, schema values, record keys and unknown references are interpolated into exceptions. The CLI prints `str(exc)` directly, bypassing the successful payload's redaction pass. A credential-shaped value in an invalid timestamp or unknown reference can therefore be echoed in text and JSON.

Use an explicit public field/value contract. Keep intended public role, scope and project facts readable, but publish restricted identifiers through opaque references, validate status values rather than copying arbitrary prose, and use safe refusal diagnostics that do not echo offending private values.

**Depends on:** AP-1's public/private evidence boundary.

**Focused proof:** Plant credential-shaped values and machine IDs in successful records, optional evidence fields, provider metadata, invalid timestamps, unknown references and malformed keys. Check list, inspect, text, JSON and typed refusal streams. Require useful diagnostics with no private value present.

**Blocks:** Yes — the project explicitly requires opaque public evidence, including the inspector consumed by other surfaces.

## Finding 7. Complete the amended declaration preview and inspection contract

**Outcome:** AP-1 supplies a concrete, read-only declaration preview specification and fixture that AP-3a can implement without inventing a second declaration vocabulary.

**Route:** S — small AP-1 contract/fixture correction; AP-3a owns implementation.

**Scope:** `tasks.md`, AP-1 focused proof; `plan.md`, operator-action table; `evidence/ap1.md`, interface 0; `evidence/fixtures.py`.

The amended AP-1 row requires a preview of the exact declaration, required binding, board mode, parent authority, effective check-ins and every blocker, with inspection reporting the same facts. The AP-1 specification names preview/apply but does not pin that concrete result or refusal shape. The fixture's `declare()` mutates its dictionary and has no preview path, blocker aggregation, effective-check-in input or parent-authority validation. AP-2's declaration reference is not a substitute for that preview.

Specify a shared resolved declaration result with the proposed change, verified existing state, independently sourced effective schedule, parent permission, board disposition and actionable blockers. Add a pure preview example. Do not implement schedule inheritance here or wait for URS-2 to define the launch handoff.

**Depends on:** The 31 December amendment, Finding 1 and the agreed URS binding handoff.

**Focused proof:** Preview create, adopt and boardless bindings, a permitted existing child, a forbidden delegation, an undeclared role and missing/ambiguous required inputs. Demonstrate that a preview changes no declaration, board, send record, grant or appointment, and that inspection agrees on resolved facts and blockers.

**Blocks:** Yes — the amended AP-1 prerequisite is not yet specified to its own acceptance criteria.

## Finding 8. Move inspection under the single role command surface

**Outcome:** The shipped operator interface follows the amended plan: `otto role list` and `otto role inspect`, with declaration and subsequent lifecycle actions on that same surface. No parallel `otto appointments` family remains.

**Route:** N — serialized CLI correction owned by AP-3a, before AP-5 joins launch.

**Scope:** `plan.md:37`; `inputs.md:9`; `otto/bootstrap/command_tree.py:41–47,1008–1034`; `otto/cli/__init__.py:89,427–429`; `otto/cli/appointments.py`; `tests/test_cli_flag_allowlist.py:95–97`; focused CLI tests and operator-facing help.

**Ruling:** Migrate, do not retain a parallel alias. The amendment explicitly disallows a second `appointments` command family. The Lead's clearance to edit the reserved dispatch sites establishes path custody, not a change to the operator contract.

The smallest correction is to retain the runtime projection and bootstrap port, move the two parser leaves and dispatch beneath the one `role` surface established by AP-3a, preserve useful ID/slot lookup as unambiguous selectors, and support the planned role-oriented inspection form. Update pack selection, help, flag allowlist and CLI fixtures in the same serialized change. There is no demonstrated released compatibility obligation requiring a second top-level family. AP-5 owns custom-role launch resolution, not a second inspection parser.

The injected handler/port direction itself is appropriate under the cited strata rules. No architectural rewrite or direct CLI-to-runtime import is warranted.

**Depends on:** AP-3a's declaration surface and reconciliation of the existing `#1222` path reservation. Agree the public spelling before AP-3; land the parser migration with AP-3a.

**Focused proof:** Run the actual parser and facade for `role list`, `role inspect`, JSON, invalid and ambiguous references, and selected-pack help. Verify CLI/library result parity, absence of the parallel top-level family and zero writes on inspection. Preserve valid unrelated launch and claim calls.

**Blocks:** Yes — blocking for the amended public surface and AP-3a/AP-5 integration. The mechanical parser move need not precede an otherwise corrected internal AP-3 implementation.

## Finding 9. Correct the AP-2 evidence record

**Outcome:** The evidence accurately describes the merged branch, the cleared path exception and the limits of its proof.

**Route:** N — small record/document fix only; AP-2 evidence owner.

**Scope:** `dev/projects/role-appointments/evidence/ap-2-inspect.md`, especially the paragraph following the `tests.test_cli` import failure, “The CLI wiring — cleared by the Lead and landed,” and “Path reservations — what this branch did not touch.”

**Ruling:** Confirmed contradiction. The merged diff adds the handler import and dispatch in `otto/cli/__init__.py`, the parser in `otto/bootstrap/command_tree.py`, the runtime port and the allowlist entries. The evidence describes that wiring correctly earlier, then says the reserved CLI file was untouched and that no parser entry or dispatch line was added. The earlier test-environment paragraph repeats the no-parser/no-dispatch assertion.

Remove those stale assertions in both places. Record `otto/cli/__init__.py` as the explicitly cleared, limited exception and retain the genuinely untouched reservations. Keep the historical account of the merged `appointments` wiring distinct from the subsequent role-surface correction. Do not rewrite history as though the AP-2 merge already used `otto role`.

The focused CLI tests invoke the handler directly with a constructed namespace, so distinguish that proof from end-to-end parser/console dispatch. Likewise, describe the fake inventory proof as a custom injected seam until Finding 4 is resolved.

**Depends on:** The merged #1363 diff; no code dependency.

**Focused proof:** Compare the corrected evidence against `ebd99bb2`'s first-parent diff and the actual test entry points. No new runtime test or separate code card is necessary for this record correction.

**Blocks:** No — documentary inconsistency, not a separate execution-safety defect.

## Finding 10. Establish the promised common projection for Pulse and the directory

**Outcome:** CLI, Pulse and directory consumers use the same appointment interpretation, or the project explicitly records the outstanding integration and its owning card rather than claiming that it already exists.

**Route:** X — AP-2 consumer integration and proof.

**Scope:** `tasks.md`, AP-2 result; `otto/runtime/appointments.py:3–6,1219–1221`; `otto/runtime/directory.py`; Pulse composition boundary and consumer tests.

The runtime module says the CLI, Pulse and generated Contact Directory all render the same payload. At this revision the new projection is wired through the CLI port, but I found no corresponding Pulse or directory consumer of the new projection. The focused tests exercise its own renderers and handler, not those consumers.

Use one shared projection through the existing public boundaries. Do not copy permission, assignment resolution or cleanup rules into either consumer. Ensure the shared payload is safe before publishing it more widely.

**Depends on:** Findings 1, 2, 5 and 6; coordination with the existing Pulse and directory owners.

**Focused proof:** Feed the same pre-appointment, held, superseded, unbound, incomplete-inventory and cleanup-pending cases through all three readers. Verify equivalent identities, reason, permission and next safe action, with no provider calls in offline mode or additional writes.

**Blocks:** No for the internal AP-3 protocol; yes for claiming the AP-2 common-consumer outcome complete.

## Disposition of the required adversarial challenges

| Challenge | Independent assessment |
| --- | --- |
| Simultaneous manual and scheduled launches | AP-1's one-document conditional reservation before spend is the correct arbitration point. The losing controller must reread and return the existing reservation or holder, never provision independently. AP-3/AP-5 still owe the two-home race proof; AP-2 must first stop treating independent local claims as globally current. |
| Concurrent declaration and board create | Not sufficiently settled. A local bindings lock plus clone-local operation stores does not serialize two controllers. Finding 3 is blocking. |
| Lost claim acknowledgment | AP-1 correctly separates immutable original receipt from current permission. A predecessor's replay must never return a successor as the original claimant or restore predecessor authority. The fixture is a model, not a demonstrated CAS/restart proof. |
| Lost board-create or provider acknowledgment | Intent and reconciliation by the original operation are correct. A confirmation gap is a hold, not a fresh create. The declaration fixture does not yet exercise the pre-receipt uncertainty window, and the delivered inventory reader cannot establish the required ledger reconciliation. |
| Old client after cutover | AP-1 M2/M3 and R1–R3 correctly require fencing legacy credentials, issuers, execution paths and queues, and prohibit restoring an unrepresentable legacy projection. A writer epoch in a new document alone cannot stop an old client that ignores it. AP-3/AP-8 must demonstrate rejection at the consequential effect boundary, including old wake and broker paths. If any independently usable legacy authority remains, adoption and reversal stay paused. |
| Fleet and cleanup | Keep AW-3's four task calls, separate guarded host operations, independent provider readback and allocation-generation enforcement. No task completion proves host exit. No stopped host proves storage release. No local, independently owned, shared or adopted resource gains disposal authority from appointment closure. Findings 4 and 5 prevent treating the present reader as that proof. |

## Gate decision

**RS1 is HOLD, round 1 of 1 consumed.** Record the findings through the project’s established task and review process. This verdict does not authorize another RS1 round, managed writes, a replacement deployment or a live qualification.

Resolve the blocking ownership, declaration and inspection contracts before admitting managed writers. Preserve AP-3a's ownership of the role surface and board join, AP-5's ownership of B2, URS's schedule ownership, P4's controller boundary and Fleet's provider enforcement. AP-D2, production rollout, live AWS qualification and all existing upstream holds remain unchanged.


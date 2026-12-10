# RS1 round 1 — Declared transitions contract review

**Verdict: HOLD.** Five blocking findings and one non-blocking specification clarification follow. The fixed vocabulary and local-policy boundary are sound, but the authority, row-write, retry and Marketing selection/window contracts need the bounded corrections below before their dependent work is accepted.

**Reviewer:** transitions-dispatch-DT-RS1, an independent report-only ChatGPT review chat, route S / Pro; wrote none of the project work.  
**Date:** 10 December 2026.  
**Review budget:** RS1 round 1 of 1. This report does not add a review round.  
**Repository:** banodoco/otto.  
**Reviewed branch/range:** `project/declared-transitions`, base `737ceadf7a0b139d3eed51942d23de548d83f7f8` through head `d43f9cd16d60a4f0b2a7d6f7b6f959bb258746ca`.  
**Report branch:** `review/declared-transitions/RS1`, cut from that exact head.  
**Authority:** [dispatcher REVIEW](https://github.com/banodoco/otto/issues/131#issuecomment-7573666562), following [orchestrator GO](https://github.com/banodoco/otto/issues/131#issuecomment-7573471300), the lane brief and the Otto execution bootstrap. The pinned research/review and sense-check procedures were read at astrid-dev `16146226611552b125b227b1c8d9b9d4ae3624bc`.

## Review basis and proof limits

I read the [plan's outcome and Completion](https://github.com/banodoco/otto/blob/d43f9cd16d60a4f0b2a7d6f7b6f959bb258746ca/dev/projects/declared-transitions/plan.md), [inputs](https://github.com/banodoco/otto/blob/d43f9cd16d60a4f0b2a7d6f7b6f959bb258746ca/dev/projects/declared-transitions/inputs.md), every [task row](https://github.com/banodoco/otto/blob/d43f9cd16d60a4f0b2a7d6f7b6f959bb258746ca/dev/projects/declared-transitions/tasks.md), both earlier sense-check reports and their recorded dispositions, the full [DT-1 contract](https://github.com/banodoco/otto/blob/d43f9cd16d60a4f0b2a7d6f7b6f959bb258746ca/dev/projects/declared-transitions/contract.md) and [inventory/evidence](https://github.com/banodoco/otto/blob/d43f9cd16d60a4f0b2a7d6f7b6f959bb258746ca/dev/projects/declared-transitions/evidence/dt-1.md), then the complete added-file diff. The amended DT-1 row asks for four specimens, so this review covers `task-claim`, `task-close`, `task-accept` and `campaign-launch`, despite RS1's retained wording “two worked declarations.”

The comparison confirms one commit directly parented by the requested base and exactly two added files: `contract.md` (691 lines) and `evidence/dt-1.md` (419 lines). Both complete patches match the pinned file readbacks. No implementation changed in the reviewed range.

DT-1 is the completed card represented by that range. Its [READY-PROOF](https://github.com/banodoco/otto/issues/131#issuecomment-7572643389) claims source/document checks and explicitly leaves runtime execution to later cards. The dispatcher's [MERGED receipt](https://github.com/banodoco/otto/issues/131#issuecomment-7573157559) records source-built, installed and pinned-source skills-build/check results on the task and merged identity. I read that receipt; I did not rerun those commands or treat structural checks as proof of the future engine. Later DT-M1 activity on the board is outside this review's immutable range.

The load-bearing source checks use the contract's own pins:

| Source | Identity and use |
| --- | --- |
| Otto | `72bb074507fc07faac59c135bf8312bc2aa12484`: existing transition runner and row writer. The row-writer blob also matches the reviewed project's base. |
| astrid-dev | `379d61682c0dcaa710fa494f2bd4dafb3a8e419a`: accept guards, forward-merge call sites, ref-effect order and recovery. |
| Astrid Marketing | `ff9a8107951c5619404c9fd6dac80c02191f2b08`: Posts shape/checks and the exact-publication approval procedure. |

This is a contract/source review. Failure cases below are reasoned traces and specified future fixtures, not claimed executed tests. No astrid-dev command, Otto runtime check, consumer module, product test or provider send was run in this review. Read-only parallel fact gathering supported the review; I checked the cited claims and retain the verdict. Only this report is a repository change.

## Finding 1. Define the authority requirement when the authority block is absent

**What is wrong.** The closed schema explicitly makes `authority` optional and says there are no default actors/roles; only the examples require it. A state reader is also optional, and a built-ins-only directory needs no adapter. There is no rule requiring an equivalent authority guard, or saying that omission refuses. Compare [contract lines 71, 85–100](https://github.com/banodoco/otto/blob/d43f9cd16d60a4f0b2a7d6f7b6f959bb258746ca/dev/projects/declared-transitions/contract.md#L71) with the [plan's requirement that each command declare its recorded permitted role](https://github.com/banodoco/otto/blob/d43f9cd16d60a4f0b2a7d6f7b6f959bb258746ca/dev/projects/declared-transitions/plan.md#L21) and [Completion 1's over-authority refusal](https://github.com/banodoco/otto/blob/d43f9cd16d60a4f0b2a7d6f7b6f959bb258746ca/dev/projects/declared-transitions/plan.md#L122).

The inherited runner does not supply an omitted global authority check: [`Transition.guards` defaults to an empty tuple](https://github.com/banodoco/otto/blob/72bb074507fc07faac59c135bf8312bc2aa12484/otto/transitions.py#L111), and [`run_transition` proceeds to effects when the supplied guards produce no refusal](https://github.com/banodoco/otto/blob/72bb074507fc07faac59c135bf8312bc2aa12484/otto/transitions.py#L211). The proposed execution order and public scope paragraph state the intention to check authority, but do not define the absent-authority case ([contract lines 181, 676–688](https://github.com/banodoco/otto/blob/d43f9cd16d60a4f0b2a7d6f7b6f959bb258746ca/dev/projects/declared-transitions/contract.md#L179)).

**Failure case and impact.** A valid new declaration binds a record, uses `set-field`, and omits both `[authority]` and an authority predicate. All four specimens avoid this case, so their reference audit cannot decide it. DT-2 must choose whether to allow the write, refuse it or invent a default role. That consequential choice belongs in this contract. This finding concerns the new declaration boundary; it is not a request for session authentication or to tighten all legacy Python transitions.

**Smallest correction.** Make explicit recorded authority mandatory for effectful declarations. The narrow default is a required `authority` block whenever effects are declared, including a factory that might return an empty tuple at runtime. If a local guard is to be an equivalent, specify how the declaration identifies that authority check and how validation requires it; an arbitrary optional predicate is not an implicit substitute. Missing or unresolved authority must produce a located zero-effect refusal. State separately whether an effect-free inspection command is exempt, and preserve legacy invocation behavior.

**Task card**

- **Outcome:** An effectful declaration cannot silently omit its authority prerequisite; missing authority and an actor outside the recorded permission have defined refusing outcomes.
- **Route:** N — make the plan's existing authority requirement explicit with the narrow default above; no new authority model.
- **Scope:** Project `contract.md` §3.2, execution/compatibility and public-contract handoff, plus the corresponding DT-2 fixture requirement in project evidence/tasks. No permission grants or consumer record changes. DT-2 owns implementation.
- **Depends on:** DT-1 at the reviewed head.
- **Focused proof:** Read back minimal declarations for missing authority, wrong/missing actor, valid recorded actor and the chosen effect-free case. The first two must have zero writes/posts. If a local-guard equivalent is retained, pin the same outcomes for it. DT-2 executes those exact fixtures while structural discovery remains callback-free and unrelated legacy commands retain their behavior.
- **Blocks:** **Yes — RS1's authority contract and DT-2.**

## Finding 2. Assign the composite-row extension to the existing row writer

**What is wrong.** The contract promises a uniquely selected table, optional section, composite immutable keys and a relevant-input check at apply ([§4.1, lines 123–129](https://github.com/banodoco/otto/blob/d43f9cd16d60a4f0b2a7d6f7b6f959bb258746ca/dev/projects/declared-transitions/contract.md#L121)). It simultaneously requires `update-row` to reuse the existing row writer with no second implementation ([§2, lines 46–51](https://github.com/banodoco/otto/blob/d43f9cd16d60a4f0b2a7d6f7b6f959bb258746ca/dev/projects/declared-transitions/contract.md#L43)). The Marketing specimen uses three-column keys ([lines 535–551](https://github.com/banodoco/otto/blob/d43f9cd16d60a4f0b2a7d6f7b6f959bb258746ca/dev/projects/declared-transitions/contract.md#L535)).

The existing [`update_table_row` / `_row_effect`](https://github.com/banodoco/otto/blob/72bb074507fc07faac59c135bf8312bc2aa12484/otto/effects.py#L174) accepts one `key_column`, searches all same-header tables and compares one cell to the key. It has no section/table selector or compound key. The selected-cell transform also has no invocation-snapshot parameter. Its source is unchanged between the project base and the contract's source pin: blob `ce745b6bcd9d2d33a4950181e211df9c152cf440`.

Neither [DT-2 nor DT-3a's permitted scope](https://github.com/banodoco/otto/blob/d43f9cd16d60a4f0b2a7d6f7b6f959bb258746ca/dev/projects/declared-transitions/tasks.md#L20) includes `otto/effects.py`; DT-3a names the new `otto/builtins.py` and tests. The contract does not assign the necessary existing-writer extension.

**Failure case and impact.** A valid package Posts table can have all four rows below, with the remaining columns valid:

| Deliverable | Channel | Planned |
| --- | --- | --- |
| creative-work | scratch-x | 2026-12-11 |
| creative-work | scratch-discord | 2026-12-11 |
| making-of | scratch-x | 2026-12-11 |
| making-of | scratch-discord | 2026-12-11 |

Take Status as approved, Approved by as POM and Link as an em dash in all four rows. Each promised tuple key is unique; every individual column value repeats. No existing single-column selector can update exactly the requested tuple. A thin wrapper cannot satisfy this case through the documented API. The author must obtain an adjacent scope change, duplicate row-write logic despite the reuse requirement, or reject an allowed record. Same-header tables in different sections expose the corresponding table-selection gap.

**Smallest correction.** Assign the bounded extension of the shared row-writing seam to DT-3a, include its exact symbols and tests in that card, and reserve them against other lanes. Define how the declared-binding path supplies table identity, compound key and expected relevant values while existing single-key/task-ID calls retain their behavior. Reuse the current byte-preserving writer; do not make a parallel writer in `builtins.py`. This is the contract's already-promised per-target protection, not a revival of excluded whole-checkout concurrency work.

**Task card**

- **Outcome:** Composite and section-scoped row bindings can perform their promised writes through one explicitly owned writer.
- **Route:** N — bounded seam/scoping completion against the selected contract.
- **Scope:** Project contract's reuse and implementation handoff, DT-3a's exact scope and proof, and its evidence. The later implementation may extend `otto/effects.py::_row_effect`, `update_table_row` or one shared successor helper, with `otto/builtins.py` and focused effects/binding tests. Reserve the actual symbols before that implementation.
- **Depends on:** DT-1 for the contract correction; the implementation remains after DT-2 under DT-3a.
- **Focused proof:** A worked trace and later focused fixture update one row in the four-row table; select one of two same-header tables by section; refuse a duplicate tuple or intervening relevant-cell edit; preserve unrelated bytes, spacing and line endings. Existing single-key/task-ID effect tests stay green.
- **Blocks:** **Yes — RS1's row-binding handoff, DT-3a and the Marketing trial.** Settle ownership before the binding implementation relies on the existing seam.

## Finding 3. Define retry after an individual forward merge has already applied

**What is wrong.** [Contract line 498](https://github.com/banodoco/otto/blob/d43f9cd16d60a4f0b2a7d6f7b6f959bb258746ca/dev/projects/declared-transitions/contract.md#L498) promises that a second-repository failure leaves the first result visible and that a fresh invocation resumes by actual ref identity. The same paragraph requires retaining the current exact two-parent forward-merge checks.

At the pinned Dev source, those rules do not admit that retry:

- The primary [call at lines 4460–4470](https://github.com/banodoco/astrid-dev/blob/379d61682c0dcaa710fa494f2bd4dafb3a8e419a/scripts/otto_dev.py#L4460) invokes `_dev_accept_forward` before containment/no-op handling whenever `--forward-merge` is supplied.
- The [additional-repository call at lines 4769–4777](https://github.com/banodoco/astrid-dev/blob/379d61682c0dcaa710fa494f2bd4dafb3a8e419a/scripts/otto_dev.py#L4769) does the same for `--also-forward`.
- [Lines 4662 and 4684–4690](https://github.com/banodoco/astrid-dev/blob/379d61682c0dcaa710fa494f2bd4dafb3a8e419a/scripts/otto_dev.py#L4662) require the forward merge's first parent to equal the **current** plan tip.
- The early completed-card return at [4351–4356](https://github.com/banodoco/astrid-dev/blob/379d61682c0dcaa710fa494f2bd4dafb3a8e419a/scripts/otto_dev.py#L4351) needs a closed row. [Effects 4945–4950](https://github.com/banodoco/astrid-dev/blob/379d61682c0dcaa710fa494f2bd4dafb3a8e419a/scripts/otto_dev.py#L4945) advance every ref before closing that row.

**Failure case and impact.** Repository A advances from P to the approved forward merge M. Repository B's ref write fails; the task row remains open. The identical fresh invocation now reads A's tip as M and compares `first_parent(M)` with M. The guard refuses before A's idempotent effect can no-op and before B can finish. Preserving that check unchanged and promising the stated recovery are incompatible. This is separate from the deliberately recorded strict-evidence divergences DIV-1–5.

**Smallest correction.** Specify the exact already-applied branch in the local state/proof contract. A pending member has current tip equal to M's verified first parent. An already-applied member has current tip equal to the exact approved M and must still verify the repository, M's two-parent topology, the READY-PROOF second parent and the required proof on M. The latter is complete without another ref write. Unrecognized or divergent tips remain refusing; do not introduce a blanket descendant exemption. Record any affected assertion reconciliation with the authorized DT-5 owner.

**Task card**

- **Outcome:** A fresh invocation resumes an approved multi-repository forward operation after any member has already reached its exact target.
- **Route:** X — cross-repository guard/effect ordering and restart semantics, including avoiding a broader ancestry waiver.
- **Scope:** Contract §8.3, `dev.card-state` / `dev.accept-proof` / fast-forward registry responsibilities, the corresponding inventory note and DT-5 proof handoff. Consumer implementation and assertion changes stay with the authorized DT-5 owner; this correction grants no astrid-dev landing.
- **Depends on:** DT-1. DT-5 execution retains its existing prerequisites and owner landing hold.
- **Focused proof:** A two-repository state trace: A reaches M, B fails, row remains open, identical fresh invocation writes nothing to A, finishes B and closes/posts once. Repeat with the already-applied member supplied through `--also-forward`. Keep wrong second-parent, wrong proof and divergent-tip negatives. The contract card supplies the trace; DT-5 executes it.
- **Blocks:** **Yes — RS1's accept/recovery contract and DT-5.**

## Finding 4. Bind the launch timezone to the authorized window

**What is wrong.** The Marketing command exposes unrestricted caller input `--timezone`, defaulting to `Europe/Berlin` ([line 517](https://github.com/banodoco/otto/blob/d43f9cd16d60a4f0b2a7d6f7b6f959bb258746ca/dev/projects/declared-transitions/contract.md#L517)). [Line 502](https://github.com/banodoco/otto/blob/d43f9cd16d60a4f0b2a7d6f7b6f959bb258746ca/dev/projects/declared-transitions/contract.md#L502) says the reader binds each operation to the approval's date/window and this timezone, and the [SendSpec manifest](https://github.com/banodoco/otto/blob/d43f9cd16d60a4f0b2a7d6f7b6f959bb258746ca/dev/projects/declared-transitions/contract.md#L638) carries timezone. However, no rule requires the caller's timezone to equal fixed or recorded approved policy. The immutable operation tuple at [line 193](https://github.com/banodoco/otto/blob/d43f9cd16d60a4f0b2a7d6f7b6f959bb258746ca/dev/projects/declared-transitions/contract.md#L193) names provider, content/version, target, poster and approval identity without explicitly fixing the window/timezone interpretation. The send-time weekday checks at [197–199](https://github.com/banodoco/otto/blob/d43f9cd16d60a4f0b2a7d6f7b6f959bb258746ca/dev/projects/declared-transitions/contract.md#L197) do not close that omission.

This is an unresolved authorization-window binding, not a claim that an implemented sender has already violated it. The existing Marketing [approval procedure](https://github.com/banodoco/astrid-marketing/blob/ff9a8107951c5619404c9fd6dac80c02191f2b08/agent/roles/producer/review-content.md#L26) requires the exact approved date as well as item/version/account; the earlier accepted midnight correction requires one governing launch timezone.

**Failure case and impact.** The intended Friday launch uses Europe/Berlin and planned date 2026-12-11. Discord confirms before Berlin midnight. After midnight there, a retry of the pending X operation uses the same planned date but `--timezone America/Los_Angeles`, where it is still Friday. Merely checking the approved calendar date and weekday in the caller's newly selected timezone can pass. The mandated midnight refusal would depend on an unstated policy equality check.

**Smallest correction.** Choose one authoritative timezone/window for the operation: fixed declaration policy or recorded approval policy. If the flag remains, require equality with that policy rather than letting it redefine the window. Include that interpretation in immutable operation comparison and the before-send check, including fresh-process retry. The Friday rule and this policy remain local to Marketing; no new Otto time primitive is needed.

**Task card**

- **Outcome:** Callers and retries cannot change the approved launch window by selecting a different timezone.
- **Route:** N — bounded clarification using the existing local policy and SendSpec fields.
- **Scope:** Project contract §7.1, the Marketing specimen, local registry manifest and DT-6 proof handoff. No new core time guard, credentials or live-record edits.
- **Depends on:** DT-1.
- **Focused proof:** Readback fixtures for a different timezone on the first attempt and for pending X retried after Berlin midnight with a timezone still on Friday. Both refuse before a new send. Same-policy reconciliation on Saturday still records confirmed results without sending. DT-6 executes those fixtures with its injected clock.
- **Blocks:** **Yes — RS1's Marketing consent/window contract and DT-6.**

## Finding 5. Require separate post rows and provider-compatible destinations

**What is wrong.** The Marketing specimen takes two unrestricted channel strings ([lines 514–515](https://github.com/banodoco/otto/blob/d43f9cd16d60a4f0b2a7d6f7b6f959bb258746ca/dev/projects/declared-transitions/contract.md#L514)). Its two row keys differ only in those arguments ([535–551](https://github.com/banodoco/otto/blob/d43f9cd16d60a4f0b2a7d6f7b6f959bb258746ca/dev/projects/declared-transitions/contract.md#L535)). Each binding must resolve one row, but uniqueness within each lookup does not require the two handles to identify different rows.

The required local prerequisites say targets must correspond to the bound rows, but do not specify distinct selected row identities or compatibility between a channel's provider/platform and the named Discord/X adapter ([638–640](https://github.com/banodoco/otto/blob/d43f9cd16d60a4f0b2a7d6f7b6f959bb258746ca/dev/projects/declared-transitions/contract.md#L638)). The existing checks do not supply those conditions: [Marketing's Posts check](https://github.com/banodoco/astrid-marketing/blob/ff9a8107951c5619404c9fd6dac80c02191f2b08/scripts/workspace.py#L173) checks membership/date/status/approval/link shape; [its fields check](https://github.com/banodoco/astrid-marketing/blob/ff9a8107951c5619404c9fd6dac80c02191f2b08/scripts/workspace.py#L200) requires Platform but does not validate this transport selection.

**Failure case and impact.** Supplying the same channel for both arguments makes both valid unique-row bindings select the same physical Posts row. The two record effects then target the same Status/Link cells ([590, 602](https://github.com/banodoco/otto/blob/d43f9cd16d60a4f0b2a7d6f7b6f959bb258746ca/dev/projects/declared-transitions/contract.md#L586)); activation depends on both completion IDs ([608](https://github.com/banodoco/otto/blob/d43f9cd16d60a4f0b2a7d6f7b6f959bb258746ca/dev/projects/declared-transitions/contract.md#L604)), not on distinct row identities. Without an explicit local prerequisite, an implementer may reject this through an incidental adapter check, alias two operations to one completion, or overwrite one confirmed link with the other. The positive fixture's statement that it has two uniquely keyed rows does not define the invalid invocation's required refusal.

**Smallest correction.** Require the selected Discord and X operations to map to distinct stable post-row identities and compatible channel/provider identities. Reject alias selections, wrong platforms and mismatched operation-to-row assignments during initial prerequisite validation, before either send. Keep those provider-specific checks in `marketing.launch-prerequisites` and its reader, not Otto core.

**Task card**

- **Outcome:** Each required send has its own correctly typed destination and Posts row, so one row cannot satisfy two required recordings.
- **Route:** N — bounded local-rule and fixture completion.
- **Scope:** Project contract's Marketing prerequisites, SendSpec-to-row mapping and DT-6 proof handoff. No generic provider vocabulary or live Marketing migration.
- **Depends on:** DT-1. Execution remains part of DT-6 after its existing dependencies.
- **Focused proof:** Equal channel arguments, swapped provider channels and a channel with the wrong Platform each refuse with zero sends and zero row/activation changes. The ordinary two-distinct-channel case still records both confirmed links before activation. State expected outcomes in the contract and execute them in DT-6's disposable fake-transport fixture.
- **Blocks:** **Yes — RS1's Marketing binding contract and DT-6.**

## Finding 6. Complete the append-row target signature

**What is missing.** [The admitted `append-row` operation](https://github.com/banodoco/otto/blob/d43f9cd16d60a4f0b2a7d6f7b6f959bb258746ca/dev/projects/declared-transitions/contract.md#L49) must create an absent key and no-op on identical retry. Yet the closed binding set contains only `record` and `row` ([line 91](https://github.com/banodoco/otto/blob/d43f9cd16d60a4f0b2a7d6f7b6f959bb258746ca/dev/projects/declared-transitions/contract.md#L91)), and a row binding requires one existing matching row ([line 125](https://github.com/banodoco/otto/blob/d43f9cd16d60a4f0b2a7d6f7b6f959bb258746ca/dev/projects/declared-transitions/contract.md#L125)). No specimen exercises append, and no typed `append-row` input signature says how an existing owner record identifies the target table and the key that is not there yet.

**Impact and limit.** The behavior and its independent authored use are justified; this is not a proposal to drop append or add a new selector language. The missing input shape is a small implementation handoff choice. It does not invalidate the four currently worked declarations, so it need not hold RS1 independently, but it should be fixed in the admitted-built-ins work rather than silently presented as an already complete version-1 API.

**Smallest correction.** Specify `append-row` inputs using an existing owner RecordHandle plus contained file/section, exact header, immutable key columns and a fully supplied row. A new binding kind is unnecessary. Pin absent-key insertion, identical retry, conflicting existing content, duplicate table/key and changed-target outcomes, and include one complete declaration fragment.

**Task card**

- **Outcome:** An author can name and preflight a uniquely selected table before the row to be appended exists.
- **Route:** N — bounded completion of an admitted operation.
- **Scope:** Project contract's built-in parameter definition and one worked append fragment, with corresponding DT-3a evidence/proof. No broader language or policy addition.
- **Depends on:** DT-1; it can be folded into DT-3a after DT-2.
- **Focused proof:** Structural/type readback of an initially absent-key declaration, followed in DT-3a by insert, identical retry, conflicting-content, duplicate-table/key and changed-target cases.
- **Blocks:** **No — non-blocking for this RS1 stop.** Include it before claiming the admitted `append-row` surface complete.

## Boundaries accepted and disposition guidance

The following parts need no new design task from this review:

- **Minimality and policy ownership:** Fixed ValueRefs and named trusted rules keep Dev evidence, closed-line/review/release policy, format validation, Friday logic and provider implementations local. The admission list does not quietly import those policies into Otto.
- **Shared state and failure reporting:** One invocation reader, explicit unknown values, independent guard aggregation and narrow live effect rechecks are distinguished. A fix cannot manufacture proof or authority.
- **Compatibility and inspection:** Plural discovery preserves legacy singular commands named list/show; module-free inspection is separated from registry validation; malformed unrelated files do not become a hidden fallback.
- **Send recovery:** The contract rejects marker-list absence as proof of no send, requires cross-clone writer protection or provider idempotency, fences takeover, records only confirmed results, and stops automatic resend on an unknown outcome. Reconcile never creates a new send. Its deferred-result model admits ordered Saturday recovery without violating all-effect preflight; that is not a separate finding.
- **Evidence honesty:** The [strict-evidence ruling](https://github.com/banodoco/otto/issues/131#issuecomment-7572193488) and DIV-1–5 explicitly distinguish normative requirements from dispatch behavior and leave later assertion authorization with DT-5. Plan 117's incomplete proof and declined concurrency work are labelled. This review does not reopen those decisions or treat unimplemented future proofs as failed DT-1 tests.

All five blocking findings are contract/handoff corrections with named execution proof in the existing cards. Their task-card scopes are recommendations for the dispatcher/orchestrator to adopt, simplify or decline with reasons; this report changes none of those records. Record dispositions and any kept `RS1.1`–`RS1.6` rows through the existing review workflow. Respect the one-round budget and the existing owner hold on astrid-dev changes. This report neither approves a merge/publication nor grants another review round.

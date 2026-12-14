# RS1 — declared workspace shapes, round 1 of 1

**Verdict: HOLD.** The direction and the completed DS-1 feasibility run are sound. Do not copy the prototype's unchecked boundaries into the installed contract. Findings 1–3 block the relevant implementation handoff; findings 4–7 have bounded homes in later cards. No second RS1 round is requested or authorized. The dispatcher should weigh and record dispositions and add the kept finding rows; closure is on their focused proofs.

| Review identity | Value |
| --- | --- |
| Reviewer | boards-hosts-shapes-RS1-1; independent, report-only; not the DS-1 author |
| Route / actual mode | S / Extra High (Pro account usage limit; manager launch record [#130, 7577315592](https://github.com/banodoco/otto/issues/130#issuecomment-7577315592)) |
| Review budget | 1 of 1 |
| Base | `737ceadf7a0b139d3eed51942d23de548d83f7f8` |
| Reviewed project head | `8541973710678d88e14037d4e1dc9b407b320559` |
| Exact prototype/proof head | `0fa2191ab20586cc00042d0d60107058da863911` |
| Proof authority | [Dispatcher MERGED, #130 comment 7576319248](https://github.com/banodoco/otto/issues/130#issuecomment-7576319248) |

## Scope, evidence and what passed

Read the [plan at the reviewed head](https://github.com/banodoco/otto/blob/8541973710678d88e14037d4e1dc9b407b320559/dev/projects/declared-workspace-shapes/plan.md), including Outcome and Completion; inputs, the DS-1 and RS1 rows and downstream cards on main; the lane brief and execution bindings; pinned astrid-dev research/review and sense-check procedures; the [second sense check](https://github.com/banodoco/otto/blob/737ceadf7a0b139d3eed51942d23de548d83f7f8/dev/proposals/record-model/evidence/sense-check-2.md) and the board's claim, proof returns, final READY-PROOF, MERGED, REVIEW, RESERVE and launch. The [exact compare](https://github.com/banodoco/otto/compare/737ceadf7a0b139d3eed51942d23de548d83f7f8...8541973710678d88e14037d4e1dc9b407b320559) is one commit ahead, zero behind, exactly one added document, 294 lines: [ds-1.md](https://github.com/banodoco/otto/blob/8541973710678d88e14037d4e1dc9b407b320559/dev/projects/declared-workspace-shapes/evidence/ds-1.md). No prototype is in that diff. Read the sidecar declarations, provider, engine, local policy, projections, fixture inventory, focused fixtures, diagnostic evaluator, snapshot/comparator and runner on the kept task head, and relevant old Marketing source and tests at its selected pin. All line references below refer to these immutable identities.

I accept the dispatcher's recorded exact-head result: outer exit 0, 69 PASS, 0 FAIL, 0 NOT_RUN, including 54 synthetic tests, two independent Marketing diagnostic providers with 13 paired cases, 17-view parity, no-op/old-pin comparison, independent Dev slice, retained domain fixtures and source/pin Otto checks. The merged project's source and declared-v0.4.0 skills/check each passed in isolated clean worktrees. Earlier ENOSPC and combined-tree failures remain accurately distinguished. I did not execute a command or inspect the manager-local raw logs. This is a review of the contract and the coverage of the green inventory, not a conflicting execution result. The contract is intentionally the author's pre-proof receipt; the board supplies its later runtime result. The inability to rerun is not a finding.

| DS-1 requirement / inherited finding | Assessment |
| --- | --- |
| Entire current Marketing witness, independent old/new provider, record/edge/view bytes and check | Proven on the selected corpus per MERGED. The disabled adapter, actual byte hashes and separate installed environments are meaningful. Negative-space compatibility is incomplete (Finding 1 and 6). |
| 1: occurrence bindings; 2: both kind forms | Correct architectural direction, witnessed 127 plan bindings and 165 located gap edges; require authoritative occurrence semantics rather than fallback to an adapter map (Finding 2). |
| 3: both Posts layouts, exact approval boundary | Both current layouts represented; state/link examples and date tightening are useful. Blank channel and omitted table cases are missed (Finding 1). Exact-version seam is correctly not a send authorization. |
| 4: located tables and write selector; 5: row addresses | Correct owner/table/key model, sibling document and Plan 107/123 selection, HP-1 actual four references, no readiness claim. Preserve exact header/layout and omitted work, and improve empty-selection diagnostics (Findings 1 and 7). |
| 6: issue identity and frozen memberships | 131 actual frozen memberships, first provenance and repeated synthetic membership covered; draft exclusion remains local stamp policy. General external references beyond this ledger are not fixed yet (Finding 3). |
| 7: history | Exact-byte predicate is the right boundary. Actual base/inventory derivation, historical lookup and retained PR/final triggers belong to DS-4b and its already-named gates. Do not widen DS-1 into the implementation. |
| 8: views | 17 current views and synthetic absent pack/package shapes are meaningful. General row backlinks, typed endpoint identity and date ordering need a precise later-card boundary (Finding 4). Dev catalog/carry/status rules stay local. |
| 9: separate producers and cutover | Producer disable and independent comparisons passed. Third clone is a rollback oracle, not reversal of the candidate; stale-byte comparison is not a planted installed-check refusal. Preserve that distinction and carry actual public-front-door proof (Finding 6). |
| AD-1 residue, heading locator, measured size | Contract supplies a 352-path disposition map including 41 named retained paths, reasons for local policies, a successful existing-heading trial and separated common/consumer/test line counts; no claimed production deletions. The existing locator and graph should be reused. |

The plan's broad completion includes future installed, released and owner-controlled adoption receipts. DS-1 is not those cards. Do not treat not-yet-implemented lifecycle Now, installed declarations, readiness, grandfather inventory construction, full Dev adoption, stable post-ID backfill or real exact-version consent as failed runtime claims. The existing owner decisions, one-family shadow/switch, DS-9 owner-only and DS-10/11 authorization, one RS1 and one R remain in force. No evidence justifies another DSL, a new section kind, a second identity registry, or a full Dev port at this stop. The 772 common/bridge lines versus 369 old Marketing lines are reasonable only if shared readers and checks actually replace consumer code; DS-8 and adoption receipts must count retained policy, not count the prototype itself as a saving.

## Finding 1. Required Posts references and exclusive layout must not silently lose authored rows

**Blocks:** yes — fix the declaration/selection contract before DS-2/DS-3; the behavioral tests belong to DS-3/DS-4a. **Route:** N (bounded negative cases and declaration choices).

**Evidence and impact:** [marketing.toml:19–30](https://github.com/banodoco/otto/blob/0fa2191ab20586cc00042d0d60107058da863911/dev/projects/declared-workspace-shapes/prototype/marketing.toml#L19-L30) declares Posts.Channel as `ref/within` without required/nonempty cardinality. [shapes.py:413–419](https://github.com/banodoco/otto/blob/0fa2191ab20586cc00042d0d60107058da863911/dev/projects/declared-workspace-shapes/prototype/shapes.py#L413-L419) maps blank, em dash, hyphen and none to an empty list even in a single-ref cell. [value_errors:462–485](https://github.com/banodoco/otto/blob/0fa2191ab20586cc00042d0d60107058da863911/dev/projects/declared-workspace-shapes/prototype/shapes.py#L462-L485) checks within using `any` over that list, so an empty result vacuously passes. The old [Marketing _posts_errors:173–197](https://github.com/banodoco/astrid-marketing/blob/ff9a8107951c5619404c9fd6dac80c02191f2b08/scripts/workspace.py#L173-L197) rejects any Channel not literally listed. A draft row `| — | 2026-12-07 | draft | — | — |` under a valid ordinary Posts heading is consequently a static old-refuse/new-accept counterexample (same for a blank Channel); it is not one of the 13 paired cases. Header list empty semantics and one required row reference are distinct.

Separately, [the old Posts parser:128–159](https://github.com/banodoco/astrid-marketing/blob/ff9a8107951c5619404c9fd6dac80c02191f2b08/scripts/workspace.py#L128-L159) reads all pipe rows in the selected section and refuses invalid widths/layout, but [select_table:257–311](https://github.com/banodoco/otto/blob/0fa2191ab20586cc00042d0d60107058da863911/dev/projects/declared-workspace-shapes/prototype/shapes.py#L257-L311) accepts one exact matching table and omits other well-formed physical headers; rows of the omitted table are consumed, not reported as orphans. A valid Posts table followed in the same H2 by a different-header table (e.g. `| Unexpected | Wrong |` with separator and data) is an old refusal and can be a new acceptance. Dev really needs omission of unrelated Unit tables; Marketing needs an exclusive Posts layout, not silent omission. ds-1.md:86–90 calls for reporting omitted tables but does not state when they are forbidden, and the DS-3/4a handoff at :242–243 mentions both layouts without a precise selector policy. These are weakenings, not the listed tightenings.

**Outcome:** explicit occurrence/cardinality/empty policy distinguishes optional header lists from required singleton row refs; explicit layout choice by the witnessed series field and an exclusive table-section policy where required. No arbitrary rule language.

**Scope:** contract and DS-2/DS-3/DS-4a acceptance boundaries, then their field/table/check tests. Reuse shared selector; no consumer source edits, no DT authority changes. Keep Dev's intentional omitted-Unit behavior.

**Depends on:** DS-1; disposition before DS-2; implementation proofs with DS-3/DS-4a.

**Focused proof:** paired old and candidate normal checks on ordinary and Made with Astrid layouts with blank and em-dash Channel, valid empty header with zero posts, a valid Posts table plus a wrong-header table in the same section, a second exact header, and the Dev omitted-Unit continuation fixture. Require located refusal where the old guard refused, or explicitly list an owner-approved changed rule. A Posts row with no actual channel must not reach projections. Retain all prior paired cases.

## Finding 2. Make declared occurrences authoritative even for adapter-owned records

**Blocks:** yes — the identity/field boundary is DS-2's foundation. **Route:** N (one contract invariant and focused tests).

**Evidence and impact:** ds-1.md:64–74 rightly says to bind before map reduction, but [Engine.bind_record:398–408](https://github.com/banodoco/otto/blob/0fa2191ab20586cc00042d0d60107058da863911/dev/projects/declared-workspace-shapes/prototype/shapes.py#L398-L408) starts with existing `record.fields` and `record.field_locations`, overlays found occurrences and leaves an old declared value when an occurrence is absent. [Engine.errors](https://github.com/banodoco/otto/blob/0fa2191ab20586cc00042d0d60107058da863911/dev/projects/declared-workspace-shapes/prototype/shapes.py#L548-L570) then validates this merged field map. An adapter with `Owner=POM` in its existing Record but no authored Owner line can therefore satisfy a required field. The both-forms fixture uses an initially empty map, and Dev slice supplies prior baseline fields along with identities ([manager.py:156–181](https://github.com/banodoco/otto/blob/0fa2191ab20586cc00042d0d60107058da863911/dev/projects/declared-workspace-shapes/prototype/manager.py#L156-L181)); neither distinguishes this fallback. The main plan demands dropped fields refused, not merely a value in the adapter's object. The prototype explicitly defers full installed integration; this is a contract refinement, not a claim that the recorded slice failed.

**Outcome:** one canonical identity load; authoritative located occurrence set for opted-in names, absent means absent, with required presence and permitted empty content separate. Preserve unbound adapter fields and provenance; a genuinely computed field must stay a named local function, not masquerade as an authored occurrence. Specify the end of the header region (including multiple located records in one document if supported) and whether malformed declared spelling is diagnosed at the authored line or, for missing required occurrences, at the owner; never silently resurrect a dropped authored value.

**Scope:** DS-2 contract, field binding implementation and both-form fixture; no second loader or identity.

**Depends on:** DS-1; before DS-2 implementation.

**Focused proof:** supply an adapter-owned Record with stale declared Owner/Status and locations, remove/misspell the actual authored line; compare compact and expanded forms. Missing required fails despite the populated old map, optional absent yields no edge, explicit permitted empty is still an occurrence, duplicate/indent errors retain exact locations, an unbound computed field survives, and a valid authored occurrence replaces an old map value. The same bound batch is consumed by graph/check/view integration, not the raw adapter fallback.

## Finding 3. Complete the external issue endpoint contract beyond a frozen ledger

**Blocks:** yes — fix the external identity and emission boundary before DS-2, with row emission at DS-4a. **Route:** N (bounded schema and graph fixtures).

**Evidence and impact:** plan Outcome §4 and Completion need records AND rows to reference issues (Marketing critiques/ideas as well as Dev frozen memberships), including located refusal of unknown references. ds-1.md:98–104 describes an offline inventory as optional and a reference as having no file, but the prototype's [issue_ref:209–228](https://github.com/banodoco/otto/blob/0fa2191ab20586cc00042d0d60107058da863911/dev/projects/declared-workspace-shapes/prototype/shapes.py#L209-L228) and [external_records:600–608](https://github.com/banodoco/otto/blob/0fa2191ab20586cc00042d0d60107058da863911/dev/projects/declared-workspace-shapes/prototype/shapes.py#L600-L608) only prove local numeric/qualified syntax and materialize an issue on emitted edges, assigning first referring source as its Record location. [normalize_shapes:150–153](https://github.com/banodoco/otto/blob/0fa2191ab20586cc00042d0d60107058da863911/dev/projects/declared-workspace-shapes/prototype/shapes.py#L150-L153) permits only reference-to-owner row emission; [edges:586–599](https://github.com/banodoco/otto/blob/0fa2191ab20586cc00042d0d60107058da863911/dev/projects/declared-workspace-shapes/prototype/shapes.py#L586-L599) hardcodes issue_ref and does not pass the known inventory to that second lookup. The frozen ledger fixture and 131 memberships establish the one direction well; they do not witness the general Marketing relation or validation-only reference. A row-based campaign→issue relation cannot be expressed as such with this vocabulary. Nor should a first referring path accidentally become an issue's owned document or cause arbitrary file/row effects to act on it.

**Outcome:** define external issue endpoint identity, default repo qualification, canonical spelling, provenance versus owned document (including no file/effect target), validation-only refs, and both explicitly named directions for row relation emission where the relation schema permits. Keep existing Dev issue:number and frozen graph provenance. Define an offline closed-inventory mode with located unknown refusal versus open syntactic mode with no existence claim; owner decision D3 forbids live fetch. Do not invent inventory completeness for a consumer that has none. Do not allow invalid/gated-off rows to materialize memberships or escape the same validation used by check.

**Scope:** DS-2 external kind/contract and DS-4a validated row emission; existing public graph/index, no issue fetching, no new intake automation. If Completion is read as unconditional real-GitHub existence checking, escalate that contradiction to the owner rather than relax it.

**Depends on:** DS-1; declaration boundary before DS-2; row implementation DS-3/DS-4a.

**Focused proof:** same default-repo qualified and unqualified issue resolve once; another repo's same number is distinct; a valid header reference, a validation-only issue column, a campaign row with an owner→issue relation, a Dev frozen row issue→release relation, repeated memberships, a Pulled/Final excluded row, an unknown issue with a closed supplied inventory and a syntactically valid reference without one. Check full RecordRef/role/direction/source line through the existing graph and ensure no external endpoint resolves as an authored-file effect target. Preserve the 131 frozen memberships.

## Finding 4. Specify projection identity, located row backlinks and chronological order

**Blocks:** no for starting DS-2; include as DS-5/DS-7 acceptance before DS-8. **Route:** N.

**Evidence and impact:** ds-1.md:106–112 says common backlinks cover records and rows, and dates are zoned/ranged at :76–82. [projections.py:47–49, 74–100](https://github.com/banodoco/otto/blob/0fa2191ab20586cc00042d0d60107058da863911/dev/projects/declared-workspace-shapes/prototype/projections.py#L47-L100) strips graph targets to bare IDs for backlinks and compares a summary cell's raw string to subject.ref.id. The general relationship schema permits multiple target kinds (base `otto/relationships.py`, RelationKind and validation), so subject kind A:id can falsely backlink a relation to B:id when the same slug is used. A row pointing to a target without an owner-level edge has no independent backlink entry; the Marketing summary is not the plan's general located row backlink. Calendar sort uses raw date strings; e.g. 09:00+02:00 precedes 08:30Z in absolute time but sorts after it as text. Current date-only Marketing witness is unaffected. Reuse typed resolved identities internally; display raw authored bytes where required.

**Outcome:** bounded projections consume canonical RecordRefs and located typed rows; row backlinks can stand alone and group by owner. Define deterministic date-only versus zoned sort behavior (normalized chronological key for zoned instants; explicit handling of mixed types and unset), declared order source for lists, tie preservation. Avoid a general query language or Dev domain joins.

**Scope:** DS-5 views/public read interface and tests; DS-7 as-of/milestone calendar contract consumes it. Preserve default Now and Marketing output bytes.

**Depends on:** DS-2, DS-3; coordinate any row emission dependency with DS-4a, or use typed reference reads directly.

**Focused proof:** two target kinds sharing an ID; a row-only reference, grouped multiple rows including tied entries and canonical source locations; declared ordering differing from ID order; two differently zoned instants whose lexical order is reversed, date-only and unset values with explicit policy; compare all 17 Marketing views unchanged.

## Finding 5. Align Now and row-emission ownership with the actual card graph

**Blocks:** no for DS-2 if the dispatcher records symbol reservations and corrected proof ownership before GO. **Route:** N.

**Evidence and impact:** main DS-2 row scopes config/records/relationships/docs but says "Declared states drive Now"; DS-5 scopes views and explicitly owns opt-in lifecycle Now. ds-1.md:82 treats the integration as later work, and :241–245 leaves actual Now to DS-5. DS-4a scopes checks but owns validated state-gated graph emission; DS-2/DS-3 own records/relationships/table reading. Without named integration ownership a worker can change another card's files, or a proof is required before its dependency exists. Named local hooks DS-6 are independent after DS-2 while DS-4a/DS-5 need those hooks for witness behavior; do not make a parallel branch depend on code not yet landed.

**Outcome:** manager records exact public interfaces, symbol ownership and dependency/order for lifecycle Now, graph batch emission after row validation, and local-hook lookup. DS-2 proves lifecycle categories/date roles and unchanged default output; DS-5 proves opt-in Now. Either reserve a narrow emission integration symbol for DS-4a or assign it to the relevant graph owner, and make DS-4a/DS-5 proofs using real local hooks wait on DS-6 when needed (or use the agreed stub/interface until DS-8). No broad serialization.

**Scope:** task acceptance text and symbol reservations for DS-2/3/4a/5/6; manager/orchestrator records, no product work in this finding itself.

**Depends on:** DS-1; before respective GO.

**Focused proof:** read revised rows and shared interface list against the plan, with each focused proof runnable on its actual merged prerequisites; no simultaneous ownership of the same symbol; one installed integrated gate retained in DS-8.

## Finding 6. Carry genuine public-front-door negative and revert proof into qualification

**Blocks:** no for DS-2; must be closed before R/release and the appropriate owner adoption PR. **Route:** N.

**Evidence and impact:** [run_manager.py:108–153](https://github.com/banodoco/otto/blob/0fa2191ab20586cc00042d0d60107058da863911/dev/projects/declared-workspace-shapes/prototype/run_manager.py#L108-L153) runs original Marketing tests only against the old package, checks real clean copies, generates and compares snapshots, and compares a separately prepared rollback clone. [diagnostic_cases.py:119–164](https://github.com/banodoco/otto/blob/0fa2191ab20586cc00042d0d60107058da863911/dev/projects/declared-workspace-shapes/prototype/diagnostic_cases.py#L119-L164) invokes configured provider exports/check functions directly with a minimal context, not the ordinary CLI on planted documents. [test_marketing_cases.py:265–282](https://github.com/banodoco/otto/blob/0fa2191ab20586cc00042d0d60107058da863911/dev/projects/declared-workspace-shapes/prototype/test_marketing_cases.py#L265-L282) demonstrates a stale expected/actual byte difference, not an installed `otto check` stale refusal. ds-1.md:230 correctly identifies the rollback clone as an old-tree witness; don't mistake the 69-step PASS or ds-1.md:176/294 shorthand for an actual candidate-to-old restoration and installed stale check. Candidate graph and view registry behavior on negative cases can differ from provider-only behavior. The old six test cases include missing package column, wrong-layout Creative Journey and multi-row approval errors; current paired and synthetic cases cover much but not all through one real installed front door. The second sense check #9 explicitly calls for that boundary.

**Outcome:** retain the green DS-1 record and make DS-8 qualification exercise the installed old and candidate ordinary check/generate front doors with old provider disabled, all six old cases' semantic assertions plus planted stale-output refusal and deliberate tightenings; repeat on released package and rehearse actual switch-back in DS-9/10. No hidden old provider and no reclassification of old failures.

**Scope:** DS-8/9/10 proof harness and receipts; no live consumer mutation outside owner-authorized adoption. Preserve existing baseline oracle and independent runs.

**Depends on:** DS-2 through DS-7, then exact released pin for DS-9/10.

**Focused proof:** planted valid and invalid layouts, located bad fields/refs, stale generated block check fails before generation and passes after, second generation byte-no-op; restore old pin/config/adapter in a switched disposable copy and compare with independent baseline including migration-specific row ID/ledger data. Record commands, exact heads, results and explicit differences. Distinguish provider-only fixtures from ordinary commands.

## Finding 7. Preserve real document provenance on empty and ambiguous table selections

**Blocks:** no for DS-2; DS-3 focused proof before its consumers. **Route:** N.

**Evidence and impact:** ds-1.md:86–90 promises exact located errors. [validate_selection:314–330](https://github.com/banodoco/otto/blob/0fa2191ab20586cc00042d0d60107058da863911/dev/projects/declared-workspace-shapes/prototype/shapes.py#L314-L330) uses first selected row's path, otherwise the declaration's `document` or ".", for orphan diagnostics. On an empty selected sibling `tasks.md` followed by an orphan after a prose break, the diagnostic may be just `tasks.md:line` instead of `plans/107-.../tasks.md:line`; for an inline table it can be ".:line". The orphan-context test asserts an orphan location or substring, not the empty selection's actual path. A shared table result should retain path and scope even when zero rows match. This does not question the current Plan 107/123 proof.

**Outcome:** selection preserves the canonical source document and matched/omitted header locations independently of the rows; every error is at the owning or actual offending location, and key collisions name both.

**Scope:** DS-3 located-table result, validator and shared read/write tests.

**Depends on:** DS-2; implement with DS-3.

**Focused proof:** empty inline and empty sibling table plus orphan after a note, duplicate headers, duplicate key across two matched physical tables, wrong-section key update; assert exact full paths and line numbers and unchanged outside-scope bytes. Keep unkeyed counts and intentional omitted Dev table context.

## Handoff

HOLD is for the contract refinements above, not for failure to run the already green prototype in this review venue. Findings are proposed bounded cards, not changes to the task board or authority. Keep DS-1's prototype and evidence immutable. The dispatcher can record adopted/simplified/declined/owner dispositions; place blocking refinements before the affected implementation, fold later proof requirements into their named cards without changing release scope. There is no second review round; the final R remains the separately budgeted review after DS-8. No consumer change, merge, task tick, product edit, package action or PR by this reviewer.

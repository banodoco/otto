# RS1 — Review the inherited workspace contract

**Verdict: HOLD.** Four findings block accepting this candidate as the contract for the next declared work. Two further findings are nonblocking. The design has a sound, small foundation: one reader and effective inventory, preserved namespaces, explicit replacements, one setup/adoption mechanism, creation-only template changes, and existing ownership boundaries. The required changes are bounded contract decisions and inventory corrections; a new framework is not warranted.

## Review identity and scope

| Item | Exact identity |
| --- | --- |
| Project / review | complete-workspace-foundation / RS1, round 1 of at most 1 |
| Reviewer | otto-foundation-rs1-review; independent of F-1 authorship |
| Candidate | banodoco/otto, project/complete-workspace-foundation at `dae8de72557f2c698b6d7c6ddda703ca7e272c4b` |
| Candidate tree | `33a3852ef873bee665fa648107ad3bfab0c65f87` |
| Baseline / merge base | `67502ac087263b859605f64278458abacc9cab20` |
| Reviewed change | Added `evidence/f1-inventory.md`; modified this project's `inputs.md`. No implementation changed. |
| Source comparison | Otto baseline above; Astrid-dev `7d7fea983e689240a2d9abc9c1770a98e358024f`; AD-1 requirements at Dev `ca595a399688a834c97cbd755d135dcea7ced882`; Marketing `c05b6c73394e83f2993bcbc033a0951e8de84b35` |
| Procedure | Pinned [research and review chats](https://github.com/banodoco/astrid-dev/blob/7d7fea983e689240a2d9abc9c1770a98e358024f/agent/roles/manager/chatgpt-chats.md#research-and-review-chats) and [sense check](https://github.com/banodoco/astrid-dev/blob/7d7fea983e689240a2d9abc9c1770a98e358024f/agent/shared/workstreams/sense-check.md), through the Otto lane bindings |
| Authority | User's report-only assignment and [GO RS1](https://github.com/banodoco/otto/issues/57#issuecomment-7363517054); [holder reservation](https://github.com/banodoco/otto/issues/57#issuecomment-7364091202) |
| Route / execution | S review; read-only source-audit helpers supplied facts, with final judgment retained here. No actor/judge scenarios, implementation checks, installation, live rehearsal or costly work ran. |

The [candidate commit](https://github.com/banodoco/otto/commit/dae8de72557f2c698b6d7c6ddda703ca7e272c4b) and [base-to-head comparison](https://github.com/banodoco/otto/compare/67502ac087263b859605f64278458abacc9cab20...dae8de72557f2c698b6d7c6ddda703ca7e272c4b) establish the identity and two-file scope. I read both changed files in full, the unchanged plan/tasks and accepted operating-layer decision, all three requested coordination inputs, and relevant original implementation/guidance passages. This review does not claim to have rerun F-1's entire repository census.

The reviewed agreement is [F-1's acceptance](https://github.com/banodoco/otto/issues/57#issuecomment-7362667858), [RD-1's confirmation](https://github.com/banodoco/otto/issues/56#issuecomment-7362775722), and the self-contained [AD-1 requirements](https://github.com/banodoco/otto/issues/56#issuecomment-7362998755). I also read the [original four-obligation request](https://github.com/banodoco/otto/issues/56#issuecomment-7362464435) and the RD-1 source actually cited by F-1. Agreement on behavior is real; it is expressly not final disposition of names/formats, active-state mapping, or implementation permission.

## Findings

### 1. Blocking — The F-1/RD-1 join still leaves its material design-stop decisions open

**Source facts.** [F-1 evidence §4.5, lines 239–243](https://github.com/banodoco/otto/blob/dae8de72557f2c698b6d7c6ddda703ca7e272c4b/dev/projects/complete-workspace-foundation/evidence/f1-inventory.md#L239-L243) leaves the creation/adoption entry surface to the join. [§9.1, lines 508–523](https://github.com/banodoco/otto/blob/dae8de72557f2c698b6d7c6ddda703ca7e272c4b/dev/projects/complete-workspace-foundation/evidence/f1-inventory.md#L508-L523) lists the required context and result guarantees, but expressly reserves API/CLI spelling, active-state mapping and serialized output formats to the two RS1 gates. [Inputs, line 71](https://github.com/banodoco/otto/blob/dae8de72557f2c698b6d7c6ddda703ca7e272c4b/dev/projects/complete-workspace-foundation/inputs.md#L71) retains that condition.

This is not filled by an existing adoption interface: [Otto cli.py at baseline, lines 80–116](https://github.com/banodoco/otto/blob/67502ac087263b859605f64278458abacc9cab20/otto/cli.py#L80-L116) creates fresh workspaces and refuses an existing destination. The existing [Receipt, transitions.py lines 133–157](https://github.com/banodoco/otto/blob/67502ac087263b859605f64278458abacc9cab20/otto/transitions.py#L133-L157) provides generic effect outcomes, not the proposed full adoption/context representation. [dev/otto.toml lines 40–59](https://github.com/banodoco/otto/blob/67502ac087263b859605f64278458abacc9cab20/dev/otto.toml#L40-L59) permits historical memberships and explicitly leaves active ownership and authority manual.

Most consequentially, the cited [RD-1 draft at aff7fa66, D-ACTIVE and design-stop boundary, lines 263–280](https://github.com/banodoco/otto/blob/aff7fa66d8a7f63615f214476b9b8f97c7a39f33/dev/projects/release-lane-delivery/evidence/rd1-delivery-contract.md#L263-L280) requires a decision on how accepted run/reservation state denotes retained custody, including prepared or paused reservations. The later RD-1 confirmation supersedes its pending-response wording, but explicitly retains the open active-state and interface decisions.

**Impact / review inference.** An unconditional ACCEPT would either silently delegate decisions reserved to this stop or let F-3 and its delivery consumers choose incompatible representations. Generic relationship membership cannot safely substitute for current custody. This blocks finalizing the F-3/F-4/RD-2 join; it is not a request for a general state/authority engine.

**Smallest fix.** Record one mutually accepted interface disposition: the shared input/result contract and ownership/preservation/refusal/no-op behavior; the authoritative source and owner of selected-current-state mapping; and how prepared, paused, retained, historical, backlog and conflicting assignments are distinguished. Either select exposed names/formats or explicitly delegate remaining cosmetic choices to a named owner with a consumer acceptance condition. Not every function name needs freezing. Keep the decision separate from actual implementation start authority. This report chooses none of these unresolved alternatives.

### 2. Blocking for F-4 — AD-1's generic starter candidates lack a finite scope and ownership disposition

**Source facts.** The [F-4 task row, tasks.md line 21](https://github.com/banodoco/otto/blob/dae8de72557f2c698b6d7c6ddda703ca7e272c4b/dev/projects/complete-workspace-foundation/tasks.md#L21) requires every other generic structure AD-1 lists to be included by default. Yet [F-1 evidence lines 533–538](https://github.com/banodoco/otto/blob/dae8de72557f2c698b6d7c6ddda703ca7e272c4b/dev/projects/complete-workspace-foundation/evidence/f1-inventory.md#L533-L538) and [inputs line 73](https://github.com/banodoco/otto/blob/dae8de72557f2c698b6d7c6ddda703ca7e272c4b/dev/projects/complete-workspace-foundation/inputs.md#L73) leave contribution forms, case/run-sheet structure and generated navigation as candidates whose ownership, acceptance or coverage is decided at RS1. AD-1 requirement 5 itself presents grounded candidates and preserves the RD/CA boundaries.

Some resources already exist: [starter case](https://github.com/banodoco/otto/blob/67502ac087263b859605f64278458abacc9cab20/otto/starter/agent-tests/cases/start-here.md), [run-sheet template](https://github.com/banodoco/otto/blob/67502ac087263b859605f64278458abacc9cab20/otto/starter/agent-tests/runs/TEMPLATE.md), and [intake form](https://github.com/banodoco/otto/blob/67502ac087263b859605f64278458abacc9cab20/otto/starter/.github/ISSUE_TEMPLATE/intake.md). [Contribution tasks CA-4/CA-5, lines 21–22](https://github.com/banodoco/otto/blob/67502ac087263b859605f64278458abacc9cab20/dev/projects/contribution-automation/tasks.md#L21-L22) own setup hooks and contribution guidance/forms; [RD-2, delivery tasks line 17](https://github.com/banodoco/otto/blob/67502ac087263b859605f64278458abacc9cab20/dev/projects/release-lane-delivery/tasks.md#L17) owns delivery composition.

**Impact / review inference.** F-4 does not yet have one bounded interpretation of its default-on obligation. Treating every candidate as new mandatory implementation can duplicate existing resources or cross another owner's scope. Treating the list as optional leaves the declared outcome unsettled.

**Smallest fix.** Add a short accepted disposition table for each AD-1 candidate: existing component to reuse, exact missing common increment, owning card and consumer join, default/off behavior, and any deferral with its reason and actual deciding authority. Reconcile the task wording with that finite list. Preserve vision's accepted default-on/off decision and speed/sweep's conditional status. Default availability must remain separate from delivery enrollment, contribution-bot enablement, or publication permission.

### 3. Blocking — Two migration entries map the route-table guard to the wrong law

**Source facts.** [F-1 evidence §10.5, lines 753–761](https://github.com/banodoco/otto/blob/dae8de72557f2c698b6d7c6ddda703ca7e272c4b/dev/projects/complete-workspace-foundation/evidence/f1-inventory.md#L753-L761) maps `scripts/views.py:285` and `scripts/test_views.py:842` to OC4. [OC4, line 256](https://github.com/banodoco/otto/blob/dae8de72557f2c698b6d7c6ddda703ca7e272c4b/dev/projects/complete-workspace-foundation/evidence/f1-inventory.md#L256) is one accountable agent per run.

The actual Dev source is different: [_agent_routing_errors, scripts/views.py lines 279–307](https://github.com/banodoco/astrid-dev/blob/7d7fea983e689240a2d9abc9c1770a98e358024f/scripts/views.py#L279-L307) requires exactly one route-to-model-family table and rejects unauthorized authored copies. [The test, scripts/test_views.py lines 830–850](https://github.com/banodoco/astrid-dev/blob/7d7fea983e689240a2d9abc9c1770a98e358024f/scripts/test_views.py#L830-L850), uses `routing_table_headers`, asserts its sole document owner, and checks the route-policy consumers. [Dev's contract lines 15–28](https://github.com/banodoco/astrid-dev/blob/7d7fea983e689240a2d9abc9c1770a98e358024f/agent/shared/run-contract.md#L15-L28) contains the table and its single-owner rule. F-1's own [lines 273, 298–302](https://github.com/banodoco/otto/blob/dae8de72557f2c698b6d7c6ddda703ca7e272c4b/dev/projects/complete-workspace-foundation/evidence/f1-inventory.md#L269-L302) correctly locate that table in the route-family setting, with the single-home law.

**Impact / review inference.** Following the specific move list would retarget a route-table check and its oracle to an accountability clause. That changes the checked meaning or fails the check. It contradicts the candidate's higher-level mapping and AD-1's assertion-preservation requirement. This blocks accepting the migration map for F-6/AD-2 and any F-2 integration that relies on it; it does not prove unrelated resolver work is defective.

**Smallest fix.** Correct those two entries to the accepted effective route-family setting/table, preserving the single-authoritative-table and permitted checked-copy guarantees. Keep OC4 for accountable-session selection. This is a document correction; no implementation or assertion change is needed.

### 4. Blocking for the F-2 contract handoff — Qualified parent references through replacements are unspecified

**Source facts.** [F-1 evidence lines 160–167](https://github.com/banodoco/otto/blob/dae8de72557f2c698b6d7c6ddda703ca7e272c4b/dev/projects/complete-workspace-foundation/evidence/f1-inventory.md#L160-L167) establish origin-qualified canonical IDs. [Lines 181–185](https://github.com/banodoco/otto/blob/dae8de72557f2c698b6d7c6ddda703ca7e272c4b/dev/projects/complete-workspace-foundation/evidence/f1-inventory.md#L181-L185) allow same-kind package-to-local replacement, remove the original from effective selection, and separately preserve ordinary Markdown-link origin. [Lines 211–216](https://github.com/banodoco/otto/blob/dae8de72557f2c698b6d7c6ddda703ca7e272c4b/dev/projects/complete-workspace-foundation/evidence/f1-inventory.md#L211-L216) use a package-qualified parent and resolve parents through the effective inventory.

The baseline cannot supply an implicit compatibility answer: [documents.py lines 96–117](https://github.com/banodoco/otto/blob/67502ac087263b859605f64278458abacc9cab20/otto/skills/documents.py#L96-L117) rejects this new metadata; [workstreams.py lines 66–104](https://github.com/banodoco/otto/blob/67502ac087263b859605f64278458abacc9cab20/otto/workstreams.py#L66-L104) uses one discovered inventory and path-derived identities.

**Impact / review inference.** When a package parent is replaced, its children still contain the original package-qualified parent ID. Following the replacement edge and refusing because that source ID is absent from effective selection are materially different behaviors, both plausible under the current wording. This is an ambiguity, not a demonstrated runtime failure. It affects the effective graph and missing-parent/depth/cycle checks, so it should not be silently selected by the F-2 author.

**Smallest fix.** Add one explicit rule for semantic parent references across a declared replacement, including which resolved identity is used for graph validation, and name the corresponding positive/refusal case. Keep this separate from immutable ordinary Markdown links. No new resolver or broader identity system is needed, and this report does not choose the rule.

### 5. Nonblocking — Bound the future copy/replacement refusal claim

**Source facts.** [F-1 evidence lines 181–187](https://github.com/banodoco/otto/blob/dae8de72557f2c698b6d7c6ddda703ca7e272c4b/dev/projects/complete-workspace-foundation/evidence/f1-inventory.md#L181-L187) permits same-kind replacements generally while forbidding wholesale operating-law replacement and duplicate authored common policy. [Line 539](https://github.com/banodoco/otto/blob/dae8de72557f2c698b6d7c6ddda703ca7e272c4b/dev/projects/complete-workspace-foundation/evidence/f1-inventory.md#L539) correctly treats the stronger inherited-copy gate as proposed work to prove before AD-5 relies on it. Current [rule_homes.py lines 24–90](https://github.com/banodoco/astrid-dev/blob/7d7fea983e689240a2d9abc9c1770a98e358024f/scripts/rule_homes.py#L24-L90) provides narrower layout/protocol/review checks.

**Impact / review inference.** A later implementation could overstate what structural replacement checks establish about copied policy. The candidate itself makes no such current-pass claim, so absence of a general textual-copy detector is not an RS1 blocker.

**Smallest fix / receiver.** In F-2/AD-2's acceptance details, identify protected common-law replacement targets, distinguish settings' anchor overlays from whole-document replacement, and name the bounded refusal controls AD-5 will consume. State any remaining semantic-review limit. Do not invent a general semantic-copy detector or promote current rule-home checks into one.

### 6. Nonblocking — Correct two exact-source locators

**Source facts.** [F-1 evidence line 617](https://github.com/banodoco/otto/blob/dae8de72557f2c698b6d7c6ddda703ca7e272c4b/dev/projects/complete-workspace-foundation/evidence/f1-inventory.md#L617) omits `otto/` from the starter path; the actual source is [otto/starter/agent/start.md:28](https://github.com/banodoco/otto/blob/67502ac087263b859605f64278458abacc9cab20/otto/starter/agent/start.md#L28). [Evidence line 770](https://github.com/banodoco/otto/blob/dae8de72557f2c698b6d7c6ddda703ca7e272c4b/dev/projects/complete-workspace-foundation/evidence/f1-inventory.md#L770) calls the mailbox reference `inbox.md`; [codex-cloud-sessions.md lines 78–91](https://github.com/banodoco/astrid-dev/blob/7d7fea983e689240a2d9abc9c1770a98e358024f/agent/roles/orchestrator/codex-cloud-sessions.md#L78-L91) invokes and links `inbox.py`.

**Impact / review inference.** These reduce the move list's precision and could hide the executable mailbox consumer, although §5.5 names it correctly.

**Smallest fix.** Correct the two locator descriptions, preserving their intended migration/custody dispositions.

## Four F-1/RD-1 obligations

| Obligation | Review disposition |
| --- | --- |
| Shared canonical identity/context; project-scoped task IDs; actual authority/session/proof bindings | Direction is sound and avoids a second task or authority ledger. Selected-current-state mapping and the common interface disposition remain blocked by finding 1. |
| One F-3 preview/apply/ownership mechanism, composed by RD-2 | Sound ownership boundary. Required bounded paths, preservation, refusals, no-op and truthful partial effects are stated. Complete the cross-project disposition in finding 1. |
| F-4 creates new standard/loop packs; RD-2 composes around existing authored packs | Creation-only upgrades and historical preservation are sound. Resolve the finite starter list and CA/RD joins in finding 2. |
| Full inherited guidance; all five projects; F-5/RD-7 separation | Sound. Candidate preserves the adoption project/#72, F-5's independent acceptance, and RD-7's later M2-based actual cutover. Resolve the identity/map defects in findings 3–4 without moving that boundary. |

These conclusions use [F-1 §9.1](https://github.com/banodoco/otto/blob/dae8de72557f2c698b6d7c6ddda703ca7e272c4b/dev/projects/complete-workspace-foundation/evidence/f1-inventory.md#L504-L542) and the three coordination inputs above. The existing [effect contract, transitions.py lines 7–17](https://github.com/banodoco/otto/blob/67502ac087263b859605f64278458abacc9cab20/otto/transitions.py#L7-L17) explicitly permits partial effects. F-1 line 523 and RD-1's confirmation preserve that limit; there is no atomic-rollback defect to fix.

## AD-1 requirement coverage

| AD-1 requirement | Assessment |
| --- | --- |
| 1. Preserve Dev paths, numeric project identities, vocabulary, current pin; do not revive Plan 114 | Explicitly retained in F-1 §§2, 6–7, 9.1. No rename, pin change, or takeover follows from this report. |
| 2. Full inherited reading and one selector; remove copies only after all decisions/callers map | The proposed two-origin reader and operating-layer boundaries are appropriate. Findings 3–4 require correction before relying on the map/effective graph. |
| 3. Include rule_homes, views, covers/hashes, submit source_text, live records; preserve transition owners/assertions | Consumers are explicitly inventoried. Finding 3 identifies an actual wrong semantic destination, rather than a missing file search. |
| 4. Populated preview/apply, root/nested setup, honest source/tag/artifact identity, preservation/no-op | Requirements are retained; finding 1 concerns the unresolved join decision. The present 40-hex setup check is accurately described as weaker than release verification. |
| 5. Generic starter structures, owner boundaries, default-on/off, conditional speed/sweep | Vision and conditional speed/sweep are clear. Other candidates need finding 2's finite disposition. |
| 6. Do not claim a current general inherited-copy refusal | Correctly disclosed; preserve finding 5 as the named future proof obligation. |
| 7. Historical actor/judge sheets are not current green proof; reruns need authority | Correctly retained. Pending baseline authority is not by itself a defect in this report-only review. |

Sources: [self-contained AD-1 request](https://github.com/banodoco/otto/issues/56#issuecomment-7362998755), [candidate AD dispositions and baseline limits](https://github.com/banodoco/otto/blob/dae8de72557f2c698b6d7c6ddda703ca7e272c4b/dev/projects/complete-workspace-foundation/evidence/f1-inventory.md#L525-L553), and [Dev setup's actual commit check](https://github.com/banodoco/astrid-dev/blob/ca595a399688a834c97cbd755d135dcea7ced882/env/otto-setup.sh#L4-L15).

## What can remain as designed

The accepted operating-layer shape should stay. Its [one selector, shallow parents and source-preservation rules](https://github.com/banodoco/otto/blob/67502ac087263b859605f64278458abacc9cab20/dev/projects/complete-workspace-foundation/evidence/operating-layer.md#L48-L78) do not require a plugin registry, new base role, second parser, second installer or renamed workspace.

Preserving namespace/publication independence and refusing ambiguous identity is sensible. [F-1 §§4.1–4.4](https://github.com/banodoco/otto/blob/dae8de72557f2c698b6d7c6ddda703ca7e272c4b/dev/projects/complete-workspace-foundation/evidence/f1-inventory.md#L154-L233) also provides enough invariants for F-2 to choose a derived role-rendering implementation: complete reading, disposable output, no installed-distribution mutation, and selector agreement. A specific virtual view or generated-output path need not be imposed by this review. Installed-wheel proof must demonstrate those invariants.

The [template contract](https://github.com/banodoco/otto/blob/dae8de72557f2c698b6d7c6ddda703ca7e272c4b/dev/projects/complete-workspace-foundation/evidence/f1-inventory.md#L235-L243) appropriately preserves reserved built-in names, explicit whole-pack customization, local Marketing shapes, Dev vocabulary and historical project bytes. The local Marketing [publication/contact/spend boundaries](https://github.com/banodoco/astrid-marketing/blob/c05b6c73394e83f2993bcbc033a0951e8de84b35/agent/start.md#L29-L56) remain local.

The current candidate does not grant implementation, actor/judge, installation, consumer-promotion or publication authority. That separation is correct. Future current-custody refreshes and installed/released proof remain at their named gates; they are not reasons to rerun broad or live work during RS1.

## Evidence limits and required handoff

The author-time evidence says final proof remains to be supplied. The later [manager's final task-head receipt](https://github.com/banodoco/otto/issues/57#issuecomment-7363442019) and [merged-project receipt](https://github.com/banodoco/otto/issues/57#issuecomment-7363483033) report the lane checks and local-only controls on the named heads, including the expected unknown-role refusal. I read those as third-party receipts; I did not rerun or relabel them as my proof. They establish the document candidate's reported checks, not the proposed inherited behavior.

**Next disposition:** record findings 1–4 as bounded contract corrections/decisions with their actual owners; record findings 5–6 as accepted follow-up or reasoned declines. Preserve the existing review allowance and use the permitted bounded fix verification under [GO RS1](https://github.com/banodoco/otto/issues/57#issuecomment-7363517054). This report consumes the assigned round; it does not open another review round, edit task progress, settle D1, or authorize implementation.

The reviewer writes only this report and returns READY-REPORT. The manager owns integration, verdict/disposition records and subsequent readiness decisions under the [lane's review and join rules](https://github.com/banodoco/otto/blob/dae8de72557f2c698b6d7c6ddda703ca7e272c4b/dev/releases/workspace-delivery/briefs/workspace-delivery.md#L39-L64).

Signed: otto-foundation-rs1-review

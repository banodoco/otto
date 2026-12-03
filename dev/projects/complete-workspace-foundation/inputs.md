# Inputs — Complete the inherited workspace foundation

[Plan](plan.md) · [Tasks](tasks.md)

## Planning evidence

**Scope decision:** Owner requested the common foundation on 2 December 2026: skills, roles and workstreams together; session startup conventions; workspace setup; project templates; all supported by Otto rather than only Astrid-dev. Owner also requested the change-aware validation project's move to Otto. That separate move is already complete ([PR #52](https://github.com/banodoco/otto/pull/52)); no duplication. Implementation details remain at RS1; the actual F-1 base, manager, review budget and start bindings are recorded below.

**Prior art:** The [creation commit](https://github.com/banodoco/otto/commit/062b4a6ee2418acf857c4093618a78cd730ef9de) explicitly used v0.3.0's starter. The [pinned guidance](https://github.com/banodoco/otto/tree/v0.3.0/guidance) includes four roles and eight workstreams; the [workspace configuration](../../otto.toml) defaults to local agent sources. At the observed Otto main, [workstreams.py](https://github.com/banodoco/otto/blob/2c7f60e73b2bf6521e15a3365048d7e56e52e444/otto/workstreams.py) calls local discover_documents; [builder.py](https://github.com/banodoco/otto/blob/2c7f60e73b2bf6521e15a3365048d7e56e52e444/otto/skills/builder.py) builds from that same configured source root. The starter front door directs agents to a Python locator outside their workspace; [issue #44](https://github.com/banodoco/otto/issues/44) records a sandbox refusal. [#26](https://github.com/banodoco/otto/issues/26) records missing common skill build entry; [#27](https://github.com/banodoco/otto/issues/27) records guidance divergences. [PR #53](https://github.com/banodoco/otto/pull/53) merged navigation as `e19b0857c89daa8685c691d54934dd97de8991c4`; use its accepted implementation and tests. Astrid-dev's [start-session procedure](https://github.com/banodoco/astrid-dev/blob/main/agent/shared/workstreams/start-session.md) contains reusable launch mechanics mixed with release-specific scope; Otto already owns packet dispatch and board rules. [#46](https://github.com/banodoco/otto/issues/46) records duplicated pin/CI setup; [#38](https://github.com/banodoco/otto/issues/38) records adoption gaps. Standard and loop manifests exist in Otto; the starter copies the common project pack at creation, so a later pin is not automatically a new template selection mechanism.

**Approach:** Recommend resolving the local and installed document sources into one provenance-bearing inventory, without copying guidance into workspaces. Reuse canonical parser, package ownership and common views; keep explicit local authority overrides distinct from packaging. Prefer a small public discovery/read interface so agents do not need an internal Python import or arbitrary external filesystem access. Coordinate release/lane delivery RD-1 before accepting setup/template interfaces; foundation supplies the common mechanism and delivery supplies the complete workflow. Final adoption/bootstrap retirement belongs to delivery RD-7, not F-5. Preserve existing skill namespaces; define an explicit collision/override contract before changing generated names. Make setup and templates use existing packaged resources and checkers. A one-time copy of Astrid-dev would create stale guidance and arbitrary domain assumptions; a local-only workaround would leave every subsequent workspace with the same defect. Do not generalize product policy or introduce a second framework.

**Challenge:** The operating-layer shape had an independent review on 2 December 2026 ([review](evidence/operating-layer-review.md), ACCEPT WITH CHANGES, all eleven findings accepted). The rest of the contract still needs its independent simplification critique. Challenge the smallest viable guidance resolution, the necessity of a new public read surface versus existing CLI, version-aware generated package ownership and explicit replacement semantics, setup pin evidence and the upgrade boundary for templates. Consume merged PR #53 before changing the resolver; no foundation design review performed.

**Proof and limits:** Use existing Otto clean-wheel and upgrade tests, workstream/skill tests, built-in template tests, board and runner checks. Add only missing focused regression and behavioral cases in the current runner. Preserve case/test identity, exact results and installer ownership/refusal semantics; changed tests need explicit old-to-new rationale. Actual actor/judge runs and tool rehearsal require their separate authority. F-1 ran no local commands, tests or actor/judge scenarios. The manager's first-slice proof and the still-required final-head proof are distinguished below.

**Review rounds:** Launch accepted RS1 at most one design round and R at most one final round, zero consumed ([GO/launch](https://github.com/banodoco/otto/issues/57#issuecomment-7361043743), [manager Run start](https://github.com/banodoco/otto/issues/57#issuecomment-7362090766)). Both are independent nonauthor reviews under the [lane rule](../../releases/workspace-delivery/briefs/workspace-delivery.md#chatgpt-option). F-1's read-only inventory helpers are not review rounds. More review needs the existing owner gate.

**Run start:** Launched for F-1 under [GO #57/7361043743](https://github.com/banodoco/otto/issues/57#issuecomment-7361043743). Continuing manager `otto-foundation-manager` recorded the owner's local Codex-app session `01a2390c-9abe-7233-9ad3-9dc43c061daa`, clean Otto checkout `/Users/peteromalley/Documents/Codex/2026-12-03/gi/work/otto`, and main/project base `67502ac087263b859605f64278458abacc9cab20` in [Run start](https://github.com/banodoco/otto/issues/57#issuecomment-7362090766). The [author-start receipt](https://github.com/banodoco/otto/issues/57#issuecomment-7362270886) records the F-1 ChatGPT chat and visibly selected 6 Pro mode. The manager owns checkout proof, cadence and later integration; this author is connector-only. Board [#57](https://github.com/banodoco/otto/issues/57), advisor `otto-workspace-orchestrator`, destination `project/complete-workspace-foundation`. Pending design choices remain at RS1. No actor/judge, tag or consumer-pin action is granted.

## Owner decisions

- [x] D-release-setup — Owner accepted the fourth release/lane delivery project and a proper enclosing release, asked to determine the lane sequence, then required a final rerun of import/adoption transferring these existing projects in place (2 December 2026, direct conversation). [Release master](../../releases/workspace-delivery.md) and delivery RD-7 own the shared acceptance; retain this project's identity, live progress, decisions, holds, reviews, evidence, board and branch. Actual sessions and pending design/publication choices remain recorded at their gates.
- [x] D0 — Owner requested Otto itself provide the common foundation, not a copy or implementation unique to Astrid-dev; keep the change-aware validation project in Otto. 2 December 2026, direct conversation. 
- [x] D-lane — Owner requested one lane for the three projects with Astrid-style skills, managers and an orchestrator, 2 December 2026. Lane setup and launch preparation are recorded in the [canonical brief](../../releases/workspace-delivery/briefs/workspace-delivery.md); this is not evidence that a persistent session or design review ran.
- [x] D-operating-layer — The owner accepted the operating layer as the shape of common guidance. The run contract shrinks to a short operating contract with precedence, laws and the authority table. Settings, triggered procedures and references move to their own homes, with workstream parents and generated role sections. The owner handed this to this project as its organising decision, asked for aggressive migration, and left the authority-table copies to the orchestrator's judgment (2 December 2026, direct conversation with the workspaces orchestrator). Design, independent review and dispositions: [operating-layer.md](evidence/operating-layer.md). F-1 inventories against it, and RS1 may refine names and metadata but does not reopen the shape.
- [x] D-default-generic — Workspaces can adopt everything generic that astrid-dev has proved, starting with the vision structure. They are not obliged to, but `otto new` includes it by default (owner, 2 December 2026, direct conversation with the workspaces orchestrator). F-4 carries it; astrid-dev adoption's AD-1 lists the candidates.
- [ ] D1 — Confirm the proposed resolved guidance and skill identity contract, template upgrade behavior, and one focused review before releasing. Owner requested the outcome; detailed implementation and run authority remain pending.

## Source identities

The following are historical planning observations; the F-1 dispatch snapshot below supersedes them for this task.

Lane setup starts from Otto `3e3c628701a65457b578cfa9c8608b3c349f1200`, after contribution planning #55. Navigation #53 is already merged as `e19b0857c89daa8685c691d54934dd97de8991c4`; the initial planning assumption that navigation was still ongoing is superseded. Pin actual project/task bases after lane setup lands, and consume the merged navigation implementation and tests.

Observed Otto main [2c7f60e7](https://github.com/banodoco/otto/tree/2c7f60e73b2bf6521e15a3365048d7e56e52e444); dev pin v0.3.0 [2c444949](https://github.com/banodoco/otto/tree/2c444949cf8a691431345c2199ca7df08ca8b65c). Astrid-dev observed main [dd4f4fbc](https://github.com/banodoco/astrid-dev/tree/dd4f4fbc1275ec813729dba8d480b2e9db2b5368) and Astrid Marketing [c9a62f9a](https://github.com/banodoco/astrid-marketing/tree/c9a62f9a1add8f298c00b090d0a94fab8f43eb87). Reverify at dispatch; observations are not approved implementation bases.

## References

- [Plan 113](https://github.com/banodoco/astrid-dev/blob/main/plans/113-cloneable-workspace-template/plan.md), TP-8 already delivered the common agent-test runner.
- Plan 114 is cancelled by the [owner stop](https://github.com/banodoco/astrid-dev/issues/2360#issuecomment-7353489430). DD-5/DD-8/R and the 4 December rename are not dependencies; retain already-landed DD-1–4/DD-6/DD-7/RS1 work. The old planning references are superseded, not a reason to take over their implementation.
- Plan 117 landed via [#2665](https://github.com/banodoco/astrid-dev/pull/2665) at `03c0903fb3b892e47d83d04a2fc92f0dc934dc4a`; [#2681](https://github.com/banodoco/astrid-dev/pull/2681) at `c9daf49b970c798d92780b94c091154113bd24e9` records completion and hand-opened-board repair. Preserve transition assertions, legacy receipt handling and exact board identity; remaining declaration callbacks belong to declared-transitions DT-5/7/8, not F-1. Plan 119 is queued/unassigned with no implementation start; preserve its future board/handover seam.
- [Change-aware validation](../change-aware-validation/plan.md) owns test selection and CI speed; [Dev #2597](https://github.com/banodoco/astrid-dev/issues/2597) tracks adoption.
- [Otto #32](https://github.com/banodoco/otto/issues/32), [#38](https://github.com/banodoco/otto/issues/38), [#44](https://github.com/banodoco/otto/issues/44), [#46](https://github.com/banodoco/otto/issues/46), [#47](https://github.com/banodoco/otto/issues/47), [#48](https://github.com/banodoco/otto/issues/48), [#53](https://github.com/banodoco/otto/pull/53). Recheck each issue against current source; do not silently expand this project's scope to all of them.

## F-1 — Inventory and shared identity candidate

**Evidence:** [F-1 inventory and migration contract](evidence/f1-inventory.md). It contains exact tagged/source/workspace inventories, the Dev/Marketing comparison, current local-only discovery/build analysis, one inherited/local identity contract, accepted decision-to-home and live-link-to-decision maps, ownership overlaps, named collision/unsafe-install controls and manager reproduction instructions. It is an RS1 candidate, not an implemented interface.

**Authorized scope and branch:** `task/complete-workspace-foundation/F-1`, cut from `project/complete-workspace-foundation@67502ac087263b859605f64278458abacc9cab20`. [Reservation](https://github.com/banodoco/otto/issues/57#issuecomment-7362254384) is only this inputs.md and evidence/f1-inventory.md. No implementation, task row, other project, consumer pin, tag, publication setting or live/paid work changed. No PR is opened by this author.

### Exact F-1 source snapshots

| Surface | Immutable identity / use |
| --- | --- |
| Otto task/base source | 67502ac087263b859605f64278458abacc9cab20; tree ce7f76df23d1ff32bc49806fb515e46c53161757 |
| Otto v0.3.0 tag | 2c444949cf8a691431345c2199ca7df08ca8b65c; tree 23e0e7b7f4d4e9cc6f990f9c56f2551dc9b14169 |
| Astrid execution/comparison pin | 7d7fea983e689240a2d9abc9c1770a98e358024f; tree d4f916aa0d302e4683e42c583bd345095f0f3673 |
| Later Dev observed main | 9fabaff341c52d63d15bd681a1cd9161b6c5dcfb; tree 776a6e97c9e15b433dc38950905bee1eb6463ff3 |
| AD-1 consumer snapshot | ca595a399688a834c97cbd755d135dcea7ced882; tree 1a216b0106bf6d6605a7a621e77d5749cedfbcf1; unchanged guidance/config/setup/rule-homes, newer transition/release records |
| Marketing comparison | c05b6c73394e83f2993bcbc033a0951e8de84b35; tree ca27ff62eb269eaf6d0df037fc0fe563772dbc1c |

The tag, source version text, configured pin and actual installed artifact are separate identities. No runtime installation or uncommitted workspace state was observed by the author. All three required repositories were readable; Otto reported push permission and accepted branch creation/fast-forward evidence commits. The evidence's §2 includes the blob/source trace and bounded later delta.

### Proposed contract and join disposition

F-2 should use one canonical reader for package and configured local guidance, expose complete source/provenance, retain stable namespaces, and refuse collisions unless an explicit same-kind replacement is declared. Metadata ties shallow workstream parents and role/setting applicability to one selector used by discovery and generated role views. The accepted short operating contract, settings, procedures and references each have one authoritative home; no redirect/stub or extra run-contract content is proposed.

F-3 owns the single setup/adoption preview/apply and ownership boundary. Its result must identify exact changed paths/identities, refusals, preserved state, rollback scope and repeat no-op. F-4 creates new canonical standard/loop instances from the current package; authored existing packs are preserved. Vision structure is default-on with an off control. Current parser/CLI/setup do not yet implement the proposed new metadata, full inherited reader, general unreleased-pin refusal or general inherited-copy detector; those need implementation and named proof.

The [orchestrator relay](https://github.com/banodoco/otto/issues/56#issuecomment-7362342839) delivered F-1's four interface questions. [RD-1's response](https://github.com/banodoco/otto/issues/56#issuecomment-7362464435) accepts identity/context, one mechanism, creation-only templates and guidance/adoption boundaries. F-1 [accepted those behavioral obligations](https://github.com/banodoco/otto/issues/57#issuecomment-7362667858) for the joint RS1 candidate, explicitly answering that bounded preview/apply/no-op and creation-only packs are required interfaces. The [manager relayed the acceptance](https://github.com/banodoco/otto/issues/56#issuecomment-7362727801) and [RD-1 explicitly reconfirmed agreement](https://github.com/banodoco/otto/issues/56#issuecomment-7362775722). The joint behavioral interface is agreed, including truthful partial-effect/uncertain-outcome recovery rather than an atomic rollback promise. Both RS1 dispositions still govern names/formats, active-state mapping and finalization before F-3/F-4.

[AD-1 requirements](https://github.com/banodoco/otto/issues/56#issuecomment-7362631112) are incorporated in evidence §9.1: retain Dev paths/vocabulary, local product laws/model/host settings/procedures and complete consumers (rule-homes, views, cases/covers/brief hashing, submit policy pins, live records). Generic contribution forms, case/run-sheet structure and generated navigation are bounded starter candidates with their existing owners; speed/sweep are conditional, not mandatory new scope. Local public feeds, deployment/GPU qualification, provider secrets and publication permission remain local. Every live path and decision must map before AD-2 removes generic copies.

RD-2 composes opt-in release/lane structure through F-3/F-4 without a second importer or task-record system. Preserve all five lane projects, existing queues, holds, finite review consumption, decisions/evidence, boards/cursors, branches and writers. F-5 finishes independently; only RD-7, after M2 and fresh custody, performs actual populated transfer/no-op and retires bootstrap.

### Proof receipts and claims left

The first evidence head was `af62cc2b7730500fd24fd95a50e626642610e949`, tree `a32c8654f8153a3cee0df007df67ea19b80fb44e`. [Manager proof #57/7362410632](https://github.com/banodoco/otto/issues/57#issuecomment-7362410632) records these actual results in its own clean checkout:

| Command on the first head | Manager exit |
| --- | --- |
| python3 -m otto.cli --root dev skills build | 0 |
| python3 -m otto.cli --root dev views generate | 0 |
| python3 -m otto.cli --root dev check | 0 |
| python3 -m otto.cli --root dev pipeline show delivery release:workspace-delivery | 0 |
| git diff --check | 0 |

That receipt is not author execution and does not prove the final evidence head. The final candidate SHA/tree is the author's READY-PROOF board receipt. The manager must run the same five commands on that exact head, then on its integrated project head, and record actual results. Evidence §3 additionally specifies the local-only reproduction: unfiltered workstreams JSON (source predicts exit 0/empty), manager-role JSON (source predicts exit 1/unknown role), build and skills check. Those predictions are not measured exits. No Astrid command or actor/judge scenario is part of that block.

All four requested baselines — Lead check-in, worker hand-off, owner-go refusal and review-stop selection — are **NOT RUN: actor-run authority pending before migration**. Exact existing cases/blobs and historical-receipt limits are in evidence §9.2. No retrospective verdict or all-green behavior is inferred.

Claims left at handoff: final-head manager proof and measured local-only reproduction; both RS1 dispositions on the agreed interface; later implementation/installed-release parity and fresh adoption custody; actor-run authority and baseline verdicts before migration. At this F-1 handoff, RS1 and R were 0/1 each. This author stopped at READY-PROOF; the manager owns integration and any task tick.

## RS1 — Report and disposition

**Verdict: HOLD.** Round 1 of 1 is consumed; no second independent review round is opened. The report-only review is [evidence/rs1-review.md](evidence/rs1-review.md), commit `5ab901b21267c517429bafaff4ee693f1bbf1acc`, fast-forwarded into `project/complete-workspace-foundation` from `review/complete-workspace-foundation/RS1`. Verified parent is the reviewed project head `dae8de72557f2c698b6d7c6ddda703ca7e272c4b`; the report branch changed only this report file.

**Manager dispositions and bounded follow-up requests:**

1. **Blocking, accepted.** Record the joint F-1/RD-1 interface and selected-current-state mapping owner/source without granting implementation authority. Requested as RS1-F1, route S, on [board #57](https://github.com/banodoco/otto/issues/57#issuecomment-7365119048); coordinate with delivery.
2. **Blocking for F-4, accepted.** Bound each AD-1 generic starter candidate to reuse, a missing common increment and owner/join, or a reasoned deferral. Preserve the existing vision default-on/off decision and conditional speed/sweep. Requested as RS1-F2, route S, on [board #57](https://github.com/banodoco/otto/issues/57#issuecomment-7365119396); open requirement ownership remains to be named with AD-1, contribution and delivery managers.
3. **Blocking, accepted.** Correct the route-table crosswalk to its sole-home rule while keeping OC4 for accountable-session selection. Requested as RS1-F3, route N, with the two nonblocking source-locator corrections, on [board #57](https://github.com/banodoco/otto/issues/57#issuecomment-7365119755).
4. **Blocking for the F-2 handoff, accepted.** Define semantic parent resolution when a qualified parent is replaced and give the positive/refusal case; ordinary Markdown links keep their source origin. Requested as RS1-F4, route S, on [board #57](https://github.com/banodoco/otto/issues/57#issuecomment-7365120108).
5. **Nonblocking, accepted as a later F-2/AD-2 acceptance detail.** Name the protected common-law replacement targets and bounded refusal controls, distinguish setting overlays from whole-document replacement, and retain the limit that no general semantic-copy detector is proved today.
6. **Nonblocking, accepted.** Correct the starter path and mailbox locator as part of RS1-F3; these do not change implementation or test assertions.

The report's four blocking findings remain open pending their bounded dispositions and fix checks. F-2/F-3/F-4 joins remain held as specified by the lane. Report integration and these requests do not settle D1 or authorize implementation, actor/judge runs, installation, publication or consumer promotion.

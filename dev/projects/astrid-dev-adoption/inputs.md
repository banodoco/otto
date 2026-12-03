# Inputs — Adopt the workspace delivery release in astrid-dev

[Plan](plan.md) · [Tasks](tasks.md)

## Planning evidence

**Scope decision:** On 2 December 2026, in direct conversation with the workspaces orchestrator, the owner added astrid-dev adoption to the workspace delivery release. The owner's words: the end state "for everything should be that it's adopted properly into astrid-dev". The lane is not to launch yet.

**Prior art:**
- astrid-dev main [`2703c354`](https://github.com/banodoco/astrid-dev/tree/2703c354) pins Otto v0.2.0 at `3518cfad`. It has 100 Python scripts of about 26,000 lines, 53 agent documents, workflows `auto-merge`, `claim-project`, `docs`, `issue-intake` and `review-intake`, and project, release, gap and product-PR templates.
- [Validation's D0](../change-aware-validation/inputs.md#owner-decisions) already places that project's astrid-dev adoption in Otto (CI-4), with astrid-dev tracking it in [#2597](https://github.com/banodoco/astrid-dev/issues/2597).
- The [release master](../../releases/workspace-delivery.md#carry-forward-and-closure) previously left astrid-dev adoption to its owners after the release.
- astrid-dev Plans [114](https://github.com/banodoco/astrid-dev/tree/2703c354/plans/114-dev-declares-its-structure-once), [117](https://github.com/banodoco/astrid-dev/tree/2703c354/plans/117-workflow-cli) and [119](https://github.com/banodoco/astrid-dev/tree/2703c354/plans/119-board-message-delivery) move parts of the same ground.

**Approach:**
- **Chosen:** one Otto project, with one adoption task per Otto project, and astrid-dev changes landing as astrid-dev PRs. This follows validation's D0 and keeps one owner for "adopted".
- **Rejected:**
  - Adding an adoption task to each project: four managers would each own a slice of astrid-dev, and none would own the whole result.
  - An astrid-dev plan in astrid-dev's own release: it would make Otto's release close on work it does not track.
  - Leaving adoption to a later pin bump: the old copies would stay indefinitely.

**Challenge:** An independent read-only review on 2 December 2026 returned HOLD with eight findings, all accepted and fixed before merge:
- closure is limited to what the four accepted projects ship, with declared-transitions work left to DT-5, DT-7 and DT-8;
- the claim workflow is replaced only if claim automation shipped and astrid-dev approved it;
- Gate C closes RD-7, not the release, and Gate B transfers this project's in-flight state;
- AD-2 to AD-4 run in parallel, each on a released package containing its component;
- landing windows are approved by astrid-dev's owner;
- this project's shape is the planner's choice, not the owner's;
- the vision states the boundary and links the layer rule, without repeating it;
- agent-test cases and enforcing checks are named at AD-1, and missing ones are labelled proposed work.

**Proof and limits:** See [plan completion](plan.md#completion). Agent tests use astrid-dev's runner with fresh actors and separate judges. Live automation claims are reported separately from scratch-repository evidence.

**Review rounds:** RS1 at most one, round 1 used with ACCEPT; R at most one, zero used.

**Run start:** Prepared, not launched. Manager slot `otto-adoption-manager`; board and astrid-dev tracking issue to be opened at launch. First card AD-1, after the lane's preflight.

## Owner decisions

- [x] D0 — astrid-dev adoption is part of this release's end state, and the lane is not launched yet (2 December 2026, direct conversation).
- [ ] D1 — Landing windows. Each adoption PR lands in a window approved by astrid-dev's owner. Recommend that the Astrid release lead proposes windows between releases, avoiding freezes. Pending the owner's confirmation.

## Source identities

Observed: astrid-dev main `2703c354`; Otto main `1ef45e46`. These are not implementation bases. Pin the actual bases at dispatch.

## AD-1 inventory and proposed contract — 3 December 2026

The planning/run-start statements above are historical. The manager's [GO AD-1](https://github.com/banodoco/otto/issues/72#issuecomment-7361940165) and the author's task start authorize this one read-only inventory and its evidence/inputs writes. The [lane brief](../../releases/workspace-delivery/briefs/workspace-delivery.md) and [execution bindings](../../releases/workspace-delivery/references/astrid-execution.md) govern; no implementation, review commission, actor/judge rerun or live/costly work is inferred.

- **Exact source:** astrid-dev main `ca595a399688a834c97cbd755d135dcea7ced882`, tree `1a216b0106bf6d6605a7a621e77d5749cedfbcf1`. The actual consumer pin is already Otto `v0.3.0` / `2c444949cf8a691431345c2199ca7df08ca8b65c`; the older v0.2.0 observation remains prior art.
- **Exact author base:** Otto `67502ac087263b859605f64278458abacc9cab20`; branch `task/astrid-dev-adoption/AD-1`. The connector verified Otto push permission, read the pinned worker source, and created this branch at the base. The manager runs candidate/merged-tree proof in its own Otto checkout.
- **Evidence:** [inventory contract](evidence/ad-1-contract.md), [5,892-path disposition register](evidence/ad-1-inventory.tsv), [explicit classification rules](evidence/ad-1-classification.json), [reference locator](evidence/ad-1-reference-audit.tsv), [baseline explanation](evidence/ad-1-baseline.md), [per-case actor/judge register](evidence/ad-1-agent-baseline.tsv), and [reproducible focused proof](evidence/ad-1-proof.md). Every tracked path has a disposition and concrete reason; every production script, agent document, template and workflow has an explicit boundary.
- **Overlap decisions:** Plan 117 is completed (`03c0903fb3b892e47d83d04a2fc92f0dc934dc4a`, completion `c9daf49b970c798d92780b94c091154113bd24e9`). Plan 114 was cancelled on 2 December; its stale active record and rename window do not authorize a rename or a DD-5/DD-8 wait. Plan 119 remains queued/unassigned with Run start pending. Declared-transitions DT-5/7/8 own later callbacks/pin migration outside this lane. Preserve landed assertions and local board/host seams.
- **Baseline:** Plan 117's final sheet records 9 pass / 26 fail / 3 not run. The complete historical register covers all 51 current cases plus five additional preparation-sheet failures, without collapsing conflicting results. No current all-green claim is made. Reruns: **actor-run authority pending**.
- **Producer requirements delivered:** [foundation](https://github.com/banodoco/otto/issues/56#issuecomment-7362998755), [delivery](https://github.com/banodoco/otto/issues/56#issuecomment-7362999119), [contribution](https://github.com/banodoco/otto/issues/56#issuecomment-7362999538), [validation](https://github.com/banodoco/otto/issues/56#issuecomment-7363000026). Foundation/delivery's [behavioral interface agreement](https://github.com/banodoco/otto/issues/56#issuecomment-7362775722) is input to their joint RS1 candidate, not implementation acceptance.
- **PR boundaries and order proposed:** one producer adoption per astrid-dev PR; separately identifiable pin commits; AD-2/3/4 parallel only with disjoint function reservations and each producer's accepted released component. AD-4 first consumes RD-7's accepted actual transfer method. CI-4 owns selector adoption; AD-5 joins it after the other adoptions and M2. Preserve populated canonical records; do not regenerate authored packs or create another importer.
- **D1 is still pending:** recommend owner-approved maintenance intervals after Release 16 announcement, with the current Release 17 Lead confirming qualification/capacity compatibility. The recorded R16 freeze is 3 December 09:00 Europe/Berlin; R17's recorded hosted-run hold runs from that freeze until R16 announcement. Refresh release records and custody at dispatch. Do not reuse the cancelled Plan 114 rename window. Planning estimates are AD-2 3–6 days, AD-3 2–3, AD-4 3–5, AD-5 1–2, excluding unapproved proof and behavior repair; the manager should split cards exceeding three days before dispatch. AD-1 changes no task row.

The dispositions and windows are proposals for the existing RS1 and named owners. General reintroduced-copy and released-pin refusal gates are explicitly **proposed** work; the current local checks do not prove them. Generic starter candidates include vision structure/summary, project/gap/loop packs, release/lane composition, contribution forms, generated discovery/navigation and behavioral evidence scaffolds; product payloads, App publication and paid qualification stay local. The detailed contract records each source and receiver.

## RS1 — AD-1 contract review

The independent [RS1 report](evidence/ad-1-rs1-review.md), commissioned by #72 comment [7364662839](https://github.com/banodoco/otto/issues/72#issuecomment-7364662839), reviewed candidate `56cd55047b404ff0c9ddd588f813ec003b08a7c6` against astrid-dev source `ca595a399688a834c97cbd755d135dcea7ced882`. **Verdict: ACCEPT; no blocking findings.** The review report and this manager decision do not authorize AD-2/3/4, owner-approved landing windows, actor/judge reruns, publication or live activation.

- **Finding 1 — adopted as an AD-4 preservation check.** The contract now names Plan 117's legacy closure-format incompatibility. At AD-4 dispatch/apply, the manager must identify one representative historical closure and record whether the current command supports it or refuses and needs manual reconciliation. Preserve old bytes; do not fabricate closure evidence or reopen DT callback work. The requirement was relayed to delivery in [#56 / 7365593014](https://github.com/banodoco/otto/issues/56#issuecomment-7365593014).
- **Finding 2 — adopted as a provenance clarification.** The baseline narrative now states that the actor/judge model fields on the three not-run cases are intended source bindings, not observed sessions. The static proof requires those rows to have no actor reports or judge records and to retain their upstream error record. Verdicts and raw source metadata are unchanged.
- **Finding 3 — adopted as an ownership clarification.** The contract now assigns the Dev-side runner migration to the adoption manager, with F-5 as inherited-runner proof/seam and CI-4 as selector consumer. The inventory's owner field continues to name producer/consumer touchpoints; it does not transfer Dev-local cleanup away from AD-2/AD-5.

No finding changes the accepted AD-1 boundaries or authorizes implementation outside the existing task order. Each non-blocking correction is recorded above and linked to its report finding.

## References

- [Operating layer](../complete-workspace-foundation/evidence/operating-layer.md), the shape that AD-2 adopts.
- [Transfer checklist](../release-lane-delivery/transfer-checklist.md) and [adoption contract](../release-lane-delivery/adoption.md), the method that AD-4 reuses.
- [Layer rule](../../../guidance/workstreams/improve.md#which-layer-otto-or-the-workspace).

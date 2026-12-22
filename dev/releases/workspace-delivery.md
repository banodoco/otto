# Release — Complete workspace delivery

<!-- block:delivery-links:start -->
<!-- Generated view: delivery-links-release-workspace-delivery; sources: release, lane and project records. Do not edit. -->
[Strategy](../strategy.md) · [Workspace delivery](workspace-delivery/briefs/workspace-delivery.md)
<!-- block:delivery-links:end -->

**Release:** workspace-delivery

**Status:** done

**Owner:** POM

**Release lead:** otto-workspace-orchestrator, also the single lane's orchestrator; actual session [session_011EzfW1Lc24EARJQsmbgNfo](https://claude.ai/code/session_011EzfW1Lc24EARJQsmbgNfo) (2 December 2026)

**Board:** [#56](https://github.com/banodoco/otto/issues/56)

**Package version:** not selected; package milestones below are separate from this organizational release ID

**Owner direction:** On 2 December 2026 the owner accepted the additional release/lane delivery project, asked to set up the lane under a release and determine its sequence, and required a final rerun of import/adoption to transfer the existing projects. This records accepted setup and outcome; actual implementation sessions, design gates and package publication decisions are recorded at their gates.

**Scope change (owner, 6 December 2026):** the [astrid-dev adoption](../projects/astrid-dev-adoption/plan.md) leaves this release. It is planned and queued to run on its own afterwards ([release order](README.md#release-order)). Where this page requires astrid-dev's adoption (cut line, final acceptance, qualification), that requirement moves with the project; this release closes on its four Otto projects.

## Closure

Closed by `otto-lead` on 10 December 2026. The source-tree `delivery-qualification` transition checked `relationship-validity`, `delivery-qualification-policy` and `exact-qualification` with no errors against planning source `05ad106472f222e34d8698ed633fdad5ac292246`, published candidate `6587318bf07f201d215f6ca859b29c3777e3d076` (`v0.4.0`) and the [immutable closure evidence packet](workspace-delivery/evidence/closure.json). The intervening main changes do not touch this release, its lane or its four project ledgers.

CI-5S and CI-5T retain their canonical identities, review counts, branch/head, history and `otto-validation-manager` custody in the explicitly unassigned validation backlog. SW-7 and SW-8 remain with the organisations release. Live handoff, cold-read and wake limitations remain recorded; closure does not authorize a routing switch, new task GO, package publication or consumer migration.

## Intent

Make Otto's complete working structure transferable: inherited guidance and setup; releases and lanes governing canonical projects; safe contribution handling; and trustworthy proportional validation. Otto dev is the first populated acceptance consumer. The final result is proven by rerunning the completed import/adoption on these existing projects and resuming their workflow through inherited Otto guidance.

This master owns release scope, package/adoption gates, qualification and release-wide rulings. The lane owns execution order, reservations and manager handoffs. Project packs own scope, decisions and task progress. The same planned agent holds lead and orchestrator responsibilities for this one lane, using board #56, without creating an extra host or widening its authority.

## Included projects

The included set is the five canonical projects in the [lane's membership table](workspace-delivery/briefs/workspace-delivery.md#relationships). That table is the one authored lane-to-project relationship source; this release reaches those projects through its lane relationship below. The lane's [project registry](workspace-delivery/briefs/workspace-delivery.md#projects-and-roles) links their plans, queues, managers and branches.

Together they deliver foundation, release/lane delivery, contribution automation and change-aware validation. The fifth, [astrid-dev adoption](../projects/astrid-dev-adoption/plan.md), carries each of them into astrid-dev, because the owner set the end state on 2 December 2026: everything ends adopted properly in astrid-dev. Existing projects keep their paths and identities. The fourth project adds the missing complete delivery outcome; it does not replace the others.

## Lanes

| Lane | Brief and order | Board | Orchestrator |
| --- | --- | --- | --- |
| workspace-delivery | [Canonical brief](workspace-delivery/briefs/workspace-delivery.md); inventories together, foundation interfaces first, dependent joins and final adoption | [#56](https://github.com/banodoco/otto/issues/56) | otto-workspace-orchestrator; launched 2 December 2026 on the [ChatGPT option](workspace-delivery/briefs/workspace-delivery.md#chatgpt-option) |

One lane is appropriate because the projects share guidance, setup, CLI/configuration, packaging and proof. Separate managers reserve functions and advance independent work; the lane resolves joins. No second lane or duplicate project queue is created.

## Cut line

- Required: complete release/lane/project structure and inherited procedures; truthful required proof; preservation of existing work; actual RD-7 adoption and second-run idempotence; an explicit remaining-claims disposition.
- Optional extraction remains optional: extra project-template types, automatic claims and generated refresh. Their omission must follow the owning project's scope decision and preserve ordinary contribution paths.
- Missing host capability is reported with the supported manual handoff; it is not disguised as unattended execution. A new scheduler is not a completion prerequisite.
- The lead may coordinate in-scope order and reservations. Moving a promised outcome out of the release, changing completion or accepting an unresolved consequential limitation goes to the owner.

## Package milestones

| Milestone | What must exist first | What it enables | What it does not claim |
| --- | --- | --- | --- |
| M1 — prerequisite selector package | CI-3 and its accepted RS1, the exact selected implementation and dependencies qualified for publication; publication decision naming the immutable tag/commit | CI-4 can adopt the released selector in Dev after the existing Plan 114/117 gates; CI-5/CI-6 follow | Validation project complete, final four-project integration, or Otto dev adoption |
| M2 — integrated delivery package | Foundation R, contribution R, validation R, and delivery's release-ready R on the actual joined package candidate; installed RD-6 rehearsal and reviewed adoption delta; exact publication decision | RD-7 can install the released package and rerun adoption on the existing Otto workspace | RD-7 ran, consumers adopted it, or this organizational release is complete |
| Final organizational acceptance | Actual RD-7 preservation/installed-handoff receipt, second-run no-op, bootstrap retirement carried to SW-7 and SW-8 (owner, 6 December 2026), all project completion evidence and resolved qualification claims | Close this release and hand off remaining local consumer actions | Astrid Marketing's pin change, which its owner makes, or unsupported unattended operation |

M1 may use immutable successor packages if later selector fixes require another real consumer pin. Never move a tag. Package numbers are chosen at publication, not invented here. A package milestone cannot wait for the consumer/adoption proof that needs that very package. Existing owner/delegated authority is reused; missing reserved publication decisions are brought with exact candidates and evidence.

## Qualification

The release lead receives every project's claims left and maps them to a covered promise, a named remaining check or an explicit limitation. The [delivery project's RD-6/R/RD-7](../projects/release-lane-delivery/tasks.md) own integrated rehearsal, release-ready review and actual adoption. This section is the release acceptance bar, not another task ledger.

| Promise | Required receiver and evidence |
| --- | --- |
| Inherited foundation works after install/upgrade | Foundation F-5/R: exact installed inventory, root/nested and populated-upgrade controls, preserved local content and bounded handoff |
| Release governs lane and canonical projects | Delivery RD-4/RD-6: missing-parent/membership and conflicting-active-lane refusals; backlog/history/continuation controls |
| Safe contribution handling | Contribution CA-6/R: preserved regression guarantees, per-repository policy and setup proof, separately reported actual live claims |
| Efficient complete proof | Validation CI-5/CI-6/R: full/selected parity and measured result on actual integrated inputs, complete census and missing-result refusal |
| Whole workflow is usable | Delivery RD-6/R: installed release-to-task handoff, replacement, independent declared review, qualification of exact candidate and remaining-claims receiver |
| astrid-dev runs on the release | Adoption AD-5/R: astrid-dev pinned to a released package, checks and agent tests green on their original expectations, every generic copy deleted or kept with a recorded local reason, no local Python for functions Otto covers |
| Existing projects actually transfer | Delivery RD-7: [transfer checklist](../projects/release-lane-delivery/transfer-checklist.md) and [adoption contract](../projects/release-lane-delivery/adoption.md), exact M2 installed, same release/lane/project/task state and boards/branches, clean-clone rehearsal, second import no-op, inherited-only live references |

The declared graph checks record existence and relationship bounds; RD-4 adds local current-assignment and completion preflights. Qualification below uses the same registered check/view/transition seams. Actual owner-go authenticity, accepted proof and custody remain independent responsibilities under the [bootstrap](workspace-delivery/references/astrid-execution.md). Do not report a generic graph check or preflight as full workflow proof.

### Exact qualification preflight

The [inherited qualification workstream](../../guidance/workstreams/release-qualification.md) supplies the common procedure. The local adapter consumes the following release-owned coverage table (IDs identify claims, not tasks). A `pass` requires observed proof; `owner-disposition` requires either that proof or an explicit accepted owner limitation, including the remaining scope. It cannot waive candidate identity, the integrated required checks, adoption or the release cut line.

| Gate | Claim | Receiver | Requirement |
| --- | --- | --- | --- |
| M1 | candidate-build | otto-validation-manager | pass |
| M1 | installed-package | otto-validation-manager | pass |
| M1 | selector-ci3-rs1 | otto-validation-manager | pass |
| M2 | candidate-build | otto-delivery-manager | pass |
| M2 | installed-package | otto-delivery-manager | pass |
| M2 | m1-publication-and-ci4 | otto-validation-manager | pass |
| M2 | foundation-f5-r | otto-foundation-manager | pass |
| M2 | foundation-actor-judge | otto-workspace-orchestrator | owner-disposition |
| M2 | contribution-ca6-r | otto-contribution-manager | pass |
| M2 | contribution-live-claims | otto-workspace-orchestrator | owner-disposition |
| M2 | validation-ci5-ci6-r | otto-validation-manager | pass |
| M2 | delivery-rd6-r | otto-delivery-manager | pass |
| M2 | rd3-cold-read | otto-delivery-manager | owner-disposition |
| M2 | rd3-host-tool-wake | otto-delivery-manager | owner-disposition |
| M2 | reviewed-adoption-delta | otto-delivery-manager | pass |
| closure | candidate-build | otto-delivery-manager | pass |
| closure | installed-package | otto-delivery-manager | pass |
| closure | m2-qualification-publication | otto-workspace-orchestrator | pass |
| closure | rd7-preservation-noop-bootstrap | otto-delivery-manager | pass |
| closure | project-completions-and-carry | otto-workspace-orchestrator | pass |
| closure | remaining-claims-dispositions | otto-workspace-orchestrator | pass |

<!-- qualification-receivers:start -->
<!-- Generated view: delivery-qualification; sources: delivery.py, releases/workspace-delivery.md. Do not edit. -->
| Gate | Mandatory passes | Pass or accepted owner disposition |
| --- | --- | --- |
| M1 | 3 | 0 |
| M2 | 8 | 4 |
| closure | 6 | 0 |

This is the required coverage, not an accepted proof result. Run the selected exact-identity qualification guard; no gate is qualified by this view, a project merge, a version or a tag alone.
<!-- qualification-receivers:end -->

The lead receives the exact source, integrated candidate commit/tree, proposed version, the candidate wheel's content identity (SHA-256 of its wheel-internal `*.dist-info/RECORD`), its whole-wheel SHA-256 with the `SOURCE_DATE_EPOCH` and setuptools version it was built with, and SHA-256 of the observed installed distribution RECORD from the accountable proof owners; see [package identities](../../RELEASING.md#package-identities). The install receipt must show the exact artifact SHA-256 actually installed in the isolated proof venue, the observed RECORD digest and version; build proof must name the exact candidate and tree. `$WHEEL_SHA256` is the whole-wheel SHA-256 of the candidate's `SOURCE_DATE_EPOCH` build and `$INSTALLED_RECORD_SHA256` is the installed RECORD of the proof venue's venv: evidence of that build and that one install, not a cross-machine identity. The `candidate-build` row also records `source_date_epoch` and `wheel_record_sha256` (the content identity); the guard does not check them. The release's current advertised planning-source commit is separate from the candidate. A current proof packet may reference prior accepted receipts only with an explicit revalidation of their applicability to these identities, not by relabeling stale evidence. The packet belongs to the lead's durable proof receipt, outside the self-referential planning commit; supply its reviewed local JSON copy to the existing guard:

~~~sh
otto transition --dry-run delivery-qualification \
  --release release:workspace-delivery --gate M2 \
  --source "$PLANNING_SHA" --candidate "$CANDIDATE_SHA" --tree "$CANDIDATE_TREE" \
  --version "$PACKAGE_VERSION" --artifact "$WHEEL_SHA256" \
  --installed "$INSTALLED_RECORD_SHA256" --evidence-file "$REVIEWED_PACKET"
~~~

The packet has an `identity` object with the eight exact string keys `release`, `gate`, `source`, `candidate`, `tree`, `version`, `artifact`, `installed`; `claims` is a list of objects with the same exact `identity`, table `claim` and `receiver`, durable HTTPS `receipt`, observed `result`, and `verdict` (`pass` with `proof` naming command/venue or review, `proof_kind` (`command` or `review`), a positive integer `observations` (actual results or review observations), and integer `exit` of 0 for commands; or `accepted-limitation` only for an owner-disposition row, with durable `decision` and `remaining_scope`). The `candidate-build` row also supplies observed `built_from`, `built_tree`, `artifact_sha256`; `installed-package` supplies observed `installed_from_sha256`, `installed_record_sha256`, `installed_version`. The M2 `m1-publication-and-ci4` row and closure `m2-qualification-publication` row also supply the independently verified `publication` object: exact `candidate`, `tree`, `version`, `tag`, `tag_commit`, `artifact`, `receipt` and owner `decision`. M1 must differ from the M2 candidate/tag/artifact; at closure the published M2 must match the selected identity. Missing, duplicate, stale, failed/zero-result and wrong-receiver evidence refuses. At closure include `carry` (possibly empty), using the before/after fields below. The adapter checks consistency, exact commit/tree/version and the current advertised source, not the authenticity of arbitrary receipts: the lead must independently verify each proof and authority at its actual venue. No effect is registered; even non-dry-run cannot publish or change records. The always check and generated view only inspect required coverage.

RD-7 installs the published tag and does not match `$WHEEL_SHA256` or `$INSTALLED_RECORD_SHA256`. It builds the tag itself with `SOURCE_DATE_EPOCH` set to the tagged commit's time (`git log -1 --format=%ct <commit>`) and the recorded setuptools version, and verifies that its build's wheel-internal RECORD digest equals the recorded `wheel_record_sha256`. Its own installed RECORD is evidence of its own install only.

### Remaining claims and handoff (RD-5)

| Claim currently outstanding | Receiving owner / next gate | Exact evidence or decision needed |
| --- | --- | --- |
| Foundation's four actor/judge cases, blocked by payment error | Owner via otto-workspace-orchestrator | F-5/R deterministic evidence remains separate; actual permitted actor/judge runs or explicit owner limitation on the exact candidate. No retry or spend authorized. |
| RD-3 cold-read, actor/judge and real tool/host/wake claims | otto-delivery-manager, RD-6 and R | [RD-3 MERGED receipt](https://github.com/banodoco/otto/issues/61#issuecomment-7412657317); fresh installed cold-read and real supported handoff/host proof, or precise owner disposition where allowed. No actor/judge run by RD-5. |
| RD-3 released artifact/live install, custody/adoption and no-op | otto-delivery-manager, RD-6/R then RD-7 | Isolated installed candidate and reviewed current-source rehearsal first; actual released M2 install, custody and preservation/no-op only at RD-7. |
| M1 publication | Owner via otto-workspace-orchestrator, receiver otto-validation-manager for CI-4 | Exact M1 qualified selector commit/tree, version, proposed immutable tag, wheel/install and planning identities, qualification receipt and actual publication decision. |
| M2 publication | Owner via otto-workspace-orchestrator, receiver otto-delivery-manager for RD-7 | Distinct exact joined M2 candidate after all component reviews and RD-6/R, same identity/receipt fields and reviewed adoption delta; actual publication decision. |
| Final adoption and consumer promotion | otto-delivery-manager for RD-7; otto-adoption-manager for AD-5/R; respective consumer owner for any additional pin | Exact old/new pin, published tag-to-commit, installed artifact, reviewed delta, custody/preservation manifest, actual command results and repeated-run no-op. |

Local package publication uses [RELEASING.md](../../RELEASING.md) and its tag/version guard. The observed prior dev declaration at the RD-5 base is `v0.3.0` / `2c444949cf8a691431345c2199ca7df08ca8b65c`; that is not an observed installation. M1 and M2 candidate commit/tree, version/tag, artifact and installed identities are **not selected or proved here**. The owner accepted the route, not a specific tag or pin. The lead supplies these exact values and separate owner authorization for each publication; after verifying its actual immutable tag/commit and install, hand off M1 to CI-4 and M2 to RD-7. Neither waits for the downstream adoption it enables. Final closure requires the actual adoption and completion receipts, not only M2 qualification.


## Rulings

- **Canonical hierarchy:** release master → lane brief → existing project pack → task card. Keep one current home per fact and link upward; tasks remain cards, not separate graph records.
- **Landing:** project PRs land on Otto main under recorded run authority. Release membership does not require an Astrid release branch. Pins, tags and downstream adoption keep their distinct identities and decisions.
- **Bootstrap lifetime:** foundation F-5 proves its own common contract. The software development template's SW-7 brings the temporary Astrid binding's procedures into [Release and lane delivery](../../guidance/workstreams/release-lane-delivery.md) and the [release](../../templates/delivery/release.md) and [lane](../../templates/delivery/lane.md) delivery templates. It retires the binding and switches its live callers only after equivalent inherited guidance and a proven installed handoff; the owner's 6 December 2026 decision carried this from Delivery RD-7. Foundation closure does not wait on that retirement.
- **Bootstrap retirement is parked, not done.** Both bootstraps — this release's [`workspace-delivery/references/astrid-execution.md`](workspace-delivery/references/astrid-execution.md) and the organisations release's — and their live callers ([start page](../agent/start.md), [lane brief](workspace-delivery/briefs/workspace-delivery.md) and this master) remain in force; no caller is switched and neither bootstrap is retired. The remaining work is explicit: prove installed dispatcher discovery and an equivalent handoff, account for every binding, then switch those callers. It is gated on the organisations release reaching `T1`; the organisations release's `SW R1.8` records and tracks it. Do not retire a bootstrap or switch a caller before that gate.
- **Existing work:** adoption preserves live state, holds, review consumption and custody; never reset to today's planning snapshot or recreate project/board/branch identities.
- **Planning versus execution:** this setup records the lane and its concrete queue. A board, branch or launch prompt is not a running persistent session. Record actual host/preflight and start before dispatch.

## Carry-forward and closure

If the owner moves work, retain its canonical project/task identity, accepted evidence and consumed review budget; record the exact continuation branch/head, remaining scope and receiving owner, or explicitly unassigned state. Keep one canonical lane brief when it continues; another release can link it. Do not copy a same-named lane into another release directory and create a duplicate record.

The closure packet's `carry` list names every still-open canonical project/task (empty only when none remain). Each entry has `before` and `after` observations with unchanged `project`, `task`, `history` (SHA-256 of the preserved prior evidence/decisions/holds inventory), `progress`, `scope`, `review_used`, `review_limit`, `branch`, `head` and `remaining_scope`, plus `owner` in both observations. Record `receiving_owner` (matching the after owner), `receiving_release` (typed continuing release or explicitly unassigned backlog), and durable `decision` and `handoff` receipts. A change of owner requires actual acknowledged custody; verify the live branch/head and history digest with both custodians before accepting the packet. Never use carry-forward to waive a promised outcome without the owner's scope decision. The guard checks the current canonical open task, unchanged history and review budget, named receiver and the exact advertised continuation branch/head; it makes no move itself. Historical membership and the prior proof remain readable.

Before closure, reconcile every included project's actual completion and every open qualification claim. Keep the final evidence snapshot as historical evidence; later project progress does not retroactively rewrite what this release proved. astrid-dev adoption left this release on 6 December 2026 and runs inside astrid-dev's Release 18 ([release order](README.md#release-order)), not through RD-7. Astrid Marketing adopts by a coordinated exact pin with its owner.

## Relationships

| Relation | Target | Role |
| --- | --- | --- |
| has-lane | lane:workspace-delivery | delivery |

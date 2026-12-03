# Final import and adoption contract

[Plan](plan.md) · [RD-6 rehearsal and RD-7 execution](tasks.md) · [Transfer checklist](transfer-checklist.md)

The owner's requested final step is to rerun the completed Otto import/setup/adoption and transfer the lane's existing projects plus their existing release and lane into it. Use the transfer checklist after implementation/templates land: prove installed capability first, inventory the current records, then perform and verify adoption. Preserve the same canonical work, rather than creating empty replacement projects or treating today's snapshot as the final source.

Default rehearsal venue is a clean clone of the existing Otto repository at the accepted current source, with the exact Otto distribution installed outside the source import path. Re-cloning retains the committed release, lane and project history and removes reliance on stale local generated output. Account for uncommitted/unpushed work and active custody before using that clone as the real working copy; keep the original until preservation is verified. The accepted adoption mechanism then updates the populated copy to the new workflow. It does not clone Astrid or regenerate authored plans from fresh templates.

## Canonical projects to retain

Transfer the existing [release master](../../releases/workspace-delivery.md) and [lane brief](../../releases/workspace-delivery/briefs/workspace-delivery.md), including their identities, membership, current rulings, qualification and run bindings, together with the project packs below. [Checklist Gate B](transfer-checklist.md#gate-b--inventory-the-existing-release-lane-and-projects) is their complete preservation inventory.

| Project identity and current pack | Manager board | Project branch |
| --- | --- | --- |
| [complete-workspace-foundation](../complete-workspace-foundation/plan.md) | [#57](https://github.com/banodoco/otto/issues/57) | project/complete-workspace-foundation |
| [change-aware-validation](../change-aware-validation/plan.md) | [#58](https://github.com/banodoco/otto/issues/58) | project/change-aware-validation |
| [contribution-automation](../contribution-automation/plan.md) | [#59](https://github.com/banodoco/otto/issues/59) | project/contribution-automation |
| [release-lane-delivery](plan.md) | [#61](https://github.com/banodoco/otto/issues/61) | project/release-lane-delivery |
| [astrid-dev-adoption](../astrid-dev-adoption/plan.md) | [#72](https://github.com/banodoco/otto/issues/72) | project/astrid-dev-adoption (still in flight at RD-7: transfer its live state as it stands) |

The release and orchestrator use [board #56](https://github.com/banodoco/otto/issues/56). Reuse it and the manager boards. Do not copy their comments into a second progress ledger.

## Before changing the real workspace

1. Complete [checklist Gate A](transfer-checklist.md#gate-a--the-reusable-workflow-actually-transferred) on the installed integrated candidate after the implementation/templates land, then capture the current source commit/tree, working-tree custody, exact old pin and proposed released pin, installed artifact identity and actual branch heads. Resolve an active writer through its manager before touching its records; preserve uncommitted work.
2. Record a preservation manifest covering release/lane identities, relationships, rulings and qualification, plus project identities, canonical paths, titles, scope/completion, task IDs/dependencies/progress/evidence, owner decisions and holds, review budgets/consumption, boards/cursors, run state, branches and custody. Hash authored local guidance and historical evidence. Capture the current state again immediately before RD-7; retain changes since RD-6's rehearsal.
3. Use the accepted foundation/delivery adoption interface from an installed distribution outside the Otto source checkout. Its CLI spelling is decided during implementation; this plan invents no import command. Preview exact changes and rehearse on a disposable copy of the populated workspace.
4. Approve only the intended membership, navigation, configuration, selected pin and generated-output changes. Project links may change where necessary, but their semantic state and evidence must remain identical. Keep authored rules and explicit replacements. Identify rollback before apply.

## Apply and verify

- Verify the actual immutable tag-to-commit mapping and installed artifact. A candidate wheel version alone cannot establish a release identity. Apply the reviewed adoption delta through the accepted interface and land the bounded change by the ordinary reviewed PR route.
- Verify release → lane → the same lane projects → the same task queues, current run bindings and inherited procedure provenance. Check all active navigation, skill references and generated output. Run the exact installed checks plus a supported real manager/worker/proof-owner handoff; report cold-read and wake/resume limits separately.
- Rerun the same import/adoption on the resulting workspace. It must create no duplicate records, roles, skills or boards, reset no progress, and make no unintended authored or generated change.
- Remove the active temporary Astrid bootstrap and switch all its live callers only after equivalent full inherited guidance and handoff proof succeed. Git retains historical provenance. A discovery list alone is insufficient.
- Record the actual old/new identities, preservation comparison, reviewed changed paths, commands/results, second-run result, bootstrap retirement, remaining claims and next accountable action. RD-7 and organizational release closure require this receipt; a package tag or pre-adoption review alone is insufficient.

## Failure and rollback

Ambiguous identity, conflicting local content, foreign ownership or unavailable source/proof must stop with an actionable diagnostic and preserved custody. Stage or preflight before changes; use existing idempotent effects and report any already-applied effects honestly.

For a failed adoption, restore the previous accepted pin and revert only the reviewed adoption changes, retaining new task history and other people's later work. Do not imply that reverting files erases GitHub comments, published tags or enabled bots. Those effects have separate authority and receipts; this adoption does not enable them.

Any common implementation defect returns to its owning card and qualification. RD-7 cannot silently fix the package it is supposed to be proving.

## RD-1 setup and adoption boundary for RS1

**Behavioral boundary agreed with F-1; implementation design remains for the declared RS1 gates.** The [source trace](evidence/rd1-delivery-contract.md) and [interface request](https://github.com/banodoco/otto/issues/56#issuecomment-7362464435) define the minimal join. [F-1 accepted it](https://github.com/banodoco/otto/issues/57#issuecomment-7362667858), and [RD-1 confirmed the agreement](https://github.com/banodoco/otto/issues/56#issuecomment-7362775722). This section states required behavior, not an already implemented import command or a new serialized contract.

### One mechanism and one canonical inventory

Foundation F-3 owns generic setup/adoption, destination ownership and preview/apply behavior. F-4 owns canonical standard/loop project creation; F-2 owns inherited/local guidance identity and complete reading. Delivery RD-2 composes release/lane templates, relationships and navigation through those accepted interfaces. It must not add a second importer, resolver, template engine, authority ledger or runner.

Existing `otto new` refuses an existing destination. That refusal stays intact; it is not the final populated adoption mechanism. Existing `test_starter_upgrade.py` proves that changing an installed package can expose new common behavior while workspace bytes stay fixed; it does not prove an import. RD-6/RD-7 must supply the actual installed populated-workspace evidence.

Release delivery is selected explicitly. Ordinary release-less workspaces and unassigned backlog remain valid. A selected run names one current governing release and continuing lane while retaining historical memberships; no global exactly-one-release rule is imposed on every project.

### Preview inputs and preservation evidence

The accepted implementation may reuse existing records and receipts instead of inventing new storage. Its reviewable preview must establish:

| Input or observation | Required treatment |
| --- | --- |
| Exact source/destination and package | Workspace/repository root, source commit/tree, current pin, proposed immutable tag/commit and installed artifact/import origin. A version string alone is insufficient. |
| Canonical identities | The existing release, continuing lane, all five current project packs and each project's task IDs; preserve paths by default and record any necessary old-to-new mapping. |
| Current run and custody | Actual manager/author/proof owner, board/session/cursor, branch/head, holds, start authority, review consumption and uncommitted/unpushed work. The rehearsal snapshot must be refreshed before apply. |
| Authored data | Scope/completion, decisions, dependencies, progress/evidence, continuation and local policy; preserve semantic state and bytes outside the reviewed delta. Hash local authored guidance and historical evidence. |
| Proposed modifications | Exact bounded membership/configuration/navigation/pin/entrypoint/generated changes, their ownership and expected prior content. No regeneration of plans/tasks from today's templates. |
| Capability and review | Gate A installed proof, Gate B current inventory, exact accepted adoption delta, release-ready R and actual M2 identity. Unsupported host/actor claims remain explicit. |

The five packs include `astrid-dev-adoption`, with its live progress and board #72. RD-7 does not wait for that project to be complete before preserving it: AD-4 consumes RD-7, and accepted AD-5/R later participates in organizational release closure. This preserves the release's dependency order without a cycle.

### Apply, repeat and refusal discriminators

| Scenario | Required result |
| --- | --- |
| Clean populated clone at reviewed source and current custody | Preview is inert, identifies only intended owned changes and retains all current records. |
| Task progress, review consumption, branch head or local authored bytes changed since rehearsal | Refresh and reconcile before apply; refuse a conflicting stale proposal. Never restore the old rehearsal snapshot over live work. |
| Duplicate identity, foreign destination/install owner, ambiguous replacement or unsafe target | Refuse before destructive effects; preserve the original and identify the conflicting path/owner. |
| Later effect preflight fails | No earlier effects apply. Use the existing runner's complete preflight boundary. |
| An effect fails during application | Report completed effects and the uncertain failing target honestly; stop subsequent effects, inspect before retry, and do not claim atomic rollback. |
| Exact same installed package and adoption applied again | No unintended authored/generated delta, progress reset, duplicate records/boards/messages/roles/skills or replaced branch identity. |
| Common package/guidance changes after proof | Show new provenance and refresh affected installed proof; stale generated output or earlier evidence cannot qualify the new input. |
| Installed guidance resolves, but full procedure or supported handoff is missing | Keep bootstrap and live callers; list the exact blocked claim. F-5 or a discovery list cannot authorize retirement. |
| Equivalent inherited workflow and supported handoff succeed | Switch active callers and remove bootstrap in the same reviewed cutover; retain historical source/evidence in git. |

The current effect seam supports exact previous-content updates, rereads concurrent rows and reports partial failure; the adoption design must preserve those guarantees. It must not claim that a file revert removes external comments/tags or other people's subsequent work.

### Qualification and operational receipt

RD-6 supplies a rehearsal and reviewed proposal; R reviews that candidate and cannot certify a future apply. RD-7's receipt must record current old/new package/source/workspace identities, custody, exact proposed and actual changed paths, preservation comparison, installed checks and supported handoff, second-run result, bootstrap cutover, rollback disposition and every remaining claim's receiver. The manager verifies the actual operational head.

A defect requiring common code changes returns to its owning card and qualification, followed by a new immutable package identity where necessary. RD-7 cannot repair the package under test, widen scope, fabricate a release pin or silently adopt another workspace. Astrid-dev consumer adoption belongs to its own project; Astrid Marketing remains its owner's separate pin decision.

The [AD-1 consumer addendum](evidence/rd1-delivery-contract.md#ad-1-consumer-addendum-and-unsupported-seams) identifies retained local source/authority checks and the producer handoff AD-4 needs. AD-4 must preserve its numeric plans/releases/lane identities, Plan 117 transition behavior and consumed review history, adopt in its separately approved current window, and reuse this method only after the actual RD-7 receipt. It cannot infer a passing full workflow from the existing goal/gap/project/release/issue graph or from historical actor sheets.

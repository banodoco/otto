# Adopt the workspace delivery release in astrid-dev

<!-- block:delivery-links:start -->
<!-- Generated view: delivery-links-project-astrid-dev-adoption; sources: release, lane and project records. Do not edit. -->
[Strategy](../../strategy.md) · No lane declared
<!-- block:delivery-links:end -->

**Project:** Adopt the workspace delivery release in astrid-dev

**Goal:** Adopt the released foundation, contribution automation and validation in astrid-dev. Account for each retained local copy and hand off the later release and lane transfer to SW-9.

**Status:** queued

**Run:** inside astrid-dev's own releases, from its Release 18 (owner, 8 December 2026). It is no longer an Otto release: AD-2a, AD-RC, AD-2b, AD-3 and AD-G land as astrid-dev changes through astrid-dev's PRs, and astrid-dev switches to the [dispatch mechanism](../../releases/dispatch-mechanism.md#adoption)'s commands one family at a time. AD-4 moved to the software development template's SW-9. See the [release order](../../releases/README.md#release-order).

**Owner:** POM; manager `otto-adoption-manager`. Cards are dispatched by the lead to Claude workers ([D2, D3](inputs.md#owner-decisions)).

**Estimate:** AD-1 estimated 3–6 days for the foundation alone, so AD-2 was split into AD-2a, AD-RC and AD-2b. Each implementation card is at most three engineering days, or it is split before dispatch.

**Waiting on:**
- M2 shipped as Otto v0.4.0 (`6587318b`). Check [Otto Dev’s pin](../../otto.toml) and [Astrid’s pin](https://github.com/banodoco/astrid-dev/blob/main/otto.toml) separately. At the cut, reconcile AD-2a against the [receiving switch rules](https://github.com/banodoco/astrid-dev/blob/main/env/otto-adoption.md#when-to-switch) before proposing a pin.
- Check the [Release 18 pause and cut](https://github.com/banodoco/astrid-dev/blob/main/releases/18.md) before scheduling. At the 15 December review the release was paused and uncut. Its Lead creates the adoption pack at the authorised cut.
- AD-2b waits for AD-RC.
- Some copies wait for Otto capabilities that v0.4.0 lacks; AD-G files them as issues.

## Outcome and scope

The owner set the end state on 2 December 2026: every project in this release ends **adopted properly into astrid-dev**. Otto dev proving a project is not enough. astrid-dev, the largest real workspace, is where the [vision](../../vision.md) has to hold. It has to need no local Python for what Otto covers, and to receive every later Otto improvement by a pin bump.

Included, one adoption per project:

- **Foundation:**
  - astrid-dev pins the released package;
  - its run-contract overlay goes, leaving only local laws, setting values and local workstreams in the [operating layer](../complete-workspace-foundation/evidence/operating-layer.md);
  - its generic copies of roles, workstreams, session start, setup and templates are deleted in favour of the inherited ones, keeping only what is genuinely local;
  - generated role sections replace copied tables.
- **Later release and lane delivery:** Astrid's Lead [accepted SW-9 and the HB-9 handoff](https://github.com/banodoco/astrid-dev/issues/5140#issuecomment-8174100866) against main before T1. See the [selection at `bb3fb776`](https://github.com/banodoco/astrid-dev/commit/bb3fb7762a5a7bb3e03663d30d0a177e79d3aa71) and the [retained local rules and rollback at `19f3a2a9`](https://github.com/banodoco/astrid-dev/blob/19f3a2a9df9bc634242b3f50c0b783ed2ad14051/env/software-adoption.md). Keep current command bindings until the separate family decisions.
- **Contribution automation:** astrid-dev's planning auto-merge, review intake, issue intake and claim workflows are replaced by Otto's configured automation. Local copies are deleted only once equivalent guarantees are proved.
- **Change-aware validation:** astrid-dev's adoption of the selector stays where it is, in validation [CI-4](../change-aware-validation/tasks.md), so it is not planned twice. This project's completion joins its result.
- **Final state:**
  - astrid-dev is on the released package;
  - no local Python remains for functions adopted in this scope;
  - its agent tests pass on their original behavioural expectations;
  - every generic file replaced in this scope is deleted. Track the six approved exceptions through AD-G.

  Commands that declared transitions will cover stay with that project's DT-5, DT-7 and DT-8.

Out of scope:
- Astrid's product, releases and product policy.
- Declared transitions, whose DT-5 and DT-8 already adopt in astrid-dev.
- Astrid Marketing, which moves by an ordinary pin bump with its owner.
- Any change to astrid-dev's branch protection or required checks beyond what the adopted automation and validation define.

## Existing work and decision

The original inventory found astrid-dev on Otto v0.2.0 at `3518cfad`. It recorded about 26,000 lines of Python in 100 scripts, 53 agent documents, five GitHub workflows and its own project, release and gap templates. Its Plans 114 (declare structure once), 117 (workflow CLI) and 119 (board message delivery) already move parts of this onto Otto. [Inputs](inputs.md) records the sources, the alternatives and the owner's choice.

Until now, consumer adoption was a coordinated pin bump left to astrid-dev's owners after the release. Only validation's CI-4 planned a real Dev adoption. That leaves the release able to close while astrid-dev still runs the old copies. The owner set the outcome; the shape is the planner's choice. One adoption project, with one task per Otto project, makes adoption part of what "done" means and gives the integrated consumer result, and the work after M2, one owner. It avoids five separate consumer steps that nobody owns.

## Sequence and readiness

Refresh the AD-1 inventory at the Astrid cut. Reconcile the [environment handoff](#environment-handoff) with the actual installed pin and current assignments. Each adoption task then waits for its project's accepted outcome and a released, immutable package that contains that accepted work. astrid-dev never pins a branch or an unreleased wheel. The lane brief records these as external joins.

| Task | Starts after |
|---|---|
| AD-2a (pin and first foundation slice) | M2 (released) |
| AD-RC (run-contract homes and mapping) | AD-2a |
| AD-2b (rest of the foundation) | AD-RC |
| AD-3 (contribution) | AD-2a's pin merge |
| AD-G (Otto gaps) | any time |
| AD-5 | AD-2b, AD-3, AD-G and CI-4 |

- **Landing windows.** Under owner decision [D1](inputs.md#owner-decisions), adoption PRs land at any time except during an Astrid release freeze. Recheck overlapping work before landing. [Plan 114](https://github.com/banodoco/astrid-dev/blob/main/plans/114-dev-declares-its-structure-once/plan.md) was cancelled. Preserve its landed changes.
- **Merging.** Changes under `agent/` follow owner decision [D5](inputs.md#owner-decisions): the lead merges at exact head with all hosted CI green.

See [tasks.md](tasks.md). Recording this plan authorizes no implementation, pin change or tag.

## Environment handoff

The [Astrid inventory](https://github.com/banodoco/astrid-dev/pull/4805) extends the comparison baseline. Use the existing task boundaries and review budgets.

- **Foundation.** Compare per-root skills through AD-2a. Follow AD-RC and AD-2b for inherited guidance with a verified home. Preserve the workspace's source selection, role checks and editable product setup.
- **Remaining gaps.** AD-G retains the six exceptions in [D4](inputs.md#owner-decisions). Record retained setup scripts with their reasons at AD-5. Send any additional shared capability gap to the proposed [Workspace environments](../workspace-environments/plan.md) comparison. It neither expands the exceptions nor blocks AD-5.
- **Later switch.** Only after Otto dev proof and a released pin containing a needed change, the Astrid owner can schedule a separate comparison and tested revert in an authorised release. Retire the duplicate with the equivalent replacement. Record installed skill ownership, automatic discovery and real product behaviour separately.

## Interfaces and handoff

- **Consumes:**
  - each project's accepted outcome and its claims left;
  - the immutable packages M1 and M2;
  - the transfer method proven by RD-7;
  - the operating-layer shape.
- **Produces, in astrid-dev:**
  - one adoption PR per project;
  - a tracking issue on astrid-dev that links them;
  - the record of each deleted copy and its inherited replacement;
  - agent-test run sheets.
- **Related transfers** follow the [current release order](../../releases/README.md#consumer-decisions).
  - Each [dispatch family](../../releases/dispatch-mechanism.md#adoption) moves independently after shadow comparison, disposition of differences, tested revert and owner approval ([#168](https://github.com/banodoco/otto/issues/168)).
  - SW-9 incorporates the former AD-4 and supplies HB-9's handoff receipt. Coordinate overlapping edits without imposing a single cutover.
  - Bring unresolved rule mappings from AD-RC and AD-G to the Templates lane for comparison with the accepted software contract. They do not reopen SW-1.
- **Ownership.** Otto owns this plan. astrid-dev owns its own files, local rules and merges.
- **Problems found.** A defect found during adoption becomes an Otto issue, fixed in Otto and received by the next pin bump. It is never patched in a local copy ([layer rule](../../../guidance/workstreams/building-on-otto.md)).

## Completion

- **The pin.** astrid-dev's `otto.toml` pins the released M2 package, or a later immutable one.
- **Checks and proof.**
  - Its check, skills, views and unit tests pass on that pin.
  - Its agent tests pass on their original behavioural expectations. AD-1 names the actual case IDs; a scenario with no case yet, such as Lead check-in, worker hand-off, owner-go refusal or review-stop selection, is labelled proposed work until a case exists.
  - A fresh session started from astrid-dev's front door reaches the inherited rule each case needs.
- **Nothing generic left.**
  - For every generic file AD-1 listed as replaced by an accepted project, astrid-dev has deleted it or recorded why it is genuinely local. Nothing links to a deleted file.
  - No local Python remains for a function those projects ship. Each remaining script is local, with a reason, or is named in declared transitions' DT-8.
- **Live state.** Existing holders and records survive each change. SW-9 records the release and lane comparison. Live dispatch and board custody remain separate decisions.
- **Negative cases.** A deliberately reintroduced copy of an inherited rule fails astrid-dev's check, and an unreleased pin is refused. AD-1 names the check that enforces each; one that does not exist yet is labelled proposed work, with its owning project, before it becomes a closure gate.

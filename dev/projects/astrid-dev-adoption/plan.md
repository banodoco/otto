# Adopt the workspace delivery release in astrid-dev

**Project:** Adopt the workspace delivery release in astrid-dev

**Goal:** astrid-dev runs on the released Otto from this release: it uses Otto's inherited foundation, release and lane workflow, contribution automation and validation, and it no longer carries its own copies of anything generic.

**Status:** queued

**Run:** inside astrid-dev's own releases, from its Release 18 (owner, 8 December 2026). It is no longer an Otto release: AD-2a, AD-RC, AD-2b, AD-3 and AD-G land as astrid-dev changes through astrid-dev's PRs, and astrid-dev switches to the [dispatch mechanism](../../releases/dispatch-mechanism.md#adoption)'s commands one family at a time. AD-4 moved to the software development template's SW-9. Nothing has been changed in astrid-dev yet. See the [release order](../../releases/README.md#release-order).

**Owner:** POM; manager `otto-adoption-manager`. Cards are dispatched by the lead to Claude workers ([D2, D3](inputs.md#owner-decisions)).

**Estimate:** AD-1 estimated 3–6 days for the foundation alone, so AD-2 was split into AD-2a, AD-RC and AD-2b. Each implementation card is at most three engineering days, or it is split before dispatch.

**Waiting on:**
- M2 is released as Otto v0.4.0 (`6587318b`), and Otto dev is pinned to it.
- astrid-dev's Release 18 is cut, so its changes land in one astrid-dev release.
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
- **Release and lane delivery:** astrid-dev's releases, lanes and plans run on the inherited workflow and its guards. Its live release, lane and plan state is transferred in place, the same way RD-7 transfers Otto dev, and a second run changes nothing.
- **Contribution automation:** astrid-dev's planning auto-merge, review intake, issue intake and claim workflows are replaced by Otto's configured automation. Local copies are deleted only once equivalent guarantees are proved.
- **Change-aware validation:** astrid-dev's adoption of the selector stays where it is, in validation [CI-4](../change-aware-validation/tasks.md), so it is not planned twice. This project's completion joins its result.
- **Final state:**
  - astrid-dev is on the released package;
  - no local Python remains for the functions the four accepted projects actually ship;
  - its agent tests pass on their original behavioural expectations;
  - every generic file those projects replace is deleted, with no redirect or stub.

  Commands that declared transitions will cover stay with that project's DT-5, DT-7 and DT-8.

Out of scope:
- Astrid's product, releases and product policy.
- Declared transitions, whose DT-5 and DT-8 already adopt in astrid-dev.
- Astrid Marketing, which moves by an ordinary pin bump with its owner.
- Any change to astrid-dev's branch protection or required checks beyond what the adopted automation and validation define.

## Existing work and decision

astrid-dev pins Otto v0.2.0 at `3518cfad`, behind v0.3.0. It carries about 26,000 lines of Python in 100 scripts, 53 agent documents, five GitHub workflows and its own project, release and gap templates. Its Plans 114 (declare structure once), 117 (workflow CLI) and 119 (board message delivery) already move parts of this onto Otto. [Inputs](inputs.md) records the sources, the alternatives and the owner's choice.

Until now, consumer adoption was a coordinated pin bump left to astrid-dev's owners after the release. Only validation's CI-4 planned a real Dev adoption. That leaves the release able to close while astrid-dev still runs the old copies. The owner set the outcome; the shape is the planner's choice. One adoption project, with one task per Otto project, makes adoption part of what "done" means and gives the integrated consumer result, and the work after M2, one owner. It avoids five separate consumer steps that nobody owns.

## Sequence and readiness

AD-1 starts with the other inventories, because what astrid-dev carries shapes what each project must provide. Each adoption task then waits for its project's accepted outcome and a released, immutable package that contains that accepted work. astrid-dev never pins a branch or an unreleased wheel. The lane brief records these as external joins.

| Task | Starts after |
|---|---|
| AD-2a (pin and first foundation slice) | M2 (released) |
| AD-RC (run-contract homes and mapping) | AD-2a |
| AD-2b (rest of the foundation) | AD-RC |
| AD-3 (contribution) | AD-2a's pin merge |
| AD-4 (delivery) | AD-2a, and Otto dev's own RD-7 transfer, which proves the method first |
| AD-G (Otto gaps) | any time |
| AD-5 | AD-2b, AD-3, AD-4, AD-G and CI-4 |

- **Landing windows.** Under owner decision [D1](inputs.md#owner-decisions), adoption PRs land at any time except during an Astrid release freeze. They are coordinated with the owners of Plans 114, 117 and 119. AD-1 checks which live release, lane and plan state AD-4's proof can use.
- **Merging.** Changes under `agent/` follow owner decision [D5](inputs.md#owner-decisions): the lead merges at exact head with all hosted CI green.

See [tasks.md](tasks.md). Recording this plan authorizes no implementation, pin change or tag.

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
- **Feeds the organisations release** ([master](../../releases/organisations.md), paused). That release's P3 milestone waits for this plan, and its cards plan around it:
  - **No single gate** (owner, 8 December 2026). astrid-dev adopts the [dispatch mechanism](../../releases/dispatch-mechanism.md#adoption) one command family at a time, shadow then switch ([otto#168](https://github.com/banodoco/otto/issues/168)). AD-4 moved to the software development template's SW-9, so astrid-dev adopts the release and lane workflow once, from the template. DS-10 and DS-11 follow the same family rule.
  - **AD-4's receipt is HB-9's input.** It lists the handoff scripts and boards as they stand after the transfer.
  - **AD-RC and AD-G feed SW-1,** which decides what goes into the software development template.
    - AD-RC's mapping marks each rule that Otto dev also uses as a template candidate, so astrid-dev does not move it twice.
    - Each AD-G issue names the organisations card expected to close it.
  - **AD-5's pin** may be the package DT-7 publishes. Either way, the pin needs the owner's go.
  - **Order.** This plan finishes before the release's single astrid-dev cutover, so the two never edit astrid-dev at the same time.
- **Ownership.** Otto owns this plan. astrid-dev owns its own files, local rules and merges.
- **Problems found.** A defect found during adoption becomes an Otto issue, fixed in Otto and received by the next pin bump. It is never patched in a local copy ([layer rule](../../../guidance/workstreams/improve.md#which-layer-otto-or-the-workspace)).

## Completion

- **The pin.** astrid-dev's `otto.toml` pins the released M2 package, or a later immutable one.
- **Checks and proof.**
  - Its check, skills, views and unit tests pass on that pin.
  - Its agent tests pass on their original behavioural expectations. AD-1 names the actual case IDs; a scenario with no case yet, such as Lead check-in, worker hand-off, owner-go refusal or review-stop selection, is labelled proposed work until a case exists.
  - A fresh session started from astrid-dev's front door reaches the inherited rule each case needs.
- **Nothing generic left.**
  - For every generic file AD-1 listed as replaced by an accepted project, astrid-dev has deleted it or recorded why it is genuinely local. Nothing links to a deleted file.
  - No local Python remains for a function those projects ship. Each remaining script is local, with a reason, or is named in declared transitions' DT-8.
- **Live state.** The live release, lane and plan state moved in place. A second run of the transfer changes nothing.
- **Negative cases.** A deliberately reintroduced copy of an inherited rule fails astrid-dev's check, and an unreleased pin is refused. AD-1 names the check that enforces each; one that does not exist yet is labelled proposed work, with its owning project, before it becomes a closure gate.

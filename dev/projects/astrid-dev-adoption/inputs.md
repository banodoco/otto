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

**Review rounds:** Proposed: RS1 at most one, R at most one. Zero consumed.

**Run start:** Prepared, not launched. Manager slot `otto-adoption-manager`; board and astrid-dev tracking issue to be opened at launch. First card AD-1, after the lane's preflight.

## Owner decisions

- [x] D0 — astrid-dev adoption is part of this release's end state, and the lane is not launched yet (2 December 2026, direct conversation).
- [ ] D1 — Landing windows. Each adoption PR lands in a window approved by astrid-dev's owner. Recommend that the Astrid release lead proposes windows between releases, avoiding freezes. Pending the owner's confirmation.

## Source identities

Observed: astrid-dev main `2703c354`; Otto main `1ef45e46`. These are not implementation bases. Pin the actual bases at dispatch.

## References

- [Operating layer](../complete-workspace-foundation/evidence/operating-layer.md), the shape that AD-2 adopts.
- [Transfer checklist](../release-lane-delivery/transfer-checklist.md) and [adoption contract](../release-lane-delivery/adoption.md), the method that AD-4 reuses.
- [Layer rule](../../../guidance/workstreams/improve.md#which-layer-otto-or-the-workspace).

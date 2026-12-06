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

**Review rounds:** RS1 at most one, consumed 1/1 ([merged](https://github.com/banodoco/otto/issues/72#issuecomment-7365616873)). R at most one, none consumed. Each S card's result also goes to a fresh reviewer, as part of its proof and not as a review round.

**Run start:** Prepared, not launched. The owner stopped the run on 6 December 2026: this project runs on its own after workspace delivery closes, on the owner's go ([release order](../../releases/README.md#release-order)). AD-1 and RS1 are done. The AD-2 worker was stopped before pushing anything to astrid-dev. The manager slot `otto-adoption-manager` and board [#72](https://github.com/banodoco/otto/issues/72) are kept for the run.

## Owner decisions

- [x] D0 — astrid-dev adoption is part of this release's end state, and the lane is not launched yet (2 December 2026, direct conversation).
- [x] D1 — Landing windows, decided 6 December 2026 in direct conversation with the lead. Adoption PRs land whenever all astrid-dev hosted CI is green, except during an Astrid release freeze. The Astrid release lead can call a freeze on astrid-dev#2795.
- [x] D2 — Route, decided 6 December 2026. The managers cannot open the ChatGPT task chats, and Computer Use is prohibited. Under the owner's standing instruction ("just get it done"; author the task or delegate it to a Claude worker), the lead dispatches cards to Claude workers, and a fresh reviewer checks S cards. [Ruling](https://github.com/banodoco/otto/issues/72#issuecomment-7459234806).
- [x] D3 — Project shape and workers, decided 6 December 2026 in direct conversation with the lead. The owner asked for the migration to be run as its own project, so this existing adoption project was re-planned rather than duplicated. AD-2 is split. Mechanical cards go to Haiku workers working from a mapping that a stronger model wrote, and the judgment cards (AD-RC, AD-3, AD-4, R) stay on a stronger model.
- [x] D4 — Residue that waits on Otto, decided 6 December 2026 in direct conversation with the lead: option A. Completion accepts the six copies that v0.4.0 cannot replace (AD-G) as recorded residue. Each has an open Otto issue, and a later pin bump retires it.
- [x] D5 — Merging `agent/` changes, decided 6 December 2026 in direct conversation with the lead. For this project, the lead may merge astrid-dev PRs that touch `agent/`, at exact head, with all astrid-dev hosted CI green, and with a fresh review for S cards. This is the owner's standing authority for this migration.

## Source identities

- **Historical:** astrid-dev main `2703c354` and Otto main `1ef45e46` at planning.
- **AD-1 inventory:** branch `project/astrid-dev-adoption` @ `8ab1c93`.
- **Current, 6 December 2026:**
  - Otto v0.4.0 is tag `c4194b63`, peeling to `6587318b`, with content identity `d462a615…`.
  - Otto main is `8a078356`.
  - astrid-dev pins v0.3.1 (`c9769e72`), and AD-2a measured on astrid-dev main `9f47c86e`.
- Pin the actual bases at dispatch.

## References

- [Operating layer](../complete-workspace-foundation/evidence/operating-layer.md), the shape that AD-2 adopts.
- [Transfer checklist](../release-lane-delivery/transfer-checklist.md) and [adoption contract](../release-lane-delivery/adoption.md), the method that AD-4 reuses.
- [Layer rule](../../../guidance/workstreams/improve.md#which-layer-otto-or-the-workspace).

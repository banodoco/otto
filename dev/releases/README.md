# Development releases

A release groups accepted project outcomes, their lanes, qualification and adoption. Its identifier is independent of an Otto package version: one organizational release can need prerequisite package milestones before its final integrated adoption.

| Release | Lane | Projects | State |
| --- | --- | --- | --- |
| [Workspace delivery](workspace-delivery.md) | [workspace-delivery](workspace-delivery/briefs/workspace-delivery.md), board [#56](https://github.com/banodoco/otto/issues/56) | Foundation, release/lane delivery, contribution automation and change-aware validation; canonical membership in the lane | Closing, first in the release order; M2 released as Otto v0.4.0 |
| [Organisations from Otto](organisations.md) | [mechanism](organisations/briefs/mechanism.md) and [templates](organisations/briefs/templates.md); boards opened at launch | Declared workspace shapes, declared transitions, agent hosts and boards, task dispatch and flow; organisation templates, software development template, workspace management, guided organisation design | Paused; third in the release order, after the astrid-dev adoption |

## Release order

The owner set this order on 6 December 2026. Each release starts only on the owner's go, and moving work between releases needs the owner.

1. **[Workspace delivery](workspace-delivery.md): closing.** M2 is released as Otto v0.4.0 and RD-7 has landed. What remains: the delivery manager records RD-7, then the release's qualification and closure on its four Otto projects.
2. **[astrid-dev adoption](../projects/astrid-dev-adoption/plan.md): planned, queued.** It was taken out of workspace delivery on 6 December 2026 so that it runs afterwards, as its own run, on the owner's go. Its plan and cards are ready: AD-2a → AD-RC → AD-2b → AD-5 → R, with AD-3, AD-4 and AD-G alongside. Its manager slot and board [#72](https://github.com/banodoco/otto/issues/72) are kept. Nothing has been changed in astrid-dev yet.
3. **[Organisations from Otto](organisations.md): paused.** It resumes after the astrid-dev adoption, and both of its lanes start then:
   - mechanism: declared shapes, then declared transitions, then task dispatch and flow, with agent hosts and boards alongside;
   - templates: organisation templates, then the software development template, with workspace management and guided design alongside.

   It takes over work from the earlier steps:
   - From RD-7: SW-7 retires the workspace-delivery bootstrap and switches its callers, and SW-8 retires `dev/delivery.py`.
   - From the astrid-dev adoption: AD-RC's rule mapping and AD-G's Otto issues are SW-1's input, and AD-4's receipt is HB-9's input. astrid-dev's single cutover (DS-10, SW-9, HB-9 and TD-5) starts from the adopted workspace.
   - Its first package follows M2.

**Why this order:**
- astrid-dev changes in one release at a time.
- The two organisations lanes build on the delivery workflow in real use, not on a bootstrap.

Start with the release master, then the lane brief and the assigned project pack. Project folders stay under [projects](../projects/README.md); task progress remains in each project's tasks.md. Release documents use lowercase slug filenames; this index is not a release record. Only actual lane briefs belong in a release's briefs directory; supporting material belongs in references or evidence.

# Development releases

A release groups accepted project outcomes, their lanes, qualification and adoption. Its identifier is independent of an Otto package version: one organizational release can need prerequisite package milestones before its final integrated adoption.

| Release | Lanes | Projects | State |
| --- | --- | --- | --- |
| [Workspace delivery](workspace-delivery.md) | [workspace-delivery](workspace-delivery/briefs/workspace-delivery.md), board [#56](https://github.com/banodoco/otto/issues/56) | Foundation, release/lane delivery, contribution automation and change-aware validation | Closed; M2 released as Otto v0.4.0 |
| [Dispatch mechanism](dispatch-mechanism.md) | [transitions-and-dispatch](dispatch-mechanism/briefs/transitions-and-dispatch.md), board [#175](https://github.com/banodoco/otto/issues/175); [boards-and-hosts](dispatch-mechanism/briefs/boards-and-hosts.md), board [#176](https://github.com/banodoco/otto/issues/176) | Declared transitions, task dispatch and flow; agent hosts and boards, declared workspace shapes | Active, second; orchestrator records in #186/#187; dispatcher starts pending |
| [Organisations from Otto](organisations.md) | [templates](organisations/briefs/templates.md) | Software development template and organisation templates | Paused, fourth; starts after the dispatch mechanism's D1 package |

## Release order

The owner set this order on 8 December 2026, replacing the order of 6 December. Each release starts only on the owner's go, and moving work between releases needs the owner.

1. **[Workspace delivery](workspace-delivery.md): closed.** M2 is released as Otto v0.4.0, RD-7's record has landed, and final organizational qualification passed. CI-5S and CI-5T remain in the validation backlog; SW-7 and SW-8 remain in the software development template.
2. **[Dispatch mechanism](dispatch-mechanism.md): active.** Workspace delivery is closed and the Lead is recorded. The owner started both orchestrators as local OMP sessions; their records PRs are #186 and #187. After those records merge and the owner starts each dispatcher, the dispatcher admits the initial cards by their declared routes: DT-1/HB-1/DS-1 to ChatGPT (S), TD-1a to Muse Ember (N). The owner's 9 December 2026 ruling permits up to six concurrent ChatGPT sessions.
3. **[astrid-dev adoption](../projects/astrid-dev-adoption/plan.md): runs inside astrid-dev's releases, from Release 18.** It is no longer an Otto release:
   - the foundation and contribution-automation steps (AD-2a, AD-RC, AD-2b, AD-3 and AD-G) land as astrid-dev changes in its Release 18;
   - each dispatch command family switches from shadow as the dispatch mechanism lands it, one family at a time ([otto#168](https://github.com/banodoco/otto/issues/168));
   - AD-4, adopting the release and lane workflow, moved to the software development template, so astrid-dev moves once.
4. **[Organisations from Otto](organisations.md): paused.** It now holds the templates lane only: the software development template, and organisation templates' core (inherit by pin, upgrade with a preview). It starts after the dispatch mechanism's D1 package.

**Deferred, in no release** (owner, 8 December 2026): [workspace management](../projects/workspace-management/plan.md), [guided organisation design](../projects/guided-organisation-design/plan.md), and publishing outside templates (organisation templates' TM-6). They return when there are more than about three workspaces.

**Why this order:**
- **Lessons first.** The dispatch mechanism is where astrid-dev's Release 17 lessons land, and it is what astrid-dev needs next. Until it ships, astrid-dev keeps growing its own copies, at nearly 30 tooling changes a day in that week.
- **astrid-dev changes in its own releases, one at a time.** Each family switches when its shadow matches, so no single cutover holds every lane at risk.
- **One move.** astrid-dev adopts the release and lane workflow once, from the software development template, rather than first from a bootstrap copy of its own procedures.
- **Capacity.** Otto's lanes share the owner's ChatGPT account with astrid-dev's lanes. The owner's 9 December 2026 ruling permits up to six ChatGPT sessions at a time; their slots remain staggered clear of astrid-dev's.

Start with the release master, then the lane brief and the assigned project pack. Project folders stay under [projects](../projects/README.md); task progress remains in each project's tasks.md. Release documents use lowercase slug filenames; this index is not a release record. Only actual lane briefs belong in a release's briefs directory; supporting material belongs in references or evidence.

# Inputs — Workspace relationships and organisational hierarchy

[Plan](plan.md) · [Tasks](tasks.md)

## Planning evidence

**Scope decision:** On 24 December 2026 the owner requested a project for workspace hierarchy and Hub integration, an Opus 5.6 sense-check of end-state elegance using DeepSeek agents to investigate prior art through the [Otto Lead board](https://github.com/banodoco/otto/issues/174), then queue placement. The handoff uses message ID `owner-otto-workspace-relationships-20261224a`. The shape of the tree and its adoption remain open.

**Prior art:** At [Otto 01b32a7](https://github.com/banodoco/otto/commit/01b32a7c83dc663ed23f4fec9b2db58d68af5a60) the following sources answer different questions.

| Source | Reuse and remaining question |
| --- | --- |
| [Hub v1](../../../templates/hub/declarations.toml) and [repository registry](../../../otto/repos.py) | A known repository can contain several roots. A workspace key must survive a move, and a known repository alone cannot prove membership. |
| [RelationshipSchema and RelationshipIndex](../../../otto/relationships.py) | Resolve declared endpoints and cardinality locally. Test one optional parent per source. Evidence across independent revisions, cycles and withdrawal still need a rule. |
| [Workspace management](../workspace-management/tasks.md) and [time snapshots](../../../docs/time-snapshots.md) | WM-9/10 own the first consumer and Hub reader. WM-3 owns the day view, WM-4 health and WM-5 record references. Reuse their identities, with no second calendar or registry. |
| [Comms](../comms-lines-and-cli/plan.md), [correspondence](../../../otto/correspondence.py) and [permissions](../../../otto/permissions.py) | An assignment's `reports_to` can change with its holder. Team membership persists. Reuse the recipient and grant checks for each proposed action. |
| [Lead digest](../../../otto/runtime/lead_digest.py) and [Hub Chat](../otto-hub-chat/tasks.md) | Explicit boards currently override registry monitors. Feed one authorised result to existing readers. Preserve HC-3 contact resolution and HC-6 ownership of the interface. |

**Approach:** Leaving the flat inventory alone works for a combined week but requires a person to interpret a move. A Hub-only grouping is cheap and sufficient for navigation, yet a child cannot verify who claims it. Prefer one confirmed membership relation with local sharing decisions. Compare this with adding five separate relations for membership, oversight, reporting, contribution and dependency. Keep the extra ones only where an existing record, binding or reference cannot express a demonstrated need.

**Challenge:** Pending. The Lead should give a fresh, read-only Claude Opus 5.6 reader the exact project revision and the sources above **before placement**. Have Opus direct the [DeepSeek research](#prior-art-brief-for-opus-56) first. Use the Opus and DeepSeek bindings in [model routing](../../model-routing.yaml). Report any route or access gap. Ask for the smallest end state, the code and manual lists it deletes, what still has two owners and a counterexample that passes local checks but fails in Hub. Test an observer following siblings, a studio transfer, a private goal and a standalone team. Return ACCEPT or HOLD, numbered findings with locations, impact and smallest fixes. Record the model receipt and each disposition here before deciding placement.

**Taste / UX check:** For the requested elegance pass, use the high-effort read-only `T` binding for Opus 5.6. Ask the reviewer to walk the Friday example from the portfolio and from the child. Both readers must be able to explain who decides, what is missing and which details stay private. Test the first rendered view against those same questions.

**Proof and limits:** Use the [sense-check](../../../guidance/workstreams/sense-check.md) end-state and deletion lens. Test the surviving proposal against the [layer boundary](../../../guidance/workstreams/building-on-otto.md) and [technical philosophy](../../technical-philosophy.md). Before adopting a durable shared contract, apply the [battle-test](../../../guidance/workstreams/battle-test.md) to the same cases. Use the independent `plan_judgment` route for technical challenge under the agreed review allowance. Keep one set of findings and distinguish an advisory critique from a delivery verdict. No access to live private data is necessary for the design decision.

**Review rounds:** Propose one RS1 round on the contract before consumers rely on it and one R round on the joined candidate before switch. A late identity change would invalidate every view. A wrong audience can survive every single-workspace test. Both allowances are pending WR-D2. [Registration PR #913](https://github.com/banodoco/otto/pull/913) proposes the queued, unallocated entry only.

**Run start:** Pending. Record the approved scope, lane, holder, grants, revisions and limits before dispatch. Planning and placement alone start no implementation, deployment or private access.

## Prior-art brief for Opus 5.6

Have Opus direct three parallel, read-only DeepSeek agents on the `N` route. If its host cannot launch helpers directly, the Lead can dispatch the same assignments for Opus and return their evidence to it. Keep the final architectural judgement with Opus.

1. **Identity and membership.** Trace the existing Hub records through the relationship and repository readers. Compare the active architecture and template work. Show how far a declaration alone gets us and where the first missing check belongs.
2. **Reporting and authority.** Trace one ordinary ask, one escalation and a refused grant through assignments, board discovery, standing permissions and Chat. Check current projects, pending changes and the actual owners of those paths. Identify what can be deleted without losing a route.
3. **Views and adoption.** Follow a timed outcome from its source to the Hub reader. Check revisions, WM-3/4/5/9/10, generated views and the private handoff. Distinguish a missing feature from an unmerged change. Use permitted sources or synthetic examples and label any private evidence gap.

For each, return the inspected revisions, file and line references, relevant issues or PRs, what runs today, what is planned, an example that breaks the obvious design and the smallest change. Opus should verify disputed claims, map every proposed task to reuse, extension or deletion, and say whether to fold any work into an existing project. The Lead should use that result to place the surviving work. Never publish private research on the public board.

## Owner decisions

- [ ] WR-D1 — After the Opus critique, choose the minimal membership model. Recommend one optional parent, with independent oversight and explicit sharing. A Hub-only grouping remains the smaller alternative if child discovery proves unnecessary.
- [ ] WR-D2 — Confirm the proposed RS1 and R allowance or revise it before dispatch. Record agreed stops in the trusted manifest before the work starts.

The Lead should propose one accountable lane, queue position, earliest usable dependency and a private integration holder or access blocker. A practical starting point is [Boards and hosts](../../releases/dispatch-mechanism/briefs/boards-and-hosts.md) for the read path, with Templates consulted on declaration compatibility. Check current capacity and overlapping writers first. Preserve the existing time queue.

## Source identities

Selected template: standard; Otto version 0.6.0 (package/version label, not a verified release commit).

- Otto package: templates/standard/template.toml; UTF-8 text sha256 831aa581b8e493a91cccab7ff5ef19f7e841c95b38287158a1a85c6136658bdf
- Otto package: templates/project/plan.md; UTF-8 text sha256 ef74571b928c1259992118ae9240ab691cf166142a41fd3cfc578f338a179577
- Otto package: templates/project/inputs.md; UTF-8 text sha256 bc22b49f8c3671c2fb822c12ec08eb137fb9f224afd5c91c2551aac4b0705a77
- Otto package: templates/project/tasks.md; UTF-8 text sha256 3fdb23ea0c93643ec398517dd4ca2ea233e0817090f3d8b37a4bbec1e4de5a69

Planning baseline `01b32a7c83dc663ed23f4fec9b2db58d68af5a60`. The development workspace pins [v0.5.0](../../otto.toml). Capture the actual package, producer, consumer, policy and fixture revisions at pickup. Keep private routes, examples and adoption evidence with the authorised consumer.

## References

[Vision](../../vision.md#one-person-runs-many-workspaces-as-one-organisation) · [Strategy](../../strategy.md#where-to-invest) · [Hub introduction](https://github.com/banodoco/otto/pull/538) · [Snapshot amendment](https://github.com/banodoco/otto/pull/830) · [Chairman baseline](https://github.com/banodoco/otto/pull/909)

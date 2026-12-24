# Inputs — Composable record operations

[Plan](plan.md) · [Tasks](tasks.md) · [Joint review brief](../linked-records/inputs.md#planning-evidence)

## Planning evidence

**Scope decision:** The owner asked on 24 December 2026 for a simpler design that others can build on, tested against changing storage and evolving 100 projects. The proposed split gives an independent author a usable outcome even if conversation features ship later. An outside author can still fail while every first-party feature works through private helpers. Test the split explicitly before placement.

**Prior art:** The [current declared effects](../../../docs/contract.md#built-in-guards-and-effects) cover fields, rows, templates, GitHub actions and refresh. [P2-2](https://github.com/banodoco/otto/pull/912) adds a commit boundary. [Pack composition](https://github.com/banodoco/otto/pull/899) supplies an inventory. None of those results alone proves a new author can declare a safe edit from a released package. [The architecture](../../technical-philosophy.md#3-public-seams-and-the-extension-ladder) favours configuration, then packs, then an explicitly authorised external proposer.

**Approach:** First try one declared action over the current schema with a guard. A composite row key can prevent a second primary selection in a particular table. Test whether it also preserves the intended replace operation, target existence and different cardinalities without duplicating policy. If it does, document and ship that route. Otherwise extend the existing planner with the minimum typed edits. A separate CRUD engine would duplicate identity, validation, authority and failure handling.

**Challenge:** Pending. Use the same [Opus 5.6 and DeepSeek planning challenge](../linked-records/inputs.md#planning-evidence) for both packs. Ask for a separate verdict on the public author contract and its boundary with P2 and pack installation. Try to delete this project by assigning every proof to an existing owner. Keep the outside-author result even if the split changes.

**Taste / UX check:** Give an independent author only the published package and examples. Can they discover valid operations, understand a refusal and implement their own action without reading Otto source? Challenge the [tool interaction](tooling.md) from both sides of the interface. Check whether a new action requires a client-specific release. Compare interface and vocabulary with the simpler declared-action alternative.

**Proof and limits:** The observations below come from disposable local fixtures. They establish design pressure. No live provider, production data transfer, distributed transaction or full upgrade has been proved.

**Review rounds:** Pending — propose one RS1 after the public contract and one R after reproduction by a fresh author. Confirm before dispatch and consolidate overlapping reviews where possible.

**Run start:** Pending — no holder, lane, budget or start has been agreed. The Lead should reconcile P2 and pack ownership before assigning edits.

## Distinguishing cases

Planning observations use [Otto source aefc2b5a](https://github.com/banodoco/otto/tree/aefc2b5a21d38032c7f1f32e8a75d16f0e78afac) on 24 December 2026. Reproduce the baseline and the proposed outcome on the chosen integration revision.

| Case | Observation or test setup | Required proof |
| --- | --- | --- |
| Select a take | Declare one relationship with `per_source = "at-most-one"`. Append to the Relationships table keyed by relation, target and role. A second target passed dry-run and applied. Rebuilding the index rejected it. The same happened for synthetic chapters and reviews. | The candidate fails before any write. Replace A with B in one proposal, test exactly-one and many-source variants, and preserve unrelated authored bytes. A small isolated prototype validated the candidate through RelationshipIndex first. Repeat through the published interface. |
| Identity and retries | With a single CommitJournal and identical transition name, arguments and effect labels, workspace A committed and its retry reconciled. Workspace B's independent intent reconciled at revision zero without invoking its effect. | Retry A once, apply B independently, change the payload and resource, revoke permission, race the target revision and lose an acknowledgement. Verify the actual target state and receipt each time. Refer journal fixes to P2. |
| Alternate storage | A copied project folder rename broke an incoming lane relation. Adapter validation still requires paths and line numbers. | Move a record, resolve the old alias, pin the original evidence and apply the same change through a second adapter without source files. Compare visible results, history, access, refusals and pending delivery. Name any remaining Git-specific coordination. A replay is not a PostgreSQL cutover. |
| 100 projects | With 100 synthetic projects, an optional field changed zero of 300 files. A new starter populated project 101. Making it required blocked the first old record. After backfill all 101 loaded. Renaming a heading broke the Now renderer in a separate copy. | Preview optional additions, a display rename and one genuine breaking change. Count unchanged, safely convertible, ambiguous and unreadable cases. Preserve IDs, decisions, holds, links and prose. Require approval for ambiguous values, refuse stale previews, rehearse interruption and rollback, then show a no-op second run. |
| Independent extension | Give a fresh author the studio example, the package and no repository internals. | Install, select and grant independently. Exercise preview, commit, denial, retry, removal and readback after removal. Keep source records and lineage intact. No workspace-specific editor in core. |

## Owner decisions

- [ ] CO-D1 — Confirm placement after the joint review. Prefer a separate public contract if it has an independent author and acceptance test. Fold into existing work if every proof has an accountable home.
- [ ] CO-D2 — Confirm review allowance and register agreed stops before dispatch.

## Source identities

The planning stack started from [01b32a7](https://github.com/banodoco/otto/tree/01b32a7c83dc663ed23f4fec9b2db58d68af5a60). The later source above includes P2-2. The [dev pin](../../otto.toml) is separate. Refresh source, package, schema, consumer and pack revisions before work. Record exact retained changes and destination branches.

| Owner | Boundary |
| --- | --- |
| [P1](../p1-read-model-and-document-spine/tasks.md) and [declared workspace shapes](../declared-workspace-shapes/tasks.md) | Reuse record identity, typed rows and [relationship validation](../../../otto/relationships.py). Separate evidence location from identity. Respect source and audience policy. |
| [Declared transitions](../declared-transitions/tasks.md) and [P2](../p2-decision-and-commit-boundary/tasks.md) | Plan through [transitions](../../../otto/transitions.py). P2 owns [apply, the ledger and replay](https://github.com/banodoco/otto/blob/aefc2b5a21d38032c7f1f32e8a75d16f0e78afac/otto/application.py). Reuse [send](../../../otto/send.py) for external delivery. Submit failures to those owners and link the accepted fix. |
| [P3](../p3-strata-cli-and-pack-composition/tasks.md#module-and-shared-file-custody) and [interoperable packs](../interoperable-packs/tasks.md) | PK-5b and PK-6 own discovery and composition. PK-7 owns tool trust. PK-4b owns recoverable pack changes. Reuse upgrade preview, keeping record conversion explicit. Coordinate any change to the [provider boundary](https://github.com/banodoco/otto/blob/aefc2b5a21d38032c7f1f32e8a75d16f0e78afac/dev/projects/interoperable-packs/contract.md). |
| [Linked records](../linked-records/tasks.md) | First consumer for capture and citation. Owns reference vocabulary, conversation UX and cross-repository adoption. The independent studio proof must not depend on its delivery. |

## References

[Registration](https://github.com/banodoco/otto/pull/918) · [Planning change](https://github.com/banodoco/otto/pull/919) · [Owner review routing](https://github.com/banodoco/otto/issues/174#issuecomment-8017526563) · [Earlier cross-workspace comparison](../declared-transitions/evidence/dt-m3.md)

Record independent findings and their dispositions here with links to the reviewed revision. Keep restricted evidence with the receiving owner.

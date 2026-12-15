# Tasks — Recursive workstreams

[Plan](plan.md) · [Inputs](inputs.md)

**Task ids:** RW-1 through RW-10 and R.

**Critical path:** RW-1 → RW-2 → RW-3 → RW-4 → RW-5 → R → RW-6 → {RW-7, RW-8, RW-9} → RW-10.

**Test inventory:** Extend tests/skills/test_inherited_guidance.py, tests/test_tm5_guidance.py, tests/test_workstreams.py, tests/skills/test_skill_builder.py and tests/test_workstream_indexes.py. Retain all unrelated rejection cases when replacing the depth-limit assertion.

| Task / outcome | Route | Depends on | Scope | Focused proof | Progress |
| --- | --- | --- | --- | --- | --- |
| RW-1 Capture existing behavior and Artist fixtures | S | — | Inventory all three consumers per [migration plan](migration.md). Test fixtures and evidence for the accepted base, flat parents, notes and legacy sections | Record current rejection and role grouping. Include identical stems, a supporting note, shared guidance and a replaced parent. Keep baseline checks passing. | [ ] |
| RW-2 Resolve recursive ownership and grouping | X | RW-1 | otto/skills/documents.py, affected discovery helpers and graph tests | Discover a deep chain and siblings. Exclude underscore subtrees and prove shared recursion. Preserve Artist ownership, explicit parents, references and selected replacements. Reject conflicts, orphans, ambiguity, self-links and longer cycles. | [ ] |
| RW-3 Render direct navigation and retain search | X | RW-2 | otto/workstreams.py, otto/skills/builder.py, affected CLI readers and tests | Compare role, intermediate and leaf output. Verify optional heading placement, descriptions, breadcrumbs, immediate children only, shared bindings, search and stable machine-readable identities. | [ ] |
| RW-4 Refresh GitHub navigation safely | X | RW-3 | otto/views.py, shared rendering helpers and index tests | Refresh opted-in role and procedure pages twice. Verify correct relative links, no duplicate lists, no stale links after removal, unchanged prose and untouched unmarked sources. | [ ] |
| RW-5 Prove the author journey and document it | S | RW-4 | Guidance authoring docs, integration tests and project evidence | Run the plan’s add, move and delete sequence across all readers. Exercise explicit flat parents and a legacy workspace. Record focused and full suite results and workspace checks at exact candidate. | [ ] |
| R Review integrated behavior | S | RW-5 | Independent read-only assessment of the candidate and evidence, findings in project records | Trace discovery through all readers, check for hidden guidance or prose loss and record verdict with any unresolved cases. | [ ] |
| RW-6 Qualify delivery | X | R | Otto distribution, upgrade notes and installed consumer rehearsals | Pin one reviewed immutable build. Verify clean installation and baseline deltas on disposable copies of all three repos. Record release identity and rollback rehearsal before live adoption. | [ ] |
| RW-7 Migrate Second Renaissance Man | X | RW-6 | Existing local guidance, links, generated outputs, template bindings, pin and affected checks | Verify the full local inventory, poem stages, project creation and Artist handoff on the adopted revision. | [ ] |
| RW-8 Migrate Astrid Marketing | X | RW-6 | Existing studio guidance, links, generated outputs, template bindings, pin and affected checks | Verify full inventory, Producer stage order, Studio Lead navigation and production template on the adopted revision. | [ ] |
| RW-9 Migrate Astrid Dev | X | RW-6 | Existing local guidance, links, generated outputs, replacements, pin and affected checks | Verify full inventory, lane delegation, inherited shared links and live role entry points on the adopted revision. | [ ] |
| RW-10 Verify adoption | S | RW-7, RW-8, RW-9 | Project evidence and completion records | Link all landed revisions and clean checks. Reconcile inventories and prove rollback for each per [migration plan](migration.md). | [ ] |

## First assignment

After the recorded start decision, give RW-1 the accepted base SHA and [fixture paths](plan.md#outcome-and-scope). Use a temporary workspace. Capture the old nested-parent error separately from permanent assertions. Hand the fixtures and baseline evidence to RW-2.

## Effort

Allow half a day for fixtures, one to one and a half days for discovery, one to one and a half for readers, half to one for saved views and one to one and a half for integration, documentation and review. That totals 4–6 person-days for Otto. Allow another 1–2 for packaging and verification, 0.5–1 for Second Renaissance Man, 1–1.5 for Marketing and 1.5–2.5 for Dev. Total 8–13 person-days, excluding scheduling, approval waits and unrelated upgrade repairs.

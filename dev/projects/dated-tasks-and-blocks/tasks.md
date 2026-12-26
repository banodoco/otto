# Tasks — Dated tasks and blocks

[Plan](plan.md) · [Decision record](inputs.md) · [First assignments and acceptance example](start.md)

**Task ids:** PT-01 through PT-19, split into the 33 delivery rows below, plus the owner decision PT-GO and the three reviews RS1, RS2 and R. Each split row is a separately provable result. No parent row duplicates its progress.

**Critical path:** With equal durations, one longest chain is PT-01 → PT-02a → PT-02b → RS1 → PT-04a → PT-04b → PT-10b → PT-13b → PT-14b → PT-16b → PT-17 → R → PT-GO → PT-18 → PT-19. PT-03a runs alongside PT-02b. The synthetic day and RS2 can become limiting, as can edits, handoff proof, unavailable interfaces or real review latency. Recompute from remaining durations and actual capacity at each handoff.

**Test inventory:** Task identity and graph use `tests/test_task_rows.py`, `tests/test_task_contract.py` and `tests/test_milestones.py`. The clock and parent joins use `tests/test_time_snapshot.py` and `tests/test_relationships.py`. Actor and evidence work uses `tests/test_dispatch_queues.py`, `tests/test_dispatch_join.py` and `tests/test_dispatch_holders.py`. Edits use `tests/test_effects.py`. Add the named graph, visibility and replay cases at the owning boundary. Use each consumer's own focused tests at its selected revision. For this plan use both workspace checks, `scripts/check_review_limits.py` and the profile readback in [startup](start.md).

| Task / outcome | Route | Depends on | Scope | Focused proof | Progress |
| --- | --- | --- | --- | --- | --- |
| PT-01 Reconcile custody and the run boundary | N | — | Manager, source owners and existing holders | Record start grant, exact versions, scopes, first route, available capacity, project board, reservation holder and check-in path. An unreachable holder is flagged | [ ] |
| PT-02a Define one shared example | S | PT-01 | Action identity, dates, block entry and return review | A document, a project table and a group have stable identities and matching expected human and JSON outcomes | [ ] |
| PT-02b Specify the interface joins | S | PT-02a | AG-1 occurrence identity, existing task references and time feed | Distinguish item, occurrence, holder and retry identities. Show that a moved date preserves the task and a changed subject invalidates approval | [ ] |
| PT-03a Challenge minimum migration fields | N | PT-02a | Source-local examples and compatibility cases | Retain a prose wait, an undated request and an explicitly declined action without inferring authority | [ ] |
| RS1 Review the task and block contract | review | PT-02b, PT-03a | Astra Max, read-only, one round | Verdict on identity, cycles, clocks, migration and old admission paths before dependent implementation | [ ] |
| PT-03b Finish compatibility proof | N | RS1 | Mapping and conversion rules for all three record shapes | Changed headings, an ambiguous subject, old pins and rejected work each have a tested disposition | [ ] |
| PT-04a Read a small dated graph | X | RS1 | Task reader, request locator and block expansion | Compare a task, a brief and a dated block in human and JSON output. Prove the same source revision and no writes | [ ] |
| PT-04b Validate the expanded graph | X | PT-04a | Graph checks and explicit clock | Locate a cycle after expansion, an unknown external edge, a reopened member, a missing receipt and an offset crossing a day boundary | [ ] |
| PT-05 Reconcile management sources | N | PT-01 | Registry maintainer, expected inputs and local work | A local maintenance action appears once. The parent report never becomes its own input. List excluded sources | [ ] |
| PT-06a Verify the proposed publishing mappings | N | RS1 | Producer, local mappings and source permissions | A piece with a publication row and a piece without one each produce the intended draft action | [ ] |
| PT-06b Reconcile the publishing inventory | N | PT-06a | Local record coverage, policy and upgrade route | Compare all selected pieces, both publication formats and rollback. A draft grants no publishing authority | [ ] |
| PT-07a Verify a proposed private action locally | X | RS1 | Private source maintainer, owner-only projection | Withheld narrative, subjects and source paths stay local. A superseded dependency remains unresolved | [ ] |
| PT-07b Reconcile the private inventory | X | PT-07a | Private task tables, periods and existing decisions | Classify every row. Record a valid replacement edge or retain the wait. Declining a conversation creates no obligation | [ ] |
| PT-08a Exercise the first time consumer | N | PT-01 | WM-9 holder, private source comparison | Move a source date, read it once and revert. Preserve period semantics and record the actual revision | [ ] |
| PT-08b Exercise the calendar on current and legacy inputs | N | PT-01 | WM-10 holder, isolated calendar and declared scopes | Accept explicit read parameters and flag unknown legacy scope. Check the actual record kind. Preserve permitted siblings when one input fails | [ ] |
| PT-09a Define the pilot audiences | S | PT-05 | Source owners and explicit audience policy | Field allowlists or owner-local mode per source. A registry entry or claimed parent grants no rights | [ ] |
| PT-10a Prepare personal and supervisory views | X | RS1 | AG-1 and AG-2 fixture adapters | One human decision, a separate accountable follow-up and visible blocked work. No duplicated ask across roles | [ ] |
| PT-11a Preview edits on the shared example | X | RS1 | Insert, move, block membership and reschedule operations | Show changed edges, newly eligible work, conflicts and affected holders. The preview leaves bytes unchanged | [ ] |
| PT-12a Specify the handoff receipt | X | RS1 | AG-1, dispatch occurrence and decision evidence | An immutable subject, explicit holder and retry identity survive a duplicate notification | [ ] |
| PT-11b Connect edit authority and revision checks | X | PT-11a, PT-04a | Existing P2 boundary and approved operations interface | A stale or conflicting edit fails before mutation. Show what remains recoverable on partial failure | [ ] |
| PT-12b Simulate the handoff | X | PT-12a, PT-10a | AG-3 and AG-H, synthetic holders only | Direct answers close one ask. Deny a stale response or holder. Refusal leaves the correct obligation open | [ ] |
| PT-13a Join a synthetic day | X | PT-04a, PT-06a, PT-07a, PT-08a, PT-08b, PT-09a, PT-10a | Three synthetic sources and redacted local proofs only | Rehearse WM-9/10 together, two changes and revert. Test a denied source, colliding IDs, missing scope and a timed blocker | [ ] |
| RS2 Review the audience boundary | review | PT-13a | Astra Max, read-only, one round | Verdict on redaction, counts, evidence paths, replay and revocation before real cross-source display | [ ] |
| PT-14a Walk the first permitted day | N | RS2 | Owner-local rehearsal and existing digest format | Trace one real decision and its immediate releases. Label partial coverage and return findings to WM-9/10 owners | [ ] |
| PT-09b Verify parent reporting on fixtures | S | RS1, PT-08b, PT-09a | WM-10 consumer fixtures and scoped flat reporting only | Demonstrate a moved child, revoked grant, cycle refusal and unique totals on fixtures. Keep unconfirmed links out of live membership | [ ] |
| PT-10b Connect the effective graph | X | PT-10a, PT-04b | Actor queues, progress and supervisor checks | Distinguish a missed pickup from a missing feed, an undated blocker and a late delivery. Recheck immediate release counts | [ ] |
| PT-13b Reconcile the full permitted read | X | RS2, PT-03b, PT-06b, PT-07b, PT-10b | Complete pilot inventory with WM-2 and WM-3 | Account privately for coverage. Count local work once without self-registration. Separate occurrence, recording and refresh times | [ ] |
| PT-14b Qualify the read-only trial | N | PT-14a, PT-13b, PT-09b | Manager, local owners and permitted parent totals | Compare source-first and agenda-first readings. Resolve mismatches and show revoked access no longer works | [ ] |
| PT-15a Exercise isolated edit failures | X | PT-11b | Synthetic edits and rollback | Insert a two-member block and a check. Refuse a cycle and stale writer. Reopening one member must reblock the return review | [ ] |
| PT-15b Check edit proposals on pilot paths | X | PT-15a, RS2, PT-04b | Disposable sources, effective dependencies and custody | Move a block without changing fixed dates. Preserve unrelated holders. Live foreign edges still require WM-5 | [ ] |
| PT-16a Exercise handoff failure cases | X | PT-12b, PT-10b | Simulated dispatcher and proof reader | One decision releases two candidates. Challenge old actors, duplicate retries, declined pickup and changing a PR head | [ ] |
| PT-16b Recheck the combined candidate | X | PT-16a, PT-15b, PT-14b | Single candidate with matched producer and consumer revisions | An inserted prerequisite changes simulated dispatch and both views. Two accepted results create one return request. Reopening restores the wait | [ ] |
| PT-17 Assemble the candidate evidence | N | PT-16b | Manager, exact ranges and redacted proof index | Record checks, local permission boundaries, rollback, outstanding findings and a reproducible negative case for the reviewer | [ ] |
| R Review the integrated candidate | review | PT-17 | Astra Max, read-only, one round | Verdict on the final revision, cross-source consistency, authority, interrupted handoff, replay and rollback before any live effect | [ ] |
| PT-GO Decide whether to admit the pilot | N | R | Owner, exact reviewed candidate, limited scope, rollback and end condition | Link an explicit go for the exact revision and scope. Deferral, refusal or a changed candidate keeps PT-18 held | [ ] |
| PT-18 Conduct a limited pilot only with owner go | N | R, PT-GO | One reversible internal action first, then five working days | Reconcile eligible work daily. Resolve every missing or duplicate action. Zero unauthorised disclosures or unintended dispatches. Demonstrate rollback | [ ] |
| PT-19 Decide expansion or hold | N | PT-18 | Owner, adoption evidence and remaining gaps | Record a dated decision, exclusions and support owner. No additional workspace activates implicitly | [ ] |

## Assignment notes

- Use the [authoring proposal](commitments.toml) for block membership and follow-up. Every blocking dependency remains in this table. Progress, assignments and evidence are governed by the source records.
- PT-GO is the existing owner decision. Only a positive grant on the current subject releases PT-18. A closed question or checked row cannot substitute for that grant.
- The three `review` rows are the only review rounds. Preserve their order and the [agreement](inputs.md#astra-max-review-agreement). A consumed HOLD cannot release dependent work by itself.
- S rows define rules for identity, visibility or membership that could fail across otherwise correct consumers. X rows must reconcile multiple readers, concurrent edits, partial failure or holder state. Standard rows have bounded, known checks.
- External dependencies and grants are [recorded separately](inputs.md#existing-ownership-and-waits). Name real paths and functions, permitted writers and exact focused selectors before a grant. Use synthetic data for shared work until RS2 clears. Keep all private source material and unredacted evidence local throughout.

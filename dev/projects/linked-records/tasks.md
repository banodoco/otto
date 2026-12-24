# Tasks — Linked records and conversations

[Plan](plan.md) · [Inputs](inputs.md)

First ready action for the Lead is the [planning challenge](inputs.md#planning-evidence). Use its findings to prune and place this draft. Record the decision separately from the delivery reviews below. Recheck ownership and actual source pins before assigning work.

**Task ids:** LR-1 through LR-13, RS1 and R.

**Critical path:** LR-1 → LR-2 → RS1 → LR-3 → LR-4 → LR-5 → R → LR-6 → the last applicable consumer change (LR-7 through LR-12) → LR-13. Both review stops are proposals pending LR-D2.

**Test inventory:** Extend relevant cases in `tests/test_records.py`, `test_relationships.py`, `test_views.py`, `test_checks.py`, `test_shared_reads.py`, `test_boards.py`, `test_dispatch_state.py`, `test_effects.py`, `test_transitions.py`, `test_cli.py` and `test_time_snapshot.py`. Add shared round-trip cases and receiving-repo tests only where missing. Follow the actual module moves at the selected revision.

| Task / outcome | Route | Depends on | Scope | Focused proof | Progress |
| --- | --- | --- | --- | --- | --- |
| LR-1 Bind the smallest contract and adoption inventory | S | — | Reconcile overlapping ownership, enumerate actual consumers, pin baseline and freeze minimal examples. Design judgement on identity, scope and extension point. | Show the two journeys on today's tools. Name one owner per interface, including WM-5, board correspondence, Hub and composable operations. Eliminate a duplicate or justify each remaining addition. | [ ] |
| LR-2 Resolve and follow exact sources offline | X | LR-1 | Extend the existing read model, relation index and snapshot adapter. Include editable posts, permalinks, line ranges, aliases and audience filters. | Follow the correction both ways. Rebuild with different storage keys. Show affected briefs. Exercise one reply with several acknowledgements, colliding IDs, cycles, moved or edited posts, stale snapshots and hidden sources. No network or writes. | [ ] |
| RS1 Challenge the shared read contract, proposed one round | S | LR-2 | Independent review of the contract, actual examples and cross-client boundaries before they spread. | Reproduce an ambiguous or forbidden lookup and a successful trace. Record verdict on the exact candidate and dispositions. | [ ] |
| LR-3 Expose one lookup and citation interaction | X | RS1 | Reference formatter, CLI, agent binding, Hub fixture and offline diagnostics. Use [shared descriptions](../composable-record-operations/tooling.md) and fixture-based reads before discovery lands. Coordinate CLI and pack custody. | Paste each native target. Compare rendered links, revision, reasons and refusals across clients. Keep ordinary links readable and diagnose broken declared refs at source. | [ ] |
| LR-4 Guard capture, reply, citation and amendment | X | LR-3 | Use the operations RS1 examples for declared create-and-cite, reply and promotion. Reuse P2, board and delivery owners. Keep free-form input readable. | Refresh after a manual edit. Refuse stale preview, wrong audience, spoofed action and conflicting ID. Replay a timed-out send once with its original identity. No duplicate comment or unsolicited wake. | [ ] |
| LR-5 Prove the candidate through receiving entry points | X | LR-4 | Consume CO-3 and CO-8 in disposable authorised copies. Add shared help, a new pack action and migration guidance. | Complete both journeys. Add a new action once with no client edits. Match previews, refusal reasons and receipts across CLI, Hub and agents. Check native Markdown, version skew, revocation and rollback. | [ ] |
| R Review the integrated candidate, proposed one round | S | LR-5 | Independent end-to-end review of the exact change set including adoption and rollback. | Replay positive and negative journeys and identify what could pass in Otto but fail a real consumer. Link verdict and dispositions. | [ ] |
| LR-6 Publish the accepted Otto capability | X | R | Use CO-7’s immutable pin. Normal release path, compatibility notes and fixtures. | Install the released artifact in a clean workspace. Verify the advertised interface and fail safely on unsupported versions. | [ ] |
| LR-7 Adopt in Otto dev | X | LR-6 | Separate dev pin and pack change. Use a project decision and a board exchange. | Trace the decision to a comment and exact revision through the normal commands. Verify generated guidance and no duplicate reverse comments. | [ ] |
| LR-8 Adopt in Astrid Dev | X | LR-6 | Receiving-owner change for issue intake, role boards and versioned briefs. | Reproduce the 13/2 to 12/3 correction alongside the unchanged HOLD. A free-form bug report remains usable. Trace the reviewed lines after the branch advances. | [ ] |
| LR-9 Adopt in Astrid Marketing | X | LR-6 | Receiving-owner change for campaign briefs, asset references and critiques. | Cite one specific take in two outlines. A later critique leaves that revision addressable and cannot approve publication. | [ ] |
| LR-10 Adopt in the private personal workspace (2nd-RM) | X | LR-6 | Private owner handles capture, recall, optional topic promotion and authored Now and history outlines. | Reuse an uncertain fragment in two contexts, amend it once and retrieve the original colour. No task, forced date or disclosure, including counts on a public view. | [ ] |
| LR-11 Adopt in Otto Hub | X | LR-6 | Hub owner integrates link picker, bounded context, reply preview and authorised snapshots with current chat and portfolio flows. | Same target, scope and stale result as CLI. Verify visibility after revocation, with missing exports and with a mixed-version workspace. No implicit private traversal. | [ ] |
| LR-12 Complete remaining consumer changes | X | LR-6 | Inspect relay, agent integrations, publishing tools and product repositories found in LR-1. Link each applicable local task and deliver its change through that owner. | Prove every active integration reads, writes or passes through the same contract. For a reference-only destination, show why no code change is needed. | [ ] |
| LR-13 Verify rollout and retire duplicates | X | LR-7, LR-8, LR-9, LR-10, LR-11, LR-12 | Recheck the inventory against actual released pins, coordinate retirement with each owner and link results here. | One authorised cross-repo trace works, one prohibited trace reveals nothing. Verify old-path removals or bounded compatibility, rollback and no outstanding unowned consumers. | [ ] |

## Handoff from composable record operations

Use the [producer’s task table](../composable-record-operations/tasks.md#cross-project-dependencies) for external dependencies. LR-1 through LR-3 can run on fixed examples without any new writer. LR-4 design consumes the operations RS1 examples. LR-5 needs the actual CO-3 and CO-8 candidates. LR-6 needs the CO-7 release. Record those identities here when available. A delay there leaves the read-only work available. The two RS1 rows have distinct scopes. Confirm review budgets before assigning either.

## Consumer handoff

The Lead coordinates one outcome. Each receiving owner controls their own changes, checks, release and rollback. The parallel rows cover disjoint repositories. If two rows need the same file, assign that change once and sequence before dispatch. Keep delivery state in the receiving project's task rows. Link evidence from here.

For each consumer record its owner, current and target revision, relevant entry point, local task or PR, actual deployed pin, successful and refused case, old-path disposition and rollback. Use the existing workspace inventory where possible. Private evidence stays private. A missing permission, untested consumer or pending rollout stays open with a named next action. Recheck the list at close so later clients are included.

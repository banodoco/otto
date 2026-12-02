# Transfer checklist — complete workflow and existing work

[Plan](plan.md) · [Tasks](tasks.md) · [Adoption procedure](adoption.md)

This is the evidence checklist requested by the owner after accepting the release/lane setup. Use it once the implementation and new templates have landed. First prove that the shared workflow really transferred into installed Otto; then adopt the lane's existing projects and their existing release/lane. Do not mark an item complete from a source link or a passing wrapper alone.

RD-6 fills the capability and rehearsal evidence; R reviews the exact candidate and proposed transfer. RD-7 records the actual transfer and repeated-run result. This checklist tracks transfer evidence only: project tasks, decisions and progress stay in their canonical packs. Every checked row needs an exact source/candidate identity, actual evidence link and any limitation. All rows start unchecked because implementation and transfer have not run.

## Gate A — the reusable workflow actually transferred

Complete these against the accepted installed candidate after the relevant project/template changes land, before moving the existing work. Recheck affected rows if the integrated candidate changes. Use a clean clone/workspace and an installed distribution outside the Otto source import path; neither an old generated-skill tree nor an Astrid checkout can supply missing behavior.

| Check | State | Evidence to record |
| --- | --- | --- |
| Release master and lane templates are packaged, discoverable and instantiate a valid governed hierarchy. | [ ] | Installed artifact/source identity, actual created records, relationship checks and missing-parent refusal. |
| Standard and loop project templates still produce valid canonical packs and task queues. | [ ] | Accepted F-4/F-5 evidence on this candidate; no recreation of existing projects. |
| Required lead, orchestrator, manager, worker and reviewer responsibilities resolve through inherited guidance. | [ ] | Full document/provenance inventory and role handoff evidence; distinguish responsibilities from skill package names. |
| Release preparation, lane startup, task integration, review, qualification and carry-forward procedures resolve in full. | [ ] | Source-to-Otto contract map from RD-1, full inherited links and supported behavior for every required step. |
| Startup binds the actual release/lane/project, user authority, source, host and proof owner. | [ ] | Real bounded handoff plus missing-authority/capability refusal; cold-read and wake/resume limits separately. |
| Membership and readiness checks reject the realistic failure cases while allowing backlog/history/continuation. | [ ] | RD-4 missing-release, unknown/inconsistent project, conflicting active assignment and false-readiness results. |
| Contribution and selected/full validation use the same canonical identities and preserve required guarantees. | [ ] | Accepted CA/CI component receipts and affected integrated-candidate proof; unresolved live claims remain explicit. |
| Qualification receives remaining claims and binds exact installed/package/source identity and publication/adoption result. | [ ] | Coverage/verdict links, stale/missing evidence refusal and configured local publication procedure. |
| Upgrade and repeated adoption preserve local policy, reject conflicting/foreign ownership and expose changed common guidance. | [ ] | Populated rehearsal, preservation comparison, failure/rollback controls and second-run no-op. |

For each Gate A row record the exact pinned source obligation → corresponding installed Otto artifact/interface → package/source identity → success/refusal evidence → verdict (transferred, intentionally local, blocked, or outside accepted scope). Give local product policy an explicit disposition. Gate A is ready only when every required row has evidence or an explicit accepted scope disposition. An unproven required capability blocks applying the transfer or retiring the bootstrap; it does not block read-only inventory or creation of a disposable rehearsal clone and does not become an unexplained N/A. Preserve the supported manual route when unattended hosting is unavailable and record exactly which claim remains unproven.

## Gate B — inventory the existing release, lane and projects

Capture this inventory from the actual current workspace, not the original planning snapshot. Verify that accepted records are committed/pushed and that outstanding local work and active writers have a custody decision before choosing a clean clone as the destination.

| Existing item to transfer or retain | State | Evidence to record |
| --- | --- | --- |
| [Release master](../../releases/workspace-delivery.md), release ID, scope, rulings, package milestones and qualification references | [ ] | Source path/commit/hash and target mapping; no new empty release substitutes for this record. |
| [Lane brief](../../releases/workspace-delivery/briefs/workspace-delivery.md), lane ID, membership, order, role/host bindings and limits | [ ] | Source path/commit/hash and target mapping; one canonical continuing lane. |
| [Foundation project](../complete-workspace-foundation/plan.md) with its inputs, tasks and supporting evidence | [ ] | Stable ID/path/title, live task/dependency/progress/evidence and decision/review manifest. |
| [Validation project](../change-aware-validation/plan.md) with inputs, tasks, costs and evidence | [ ] | Same preservation manifest, including actual measurements and unresolved decisions. |
| [Contribution project](../contribution-automation/plan.md) with inputs, tasks, inventory and evidence | [ ] | Same preservation manifest, including permission/live-proof limits. |
| [Delivery project](plan.md) with inputs, tasks, adoption contract, this checklist and evidence | [ ] | Same preservation manifest; retain RD-7's actual in-progress state until its evidence is complete. |
| [astrid-dev adoption project](../astrid-dev-adoption/plan.md) with its inputs, tasks and evidence | [ ] | Same preservation manifest. It is still in flight at RD-7: transfer its live task state, holds and custody as they stand. |
| Front doors, local authored guidance, configuration, pipeline and generated-output ownership | [ ] | Reviewed update set, unchanged local-policy hashes, old/new pin and generated provenance. |
| Existing boards #56/#57/#58/#59/#61 and the adoption board once opened, cursors, branches/heads, active writers, holds and review consumption | [ ] | Actual current identities and custody; reuse external boards/refs, do not recreate or duplicate them. |

Gate B is ready when the release, lane and all lane project packs are accounted for, the exact transfer delta is reviewable and no outstanding work can be lost. Preserve prior state and evidence; normal new RD-7 proof/progress is an intentional recorded addition, not a preservation failure. Preserve canonical paths by default. Any necessary relocation needs an explicit old-to-new mapping with the same project identity, evidence and repaired references; it is not permission to regenerate authored plans from templates.

## Gate C — clean-clone adoption and actual verification

Default rehearsal venue: a clean clone of the existing Otto repository at the accepted current commit, with the exact installed candidate/release. Re-cloning supplies a clean working copy of the same records; the accepted adoption mechanism updates that copy to the finished workflow. Reuse an existing clean checkout if it proves the same isolation. Keep the original working copy until preservation and custody checks are complete.

| Actual action/result | State | Evidence to record |
| --- | --- | --- |
| Verify M2's immutable tag/commit and installed artifact; recapture current source and all Gate B identities immediately before RD-7. | [ ] | Actual old/new identities and fresh preservation manifest. |
| Run the accepted adoption dry-run on the clean populated clone. | [ ] | Exact command/interface, source/destination, proposed paths and confirmation of no mutation. |
| Apply the reviewed transfer for the existing release, lane and projects. | [ ] | Actual bounded diff/effects and preserved semantic-state comparison; no replacement projects, boards or branches. |
| Validate release → lane → the same lane projects → their current task queues, all entrypoints and full inherited guidance. | [ ] | Installed checks, navigation/provenance and supported real session/proof-owner handoff. |
| Rerun the same import/adoption on the resulting workspace. | [ ] | No unintended authored/generated delta and no duplicate records, roles, skills, messages or boards. |
| Switch active references and retire the temporary Astrid bootstrap after equivalent inherited behavior succeeds. | [ ] | Reviewed cutover, remaining local bindings and no hidden Astrid dependency. |
| Land the accepted adoption and verify the resulting authoritative checkout; retain an honest rollback and remaining-claims receipt. | [ ] | Merged head/tree, applicable post-merge proof, preservation result and accountable next action. |

Only Gate C's actual receipts close RD-7. The organizational release also needs the accepted astrid-dev adoption, which starts after RD-7. Gate A proves the reusable capability; Gate B accounts for existing work; a rehearsal or fresh clone alone does not prove the real adoption completed.

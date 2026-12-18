# Inputs — Multi-repo delivery

[Plan](plan.md) · [Tasks](tasks.md)

## Planning evidence

**Scope decision:** Prepared for the [multi-repo delivery lane](../../releases/organisations/briefs/multi-repo-delivery.md). The end state is a workspace that can opt into preparing, checking and landing one change across several repositories. **Pending owner approval** of the scope, the branch policy `project/multi-repo-delivery` and the review rounds below before any card starts.

**Prior art:**
- Otto's check registry and runner (`otto/checks.py`), the declared pipeline (`dev/pipelines/delivery.toml`), the packaged delivery and lane declarations (`templates/delivery/`) and the release/lane record kinds in `dev/otto.toml`.
- Chunk admission and PR-diff recheck (`otto/chunks.py`), which already prove a single repository's changed paths against a declaration; MR-3 generalises it per repository.
- The [organisation templates project](../organisation-templates/plan.md) already defines selection of a template at `otto new` and inheritance by pin; the release train is one such template.

**Approach:** five delivery seams plus one graduation proof, in one dependency graph. Fix state first (MR-1), then resolve the release graph and prove scope and artifact contracts (MR-2, MR-3, MR-4), compose them into an opt-in template (MR-5), then graduate on an unrelated fixture (MR-6). Reuse existing machinery rather than adding a runner, registry or dependency language.

**Challenge:** an Astra review narrowed the first draft. It removed four concerns to keep the mechanism opt-in and single-purpose, and their homes are recorded in the plan's out-of-scope list: the worker `AgentAdapter` and replay ([Fleet Operations](../../releases/managed-workers/briefs/fleet-operations.md)), auto-merge ([transitions-and-dispatch](../../releases/dispatch-mechanism/briefs/transitions-and-dispatch.md)) and weighted CI shards ([change-aware validation](../change-aware-validation/plan.md)). The output is the six-card DAG in [tasks.md](tasks.md).

**Proof and limits:** MR-6 is the graduation proof on an unrelated, non-Astrid fixture. Limits: the proof is a fixture, not a production consumer; a real consumer adoption is that consumer owner's separate decision. A single-repo project must be observably unchanged.

**Review rounds:** recommend one independent `R` round on the MR-5 candidate; the ordering- and concurrency-sensitive cards (MR-2, MR-5) name their specific difficulty in [tasks.md](tasks.md). **Pending owner confirmation.**

**Run start:** Pending — no run is authorized. The lane brief records the holder, board and dispatcher before any `GO`.

## Owner decisions

- [ ] **Branch policy and integration destination.** Options: land every card on `project/multi-repo-delivery` and integrate from there (recommended, keeps one reviewable candidate), or land card-by-card on main. Recommendation: `project-branch`, per the plan. **Pending.**
- [ ] **Opt-in only.** Options: a selected `release-train` template a workspace chooses (recommended), or a default applied to every multi-repo-capable workspace. Recommendation: selected only; a single-repo workspace is unchanged. **Pending.**
- [ ] **Review allowance.** Options: one independent `R` round on the MR-5 candidate (recommended), or none before graduation. **Pending.**

## Source identities

Record the exact revisions, retained changes, dependencies and intended integration destination before implementation. Distinguish historical snapshots from current source.

- Otto `main`: recorded at lane launch; see the lane brief and the task receipts.
- Astrid Dev and Astrid Marketing: not consumed by this project — MR-6 uses an unrelated fixture precisely to avoid an Astrid dependency.

## References

- [Lane brief](../../releases/organisations/briefs/multi-repo-delivery.md).
- [Release — Organisations from Otto](../../releases/organisations.md).
- [Change-aware validation](../change-aware-validation/plan.md), [Fleet Operations lane](../../releases/managed-workers/briefs/fleet-operations.md) and [transitions-and-dispatch lane](../../releases/dispatch-mechanism/briefs/transitions-and-dispatch.md) for the split-out concerns.

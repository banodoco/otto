# Multi-repo delivery

<!-- block:delivery-links:start -->
<!-- Generated view: delivery-links-project-multi-repo-delivery; sources: release, lane and project records. Do not edit. -->
[Strategy](../../strategy.md) · [Organisations from Otto](../../releases/organisations.md) (active) → [Multi-repo delivery](../../releases/organisations/briefs/multi-repo-delivery.md) (closed)
<!-- block:delivery-links:end -->

**Project:** Multi-repo delivery

**Goal:**
- A change that spans several repositories is prepared, checked and landed as one unit. Before work starts, the exact revision of every repository it names is fixed; before landing, those revisions are re-verified and the change's real paths are proved against its declared scope in each repository.
- An exported artifact is checked against the repository that consumes it before it is published. The mechanism stays opt-in: a single-repository project keeps today's behaviour and the release train is a selected template, never a default.

**Status:** queued

**Owner:** Unassigned

**Estimate:** TBD — size MR-1 first and re-estimate from its measured floor.

**Waiting on:** Lane launch and assignment. Start after the [lane brief](../../releases/organisations/briefs/multi-repo-delivery.md) records a holder. A card may rely on a command or check only after verifying it in the installed pin.

## Outcome and scope

Deliver one mechanism, owned by Otto dev, that a project can opt into when a single change must land across more than one repository. The mechanism fixes repository state, proves declared scope and artifact contracts across repos, and offers an optional release train. A repository that hosts no cross-repo change keeps the current single-repo behaviour and selects nothing.

**Branch policy:** `project-branch`. Every card lands on `project/multi-repo-delivery` and is integrated from there; no card writes main directly.

The work is six cards in one dependency graph. Recording this plan authorizes none of them.

1. **A workspace snapshot lockfile (MR-1).** Record the immutable revision of each named repository in one `snapshot.json`, detect drift when the working copies move, and check out the pinned revisions before a run. A verification failure is reported as an environment fault (`exit 3`, ENV) distinct from an ordinary test failure, so a retry is not mistaken for a code fix.
2. **A cross-repo release graph (MR-2).** Resolve, for one release, every target repository and branch, verify ancestry with `ls-remote`/API reads rather than local trust, and carry unfinished work forward explicitly. This is the ordering- and concurrency-sensitive card: a wrong assumption about carried work can survive its own proof.
3. **Repo-qualified scope enforcement (MR-3).** Extend `otto/chunks.py` with `otto/landing_scope.py` so a card's declared scope is proved against the actual changed paths of its pull request **per repository**, not against a single flattened path set.
4. **A producer-consumer contract check (MR-4).** Validate an artifact a repository exports against the downstream repository that consumes it, before publication, so a producer cannot land a shape its consumer cannot read.
5. **An opt-in release-train template (MR-5).** Add `templates/release-train/` as a selected template: a final manifest that is immutable once frozen, readiness and chokepoint detection with cycle rejection, and an owner approval gate. It composes MR-2, MR-3 and MR-4 and is never forced on a simple repository.
6. **An external graduation proof (MR-6).** Prove the whole mechanism on an unrelated, non-Astrid multi-repo fixture: one cross-repo change completes with zero Astrid-specific code and no Astrid checkout.

**Out of scope (owned elsewhere, do not absorb):**

- The worker `AgentAdapter` and replay/record behaviour stay in the [Fleet Operations lane](../../releases/managed-workers/briefs/fleet-operations.md).
- Auto-merge policy stays in the [transitions-and-dispatch lane](../../releases/dispatch-mechanism/briefs/transitions-and-dispatch.md).
- Weighted and sharded CI selection stays in the [change-aware validation project](../change-aware-validation/plan.md); this project consumes its selector, it does not extend it.
- Any second test runner, registry or dependency language. Reuse Otto's existing check registry, pipelines and delivery declarations.

## Existing work and decision

Reuse Otto's existing machinery rather than a parallel one: the check registry and runner, the declared pipeline in `pipelines/delivery.toml`, the chunk admission and PR-diff recheck in [`otto/chunks.py`](../../../otto/chunks.py), release and lane declarations, and the packaged delivery declarations and templates. The snapshot lockfile is a new seam, not a new record kind. The release train is a project/workspace template in the sense the [organisation templates project](../organisation-templates/plan.md) already defines.

The plan was challenged and narrowed with an Astra review: AgentAdapter, replay, auto-merge and weighted CI shards were split out as listed above, leaving the five delivery seams plus one graduation proof. Full detail is in [inputs.md](inputs.md#planning-evidence).

## Sequence and readiness

MR-1 → MR-2, MR-3 and MR-4 (all depend on MR-1 and may proceed in parallel) → MR-5 (needs MR-2, MR-3 and MR-4) → MR-6 (needs MR-5). The critical path is MR-1 → MR-4 → MR-5 → MR-6, or MR-1 → MR-3 → MR-5 → MR-6 if scope enforcement is the slower branch. See the [cards and checks](tasks.md). Integration requires the lane's launch and a recorded holder per card.

## Interfaces and handoff

**Consumes:** the pinned Otto package (exact tag recorded in `dev/otto.toml`); the declared pipelines and delivery declarations; `otto/chunks.py` PR-diff recheck; the check registry and its `exit` contract.

**Produces:** `otto/snapshot.py` with `snapshot.json`; `otto/release_graph.py`; `otto/landing_scope.py` and the multi-repo extension to `otto/chunks.py`; `otto/consumer_contract.py`; `templates/release-train/`; a recorded external graduation run with its fixture identities.

The next consumer is any workspace whose release spans repositories. A single-repo workspace selects and consumes nothing from this project.

## Completion

- A multi-repo change completes end to end on an unrelated fixture: its snapshot is fixed and re-verified, its paths are proved in scope per repository, its exported artifact is checked against its consumer, and the release train's manifest is frozen and immutably re-read.
- Drift between the lockfile and the working copies is refused with an ENV (exit 3) result distinct from a test failure.
- A single-repo project that selects nothing behaves exactly as before.
- Limits: the graduation proof uses a fixture, not a production consumer; a real consumer adoption is a separate decision for that consumer's owner.

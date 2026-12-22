# Chunk C1 — the chunk primitive

[Plan](../plan.md) · [Tasks](../tasks.md) · [Rounds](../rounds.md) · [Chunk check rubric](../../../../templates/contribution/chunk-check.md)

**Chunk:** C1 · **Class:** complex · **Target repository:** `banodoco/otto` · **`pr_base`:** `main` · **Branch:** `lead/chunk-primitive` · **Admission:** Pending — no sense-check receipt recorded yet.

One chunk, one page, one pull request: the first real chunk of the loop, and the first use of the rubric it adds. The six lines below are answered in place; the classification is mechanical, not asserted.

**1. Prior art.** Searched `otto/` (`chunks.py` absent — nearest neighbours are `checks.py`'s root-anchored glob, `declarations.py`'s guarded transitions and `delivery_guards.py`'s workspace readers), `guidance/workstreams/` (`building-on-otto.md` is the layer rule; `sense-check.md` and `plan.md` are the challenge procedures), `templates/dispatch/` (`review-verdict.toml` is the receipt shape this reuses) and `templates/contribution/` (the three PR forms). Nearest existing mechanism: `review-verdict.toml` plus a workspace `software.lifecycle` reader. Nothing existing classifies a chunk or binds an admission to text.

**2. Layer home.** Core, template and workspace, per `otto:workstreams/building-on-otto`: the classifier, the chunk SHA and the two re-checks are workspace-neutral mechanisms (`otto/chunks.py`); the rubric and the admission transition are opt-in opinions (`templates/contribution/chunk-check.md`, `templates/dispatch/chunk-admit.toml`); the boundary citations belong to the packaged guidance (`guidance/workstreams/sense-check.md`, `plan.md`). No repository, workspace or operator command is named in core; the workspace supplies its own `protected_paths` and its own reader.

**3. Lane / project home.** No new lane and no new project. The chunk is the loop's own work ([plan.md](../plan.md), standing task IL-0) and lands as three rows in [tasks.md](../tasks.md) under the existing `N` route; the loop's `R` review stop already covers it.

**4. Bounded scope.** Target repository `banodoco/otto`, `pr_base` `main`, branch `lead/chunk-primitive`, one PR. Three rows, no dependencies outside the chunk itself. Non-goals: no new CLI verb, no check registration, no copy of `chunk-admit.toml` into `dev/transitions/`, no `chunk` record kind in `dev/otto.toml`, no change to any other worktree or running process.

**5. Authority and invariants.** Trusted `main` only; one writer on `otto/chunks.py`, `otto/checks.py` is imported read-only and unmodified. Permissions do not widen: the transition declares planner, reviewer, dispatcher, orchestrator and manager roles and re-verifies the record's identity, class and SHA. Owner gates unchanged — no spend, no publication, no release, no tag. Core names no consumer; path matching reuses the one existing glob rather than adding a second.

**6. Proof and rollback.** Focused proof: `python3 -m unittest discover -s tests -p "test_chunks.py"` plus the four named suites, and `otto skills build && otto check` in `dev/`. Rollback is one PR revert — the change is additive except for one sentence each in three guidance and form files. Loop delta: this chunk is the loop's first landed improvement produced through the rubric; [rounds.md](../rounds.md) records the round.

## Proposed tasks.md rows

| Task / outcome | Route | Depends on | Scope | Focused proof | Progress |
| --- | --- | --- | --- | --- | --- |
| C1-1 **Chunk classifier and immutable chunk SHA.** Add the pure, workspace-neutral mechanism: `classify_chunk`, `chunk_sha256`, `verify_chunk_admission`, `recheck_pr_diff` and the overridable protected-path defaults. | N | — | `otto/chunks.py`, `tests/test_chunks.py` | `python3 -m unittest discover -s tests -p "test_chunks.py"` green; fail-closed cases refuse empty, ambiguous and protected-path input. | [x] |
| C1-2 **Rubric, admission transition and boundary citations.** Add the shared per-chunk rubric and the declared `chunk-admit` transition, and make the layer boundary a required input to both the pre-code and post-code sense check. | N | — | `templates/contribution/chunk-check.md`, `templates/dispatch/chunk-admit.toml`, `guidance/workstreams/{sense-check,plan}.md`, `templates/contribution/implementation-review.md` | `discover_declarations` reports no errors and the declaration's guards and effect resolve; the citations are present in all three documents. | [x] |
| C1-3 **First real chunk record.** Record this chunk: the six rubric lines, its rows, its classification inputs and its pending admission. | N | — | `dev/projects/live-improvement-loop/chunks/C1-chunk-primitive.md` | This page classifies as `complex` from the block below, and `otto check` stays green in `dev/`. | [x] |

## Classification

The classifier's inputs, exactly:

```toml
touched_paths = [
  "otto/chunks.py",
  "tests/test_chunks.py",
  "templates/contribution/chunk-check.md",
  "templates/contribution/implementation-review.md",
  "templates/contribution/README.md",
  "templates/dispatch/chunk-admit.toml",
  "guidance/workstreams/sense-check.md",
  "guidance/workstreams/plan.md",
  "dev/projects/live-improvement-loop/chunks/C1-chunk-primitive.md",
]
repos = ["banodoco/otto"]
lanes = ["live-improvement-loop"]
deleted_lines = 0
changes_authority_or_schema = false
```

`classify_chunk` returns `complex`: `otto/chunks.py` matches `otto/**`, three files match `templates/**` and two match `guidance/**`, so the chunk crosses the protected paths that carry authority and published shapes. It is a single-repository, single-lane, additive change, and it is still `complex` — which is the point of proving the class mechanically instead of arguing it.

The record cannot carry a SHA-256 of itself. The immutable chunk SHA is recorded in the admission receipt (`chunk_sha256`), taken over this page's canonical text including the rows, the target repository and `pr_base` above; any later edit invalidates that acceptance. Admission is not activation, integration, publication or deployment authority.

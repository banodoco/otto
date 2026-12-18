# Chunk C5b — immutable SHA pins in `check (pinned)`

[Plan](../plan.md) · [Tasks](../tasks.md) · [Rounds](../rounds.md) · [Chunk check rubric](../../../../templates/contribution/chunk-check.md)

**Chunk:** C5b · **Class:** complex · **Target repository:** `banodoco/otto` · **`pr_base`:** `main` · **Branch:** `loop/c5b-sha-pin-ci` · **Depends on:** [C2](C2-policy-check-pr.md) (trusted-base resolution)

**Admission:** `ACCEPT` — receipt `chunk_sha256` `ba53cdc86089580ba3a7f8d928cf96e9b46c66f3a3d421f682b9095921c5da9a` bound to this page's canonical text with this line removed ([Classification](#classification)); the class, `pr_base` and rows above and below are covered.

One chunk, one page, one pull request: Otto's own pinned check must be able to test a commit it has not tagged yet, without accepting an arbitrary commit. The six lines below are answered in place; the classification is mechanical, not asserted.

**1. Prior art.** Read `.github/workflows/dev-workspace.yml`: its `check (pinned)` job reads `[otto] tag` and `commit` together, verifies the tag points at the commit, and installs `banodoco-otto @ git+https://github.com/banodoco/otto@$tag`, so a commit that is not yet tagged cannot be checked `pinned` — the v0.5.0 bootstrap deadlock for Otto and every consumer. `cli.py new`'s `--pin-commit` / `--pin-tag` flags and the contribution modules (`contribution_auto_merge.py::_trusted_target`, `contribution_setup.py::render_caller`) already resolve a trusted repository and base but are not consulted by the workflow. Admitting a bare commit *and* proving its ancestry is new.

**2. Layer home.** Workspace CI and core, per `otto:workstreams/building-on-otto`: the pin form is the workspace's own CI contract (`.github/workflows/dev-workspace.yml`), and the ancestry decision reuses [C2](C2-policy-check-pr.md)'s trusted-base resolver rather than adding a second one. No repository is hard-coded in core beyond the canonical `banodoco/otto` the workflow already names.

**3. Lane / project home.** No new lane and no new project. The chunk lands as rows under the loop's `N` route in [tasks.md](../tasks.md). It is independent of the runtime chunks and can run right after C2; the pin form serves Otto and every consumer repository.

**4. Bounded scope.** Target repository `banodoco/otto`, `pr_base` `main`, branch `loop/c5b-sha-pin-ci`, one PR. Three rows. Non-goals: no release, tag or package publication; no change to the `check (source)` job; no new credential or network permission; no move of any consumer pin; and no other worktree or running process.

**5. Authority and invariants.** Trusted `main` only; one writer on `.github/workflows/dev-workspace.yml` and its test. Existing tag support is preserved — the stricter commit form only *narrows* what is accepted. The commit-SHA form MUST verify that the exact commit is reachable from the canonical `banodoco/otto` trusted `main` or a release tag; an arbitrary fork commit or a mutable ref (branch, `HEAD`, short SHA) is refused, so the pin stays immutable and trusted. Owner gates unchanged — no spend, no publication, no release.

**6. Proof and rollback.** Focused proof: the pinned job installs Otto from a bare 40-character commit SHA and passes; a commit that is not reachable from `banodoco/otto` main or a release tag is refused; a mutable ref is refused; the tag-and-commit form still refuses a mismatched tag. Rollback is one PR revert — the change is additive. Loop delta: Otto's own workspace can gate a release candidate before it is tagged; [rounds.md](../rounds.md) records the round.

## Proposed tasks.md rows

| Task / outcome | Route | Depends on | Scope | Focused proof | Progress |
| --- | --- | --- | --- | --- | --- |
| C5b-1 **Commit-SHA pin.** Let `check (pinned)` install Otto from an immutable 40-character commit SHA, preserving the existing tag form. | N | C2 | `.github/workflows/dev-workspace.yml` | The pinned job installs from a bare commit SHA and passes; the tag-and-commit form still refuses a tag whose commit does not match. | [ ] |
| C5b-2 **Trust ancestry.** Verify the pinned commit is reachable from the canonical `banodoco/otto` trusted `main` or a release tag, and reject an arbitrary fork commit or a mutable ref. | N | C5b-1 | `.github/workflows/dev-workspace.yml`, `tests/test_pin_trust.py` | A commit outside `banodoco/otto` main/release ancestry is refused; a branch, `HEAD` or short SHA is refused; a reachable commit passes. | [ ] |
| C5b-3 **Chunk record.** Record this chunk: the six rubric lines, its rows, its classification inputs and its ACCEPT receipt. | N | C5b-1, C5b-2 | `dev/projects/live-improvement-loop/chunks/C5b-sha-pin-ci.md` | This page classifies as `complex` from the block below and its `chunk_sha256` recomputes; `otto check` stays green in `dev/`. | [ ] |

## Classification

The classifier's inputs, exactly:

```toml
touched_paths = [
  ".github/workflows/dev-workspace.yml",
  "tests/test_pin_trust.py",
  "dev/projects/live-improvement-loop/chunks/C5b-sha-pin-ci.md",
]
repos = ["banodoco/otto"]
lanes = ["live-improvement-loop"]
deleted_lines = 0
changes_authority_or_schema = false
```

`classify_chunk` returns `complex`: `.github/workflows/dev-workspace.yml` matches `.github/workflows/**`, the protected path that carries Otto's own required check. It is a single-repository, single-lane, additive change and it is still `complex`, which is the point of proving the class mechanically instead of arguing it.

The record cannot carry a SHA-256 of itself. The immutable chunk SHA is recorded in the `**Admission:**` line above (`chunk_sha256`), taken over this page's canonical text with the admission line removed — reproduce it with `python3 -c "import sys; from otto.chunks import chunk_sha256; print(chunk_sha256(''.join(l for l in open(sys.argv[1]) if not l.startswith('**Admission:**'))))" dev/projects/live-improvement-loop/chunks/C5b-sha-pin-ci.md`. Any later material edit invalidates that acceptance. Admission is not activation, integration, publication or deployment authority.

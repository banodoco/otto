# Chunk C2 — policy checks and a trusted-`main` `otto check-pr`

[Plan](../plan.md) · [Tasks](../tasks.md) · [Rounds](../rounds.md) · [Chunk check rubric](../../../../templates/contribution/chunk-check.md)

**Chunk:** C2 · **Class:** complex · **Target repository:** `banodoco/otto` · **`pr_base`:** `main` · **Branch:** `loop/c2-policy-check-pr`

**Admission:** `ACCEPT` — receipt `chunk_sha256` `f4fe2088c20c87bba1f109c87061fce81c0cddbe21d4857001971b37a89fc086` bound to this page's canonical text with this line removed ([Classification](#classification)); the class, `pr_base` and rows above and below are covered.

One chunk, one page, one pull request: the loop's second affirmed chunk and its first admitted *through* the [C1](C1-chunk-primitive.md) primitive. The six lines below are answered in place; the classification is mechanical, not asserted.

**1. Prior art.** Searched `otto/`: the nearest mechanisms are `chunks.py::recheck_pr_diff` (re-evaluates a real pull-request diff against an admission), `checks.py` (`_matches`'s one root-anchored glob, `check_policies`, `_apply_policies`) and the contribution modules (`contribution_auto_merge.py::_trusted_target`, `contribution_intake.py`, which already resolve a trusted `base_ref` and `source_commit`). `cli.py`'s `check --base --event|--body-file` is the existing PR-shaped entry, but it runs the workspace checks only and names no policy evaluator of its own. Nothing evaluates a workspace's declared policies over a pull-request diff against a trusted base in one verb, so C2 has no existing home.

**2. Layer home.** Core, per `otto:workstreams/building-on-otto`: the evaluator is a workspace-neutral, read-nothing mechanism (`otto/policies.py`), and `otto check-pr` is a third CLI surface beside `check`. No repository, workspace or operator command is named in core; the workspace supplies its own declared policies and its own trusted base. Path matching reuses `otto.checks._matches` rather than adding a second glob, exactly as `otto/chunks.py` does.

**3. Lane / project home.** No new lane and no new project. The chunk is the loop's own tooling ([plan.md](../plan.md), standing task IL-0) and lands as rows under the existing `N` route in [tasks.md](../tasks.md); the loop's `R` review stop already covers it.

**4. Bounded scope.** Target repository `banodoco/otto`, `pr_base` `main`, branch `loop/c2-policy-check-pr`, one PR. Three rows, no dependency outside C1. Non-goals: no new packaged check registration, no network or GitHub credential, no change to `otto/checks.py` beyond importing its matcher, no second transition, no copy into `dev/transitions/`, no spend, and no other worktree or running process.

**5. Authority and invariants.** Trusted `main` only; one writer on `otto/policies.py`, `otto/cli.py` and `tests/test_policies.py`. `otto/checks.py` and `otto/chunks.py` are imported read-only and unmodified. Permissions do not widen: the verb is read-only over a diff and re-verifies the base it was given. Owner gates unchanged — no spend, no publication, no release, no tag. Core names no consumer.

**6. Proof and rollback.** Focused proof: `python3 -m unittest discover -s tests -p "test_policies.py"` and `test_chunks.py` green, and `python3 -m otto.cli --root dev check` exit 0. Fail-closed cases: an empty change set, a base that is not the trusted `main`, and a policy that names no path. Rollback is one PR revert — the change is additive. Loop delta: the loop can now bind a policy to a pull request the same way it binds a chunk; [rounds.md](../rounds.md) records the round.

## Proposed tasks.md rows

| Task / outcome | Route | Depends on | Scope | Focused proof | Progress |
| --- | --- | --- | --- | --- | --- |
| C2-1 **Policy evaluator.** Add the pure, workspace-neutral evaluator: declared policies over a set of changed paths and a deletion count, reusing `otto.checks._matches`, with fail-closed defaults. | N | C1 | `otto/policies.py`, `tests/test_policies.py` | `python3 -m unittest discover -s tests -p "test_policies.py"` green; an empty change set and a nameless path fail closed. | [ ] |
| C2-2 **Trusted-`main` `otto check-pr`.** Add the verb: resolve the trusted `main` base, read the pull-request diff against it, run the workspace checks plus the chunk and policy re-check, and refuse a base that is not trusted. | N | C2-1 | `otto/cli.py`, `tests/test_policies.py` | `otto check-pr --base main --event <payload>` runs the workspace and policy checks; a non-trusted base is refused; `otto check` stays green in `dev/`. | [ ] |
| C2-3 **Chunk record.** Record this chunk: the six rubric lines, its rows, its classification inputs and its ACCEPT receipt. | N | C2-1, C2-2 | `dev/projects/live-improvement-loop/chunks/C2-policy-check-pr.md` | This page classifies as `complex` from the block below and its `chunk_sha256` recomputes; `otto check` stays green in `dev/`. | [ ] |

## Classification

The classifier's inputs, exactly:

```toml
touched_paths = [
  "otto/policies.py",
  "otto/cli.py",
  "tests/test_policies.py",
  "dev/projects/live-improvement-loop/chunks/C2-policy-check-pr.md",
]
repos = ["banodoco/otto"]
lanes = ["live-improvement-loop"]
deleted_lines = 0
changes_authority_or_schema = false
```

`classify_chunk` returns `complex`: `otto/policies.py` and `otto/cli.py` match `otto/**`, the protected paths that carry the package's own mechanism and its command surface. It is a single-repository, single-lane, additive change and it is still `complex`, which is the point of proving the class mechanically instead of arguing it.

The record cannot carry a SHA-256 of itself. The immutable chunk SHA is recorded in the `**Admission:**` line above (`chunk_sha256`), taken over this page's canonical text with the admission line removed — reproduce it with `python3 -c "import sys; from otto.chunks import chunk_sha256; print(chunk_sha256(''.join(l for l in open(sys.argv[1]) if not l.startswith('**Admission:**'))))" dev/projects/live-improvement-loop/chunks/C2-policy-check-pr.md`. Any later material edit invalidates that acceptance. Admission is not activation, integration, publication or deployment authority.

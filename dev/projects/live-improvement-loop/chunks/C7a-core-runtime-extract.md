# Chunk C7a — core runtime extract

[Plan](../plan.md) · [Tasks](../tasks.md) · [Rounds](../rounds.md) · [Chunk check rubric](../../../../templates/contribution/chunk-check.md)

**Chunk:** C7a · **Class:** complex · **Target repository:** `banodoco/otto` · **`pr_base`:** `main` · **Branch:** `loop/c7a-core-runtime-extract`

**Admission:** `ACCEPT` — receipt `chunk_sha256` `ba8ca89f0af432088cb71988f5167769c1d2d8dcd82be4e8ae32aaf4f0289865` bound to this page's canonical text with this line removed ([Classification](#classification)); the class, `pr_base` and rows above and below are covered.

One chunk, one page, one pull request: the loop's distribution step, split so the primitives land in core *before* anything wires them. It promotes the runtime the loop proved in the relay into `otto/`, and nothing more. The six lines below are answered in place; the classification is mechanical, not asserted.

**1. Prior art.** Inspected `otto/` and the relay: the primitives already exist and are proven — `personal-relay/otto_tools/brief.py` (one deterministic four-layer launch renderer), `personal-relay/otto_tools/lead_digest.py` (`kind: "lead-digest"`, the Lead's one check-in and workspace rollup) and `personal-relay/relay/lanes.py` (the single-writer supervisor with a `usd_per_hour` cap and a `3×` repeat-failure pause). Otto core already ships `compose`, `upgrade` and the org-template machinery. What is missing is the extraction: the primitives live outside the package, so no workspace inherits them. This is the "same improvement, copied by hand" the loop exists to delete.

**2. Layer home.** Core, per `otto:workstreams/building-on-otto`: the extracted mechanisms are workspace-neutral and read nothing beyond the observations the caller supplies (`otto/brief.py`, `otto/lead_digest.py`, `otto/lanes.py`). No repository, workspace or operator command is named in core; the workspace supplies its own lanes, boards and metric contract. This chunk does **not** wire the `software` template — that is [C7b](C7b-software-template-adoption.md) — and it does not modify `personal-relay`.

**3. Lane / project home.** No new lane and no new project. The chunk is the loop's own distribution ([plan.md](../plan.md), standing task IL-0) and lands as rows under the existing `N` route in [tasks.md](../tasks.md). [C5a](C5a-ready-gate.md) and [C6](C6-ephemeral-wake-role.md) both depend on it; it has no dependency of its own.

**4. Bounded scope.** Target repository `banodoco/otto`, `pr_base` `main`, branch `loop/c7a-core-runtime-extract`, one PR. Two rows, no dependency outside itself. Non-goals: no template wiring ([C7b](C7b-software-template-adoption.md)); no change to `personal-relay`; no change to the `lead-digest` `schema_version` or its `summary` keys; no new hosted service; no release, tag or consumer pin; and no other worktree or running process.

**5. Authority and invariants.** Trusted `main` only; one writer on `otto/brief.py`, `otto/lead_digest.py`, `otto/lanes.py` and their tests. The extracted code keeps its behaviour byte-for-byte and its contract; the supervisor is still the only writer and still holds the one writer lock. Permissions do not widen; core names no consumer. Owner gates unchanged — no spend, no publication, no release, no tag.

**6. Proof and rollback.** Focused proof: `python3 -m unittest tests.test_brief tests.test_lead_digest tests.test_lane_supervisor` green, with the rendered brief and the digest's `summary` keys unchanged against the relay's fixtures. Rollback is one PR revert — the change is additive and the relay keeps its copy until [C7b](C7b-software-template-adoption.md). Loop delta: the primitives now live at their home; [rounds.md](../rounds.md) records the round.

## Proposed tasks.md rows

| Task / outcome | Route | Depends on | Scope | Focused proof | Progress |
| --- | --- | --- | --- | --- | --- |
| C7a-1 **Extract the brief renderer.** Move `otto_tools/brief.py`'s four-layer launch renderer into core as `otto/brief.py`, keeping its output byte-for-byte and its routes. | N | — | `otto/brief.py`, `tests/test_brief.py` | `python3 -m unittest tests.test_brief` green; the rendered brief is unchanged against the relay's fixture. | [ ] |
| C7a-2 **Extract the digest and the supervisor.** Move `otto_tools/lead_digest.py` and `relay/lanes.py`'s supervisor into core as `otto/lead_digest.py` and `otto/lanes.py`, keeping `schema_version`, the `summary` keys and the writer lock. | N | C7a-1 | `otto/lead_digest.py`, `otto/lanes.py`, `tests/test_lead_digest.py`, `tests/test_lane_supervisor.py` | Focused tests green; the digest's `summary` keys are unchanged; one writer lock is still enforced. | [ ] |
| C7a-3 **Chunk record.** Record this chunk: the six rubric lines, its rows, its classification inputs and its ACCEPT receipt. | N | C7a-1, C7a-2 | `dev/projects/live-improvement-loop/chunks/C7a-core-runtime-extract.md` | This page classifies as `complex` from the block below and its `chunk_sha256` recomputes; `otto check` stays green in `dev/`. | [ ] |

## Classification

The classifier's inputs, exactly:

```toml
touched_paths = [
  "otto/brief.py",
  "otto/lead_digest.py",
  "otto/lanes.py",
  "tests/test_brief.py",
  "tests/test_lead_digest.py",
  "tests/test_lane_supervisor.py",
  "dev/projects/live-improvement-loop/chunks/C7a-core-runtime-extract.md",
]
repos = ["banodoco/otto"]
lanes = ["live-improvement-loop"]
deleted_lines = 0
changes_authority_or_schema = false
```

`classify_chunk` returns `complex`: `otto/brief.py`, `otto/lead_digest.py` and `otto/lanes.py` match `otto/**`, the protected paths that carry the package's mechanism. It is a single-repository, single-lane, additive change and it is still `complex`, which is the point of proving the class mechanically instead of arguing it.

The record cannot carry a SHA-256 of itself. The immutable chunk SHA is recorded in the `**Admission:**` line above (`chunk_sha256`), taken over this page's canonical text with the admission line removed — reproduce it with `python3 -c "import sys; from otto.chunks import chunk_sha256; print(chunk_sha256(''.join(l for l in open(sys.argv[1]) if not l.startswith('**Admission:**'))))" dev/projects/live-improvement-loop/chunks/C7a-core-runtime-extract.md`. Any later material edit invalidates that acceptance. Admission is not activation, integration, publication or deployment authority.

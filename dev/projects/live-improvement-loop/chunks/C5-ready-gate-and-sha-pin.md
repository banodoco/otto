# Chunk C5 — `otto ready` actionability gate and immutable SHA pins

[Plan](../plan.md) · [Tasks](../tasks.md) · [Rounds](../rounds.md) · [Chunk check rubric](../../../../templates/contribution/chunk-check.md)

**Chunk:** C5 · **Class:** complex · **Target repository:** `banodoco/otto` · **`pr_base`:** `main` · **Branch:** `loop/c5-ready-gate`

**Admission:** `ACCEPT` — receipt `chunk_sha256` `2e5434a30638c4187d097a4c3001df2933e80d9d526e76f2b3f453611591a6f3` bound to this page's canonical text with this line removed ([Classification](#classification)); the class, `pr_base` and rows above and below are covered.

One chunk, one page, one pull request: the loop's cost floor. A lane that has nothing to do must cost $0, and Otto's own pinned check must be able to test a commit it has not tagged yet. The six lines below are answered in place; the classification is mechanical, not asserted.

**1. Prior art.** Searched `otto/` and `.github/workflows/`: the nearest mechanisms are `runs.py` (`run prepare` / `run check-start`, which refuse a run whose record mismatches its pinned source), `health.py` and `boards.py` (`ConditionalBoardReader`), `shared_reads.py` (the GH-2 one-fetch layer that already dedupes wakes), and `cli.py new`'s `--pin-commit` / `--pin-tag` flags. Nothing decides, before spending a turn, whether a lane has any actionable work; and `.github/workflows/dev-workspace.yml`'s `check (pinned)` job reads `[otto] tag` and `commit` together, so a commit that is not yet tagged cannot be tested `pinned` — the v0.5.0 bootstrap deadlock for Otto and every consumer. Both halves are new.

**2. Layer home.** Core and workspace CI, per `otto:workstreams/building-on-otto`: the gate is a workspace-neutral, read-nothing decision (`otto/ready.py`) surface as `otto ready`; the pin form is the workspace's own CI contract (`.github/workflows/dev-workspace.yml`). No repository, workspace or operator command is named in core; the workspace supplies its own queue observation. The gate reuses the existing board observation rather than adding a reader.

**3. Lane / project home.** No new lane and no new project. The chunk is the loop's own cost floor ([plan.md](../plan.md), standing task IL-0) and lands as rows under the existing `N` route in [tasks.md](../tasks.md). The pin form serves Otto and every consumer repository, so it belongs to the package's own CI, not to a second template.

**4. Bounded scope.** Target repository `banodoco/otto`, `pr_base` `main`, branch `loop/c5-ready-gate`, one PR. Three rows, no dependency outside itself. Non-goals: no model call or spend in the gate; no new board reader or scheduler; no tag, release or package publication; no move of any consumer pin; no other worktree or running process.

**5. Authority and invariants.** Trusted `main` only; one writer on `otto/ready.py`, `otto/cli.py` and `.github/workflows/dev-workspace.yml`. The gate is read-only over an observation the caller already holds and prints at most one deduped line; it never wakes a lane, opens a PR or widens permission. The pin change only admits a stricter, immutable 40-character commit SHA beside the existing tag form; a tag whose commit does not match still refuses. Owner gates unchanged — no spend, no publication, no release.

**6. Proof and rollback.** Focused proof: `python3 -m unittest tests.test_ready` green; a lane with 0 unblocked cards, 0 new trusted comments and 0 green pull requests prints exactly one deduped blocker line and exits 0 with no turn spent; `check (pinned)` installs Otto from a bare 40-character commit SHA. Rollback is one PR revert — the change is additive and the gate is inert until called. Loop delta: the loop stops paying for idle passes; [rounds.md](../rounds.md) records the round.

## Proposed tasks.md rows

| Task / outcome | Route | Depends on | Scope | Focused proof | Progress |
| --- | --- | --- | --- | --- | --- |
| C5-1 **Actionability gate.** Add the pure, 0-token decision: a lane is actionable only with at least one unblocked card, one new trusted comment or one green pull request; otherwise emit one deduped blocker line and sleep for $0. | N | — | `otto/ready.py`, `tests/test_ready.py` | `python3 -m unittest tests.test_ready` green; an idle lane prints one deduped line and spends no turn; an actionable lane is not gated. | [ ] |
| C5-2 **Immutable SHA pin.** Let `check (pinned)` install Otto from an immutable 40-character commit SHA, so an untagged commit can be checked without loosening the tag-and-commit match. | N | — | `.github/workflows/dev-workspace.yml` | The pinned job installs from a bare commit SHA; a tag whose commit does not match still refuses; `check (source)` is unchanged. | [ ] |
| C5-3 **Chunk record.** Record this chunk: the six rubric lines, its rows, its classification inputs and its ACCEPT receipt. | N | C5-1, C5-2 | `dev/projects/live-improvement-loop/chunks/C5-ready-gate-and-sha-pin.md` | This page classifies as `complex` from the block below and its `chunk_sha256` recomputes; `otto check` stays green in `dev/`. | [ ] |

## Classification

The classifier's inputs, exactly:

```toml
touched_paths = [
  "otto/ready.py",
  "otto/cli.py",
  ".github/workflows/dev-workspace.yml",
  "tests/test_ready.py",
  "dev/projects/live-improvement-loop/chunks/C5-ready-gate-and-sha-pin.md",
]
repos = ["banodoco/otto"]
lanes = ["live-improvement-loop"]
deleted_lines = 0
changes_authority_or_schema = false
```

`classify_chunk` returns `complex`: `otto/ready.py` and `otto/cli.py` match `otto/**`, and `.github/workflows/dev-workspace.yml` matches `.github/workflows/**` — the protected paths that carry the package's mechanism and its own required check. It is a single-repository, single-lane, additive change and it is still `complex`, which is the point of proving the class mechanically instead of arguing it.

The record cannot carry a SHA-256 of itself. The immutable chunk SHA is recorded in the `**Admission:**` line above (`chunk_sha256`), taken over this page's canonical text with the admission line removed — reproduce it with `python3 -c "import sys; from otto.chunks import chunk_sha256; print(chunk_sha256(''.join(l for l in open(sys.argv[1]) if not l.startswith('**Admission:**'))))" dev/projects/live-improvement-loop/chunks/C5-ready-gate-and-sha-pin.md`. Any later material edit invalidates that acceptance. Admission is not activation, integration, publication or deployment authority.

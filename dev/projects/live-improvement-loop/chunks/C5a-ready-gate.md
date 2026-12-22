# Chunk C5a — `otto ready` actionability gate

[Plan](../plan.md) · [Tasks](../tasks.md) · [Rounds](../rounds.md) · [Chunk check rubric](../../../../templates/contribution/chunk-check.md)

**Chunk:** C5a · **Class:** complex · **Target repository:** `banodoco/otto` · **`pr_base`:** `main` · **Branch:** `loop/c5a-ready-gate` · **Depends on:** [C7a](C7a-core-runtime-extract.md)

**Admission:** `ACCEPT` — receipt `chunk_sha256` `84d015c517b46159e3bebf7adb3e5308912765c6bce04ba71c433c64090e9614` bound to this page's canonical text with this line removed ([Classification](#classification)); the class, `pr_base` and rows above and below are covered.

One chunk, one page, one pull request: the loop's cost floor. A lane that has nothing to do must cost $0 — but an unreadable lane must never be mistaken for an idle one. The six lines below are answered in place; the classification is mechanical, not asserted.

**1. Prior art.** Searched `otto/`: the nearest mechanisms are `shared_reads.py` ([GH-2](https://github.com/banodoco/otto/pull/488) — one shared conditional GitHub reader with single-flight reads and deduplicated wakes through `SharedReadCoordinator` and `SharedBoardReceiver`), `boards.py` (`ConditionalBoardReader`, a scoped ETag cache), `health.py`, and `runs.py` (`run prepare` / `run check-start`, which refuse a run whose record mismatches its pinned source). Nothing decides, before spending a turn, whether a lane is *actionable*; and nothing separates an idle lane from one whose read failed or is stale. Both are new.

**2. Layer home.** Core, per `otto:workstreams/building-on-otto`: the gate is a workspace-neutral, read-nothing decision (`otto/ready.py`) surfaced as `otto ready`, consuming the GH-2 shared read the caller already holds and the lane model [C7a](C7a-core-runtime-extract.md) promotes into core. No repository, workspace or operator command is named in core; the workspace supplies its own lane and board observations. The gate adds no reader, no scheduler and no model call.

**3. Lane / project home.** No new lane and no new project. The chunk is the loop's own cost floor ([plan.md](../plan.md), standing task IL-0) and lands as rows under the existing `N` route in [tasks.md](../tasks.md).

**4. Bounded scope.** Target repository `banodoco/otto`, `pr_base` `main`, branch `loop/c5a-ready-gate`, one PR. Two rows, depending only on C7a. Non-goals: no model call or spend; no new board reader or scheduler; no write of any kind; no change to the GH-2 read contract; no tag, release or consumer pin; and no other worktree or running process.

**5. Authority and invariants.** Trusted `main` only; one writer on `otto/ready.py` and `tests/test_ready.py`. The gate is read-only and fail-closed: it MUST return `unknown` — never `sleep` — when a read failed or is stale, so an unreadable lane is escalated, not silently skipped. It deduplicates a blocker by state *transition* (one line per new state, not one per pass) and does not re-wake on an unchanged green pull request. Owner gates unchanged — no spend, no publication, no release.

**6. Proof and rollback.** Focused proof: `python3 -m unittest tests.test_ready` green; a lane with a failed or stale read returns `unknown` and never sleeps; an idle lane prints exactly one deduped blocker line and exits 0 with no turn spent; an unchanged green pull request is not re-woken. Rollback is one PR revert — the change is additive and inert until called. Loop delta: the loop stops paying for idle passes without hiding a broken read; [rounds.md](../rounds.md) records the round.

## Proposed tasks.md rows

| Task / outcome | Route | Depends on | Scope | Focused proof | Progress |
| --- | --- | --- | --- | --- | --- |
| C5a-1 **Actionability gate.** Add the pure, 0-token decision over the GH-2 shared read: actionable only with at least one unblocked card, one new trusted comment or one green pull request; return `unknown` on a failed or stale read; dedupe a blocker by transition and never re-wake an unchanged green PR. | N | C7a | `otto/ready.py`, `tests/test_ready.py` | `python3 -m unittest tests.test_ready` green; a failed/stale read returns `unknown`; an idle lane prints one deduped line and spends no turn; an unchanged green PR is not re-woken. | [ ] |
| C5a-2 **Chunk record.** Record this chunk: the six rubric lines, its rows, its classification inputs and its ACCEPT receipt. | N | C5a-1 | `dev/projects/live-improvement-loop/chunks/C5a-ready-gate.md` | This page classifies as `complex` from the block below and its `chunk_sha256` recomputes; `otto check` stays green in `dev/`. | [ ] |

## Classification

The classifier's inputs, exactly:

```toml
touched_paths = [
  "otto/ready.py",
  "tests/test_ready.py",
  "dev/projects/live-improvement-loop/chunks/C5a-ready-gate.md",
]
repos = ["banodoco/otto"]
lanes = ["live-improvement-loop"]
deleted_lines = 0
changes_authority_or_schema = false
```

`classify_chunk` returns `complex`: `otto/ready.py` matches `otto/**`, the protected path that carries the package's own mechanism. It is a single-repository, single-lane, additive change and it is still `complex`, which is the point of proving the class mechanically instead of arguing it.

The record cannot carry a SHA-256 of itself. The immutable chunk SHA is recorded in the `**Admission:**` line above (`chunk_sha256`), taken over this page's canonical text with the admission line removed — reproduce it with `python3 -c "import sys; from otto.chunks import chunk_sha256; print(chunk_sha256(''.join(l for l in open(sys.argv[1]) if not l.startswith('**Admission:**'))))" dev/projects/live-improvement-loop/chunks/C5a-ready-gate.md`. Any later material edit invalidates that acceptance. Admission is not activation, integration, publication or deployment authority.

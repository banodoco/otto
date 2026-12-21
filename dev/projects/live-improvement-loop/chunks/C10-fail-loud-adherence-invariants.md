# Chunk C10 — fail-loud adherence and prompt-integrity invariants

[Plan](../plan.md) · [Tasks](../tasks.md) · [Rounds](../rounds.md) · [Chunk check rubric](../../../../templates/contribution/chunk-check.md)

**Chunk:** C10 · **Class:** complex · **Target repository:** `banodoco/otto` · **`pr_base`:** `main` · **Branch:** `loop/c10-adherence-invariants` · **Depends on:** [C9](C9-brief-derived-schedules.md)

**Admission:** `ACCEPT` — receipt `chunk_sha256` `90303a19f90c2c7e28317b1821f01a314134a503fa4b5f2e03c30e8c6c94adc7` bound to this page's canonical text with this line removed ([Classification](#classification)); the class, `pr_base` and rows above and below are covered.

One chunk, one page, one pull request: a tick that never happened may no longer read as healthy. Every scheduled tick leaves a durable record — even the ones that refuse or skip — and a lane that keeps exiting zero while producing nothing is called out in the open. The six lines below are answered in place; the classification is mechanical, not asserted.

**1. Prior art.** Searched `otto/` and `otto/runtime/`: `otto/runtime/supervisor.py` already publishes `lane-status.json` mid-tick and on completion, and each lane row already carries `exitCode`, `turns`, `cost.total`, `lastRunAt`, `wokenAt`, `state`, `admission`, `breaker` and `alert` — but a pass that is *deferred* by a cap or *refused* by the writer lock leaves no per-tick record at all, so a silent gap reads exactly like a healthy quiet lane. `otto/dispatch_holders.py::count_served_slots`, `elapsed_opportunities` and `LimitedStreak` count served slots and repeated failures; `otto/runtime/brief.py::render_brief` produces the deterministic layered prompt; `otto/runtime/routing.py::normalize_routing` resolves a route's `model_id` and carries a `sha256`; `otto/runtime/launch.py::assert_no_credentials` already guards prompt bytes; `otto/health.py` reads dispatcher health. What is missing is a durable per-tick **adherence record** keyed by `(lane, window)` that also carries prompt integrity and an artifact-age bound. All three are new.

**2. Layer home.** Core, per `otto:workstreams/building-on-otto`: the record and its invariants are workspace-neutral, read-nothing mechanisms (`otto/adherence.py`) surfaced as `otto adherence` and called once from the existing supervisor pass. No repository, workspace, operator path, model or account is named in core; the workspace supplies its own lane windows and its own artifact source, and the operator supplies nothing. The writer consumes the routing table, the rendered brief and the lane window the caller already holds, and it names no second scheduler, no second reader and no model call.

**3. Lane / project home.** No new lane and no new project. The chunk is the loop's own evidence floor ([plan.md](../plan.md), standing task IL-0) and lands as rows under the existing `N` route in [tasks.md](../tasks.md). Its consumers already own their parts: [fleet qualification](../../fleet-qualification/plan.md) and [cost accounting](../../cost-accounting/plan.md) read the same records through the published shape.

**4. Bounded scope.** Target repository `banodoco/otto`, `pr_base` `main`, branch `loop/c10-adherence-invariants`, one PR. Two rows, depending on C9. Non-goals: no new scheduler (C9 owns the windows), no new model call or spend, no change to `lane-status.json`'s existing keys, no board write and no GitHub write; no release, tag or consumer pin; and no other worktree or running process.

**5. Authority and invariants.** Trusted `main` only; one writer on `otto/adherence.py`, `otto/runtime/supervisor.py`, `otto/cli.py` and `tests/test_adherence.py`. The record is append-only and fail-loud on four invariants: (a) **every scheduled window writes exactly one record** — a refusal and a lock skip each write their own — so a missing record, a `(lane, window)` gap or a duplicate all read `RED`, never a silent pass; (b) the record carries the resolved `model_id`, the `prompt_sha256` and `prompt_bytes` of the exact prompt sent, and the **required layer markers** from `render_brief` — a mismatch fails the tick rather than warning; (c) the **age of the last real artifact** (a commit, a pull request or a comment) is tracked per lane, so a lane that exits `0` for `N` consecutive windows without advancing one reads `RED`; (d) an unreadable window, prompt or artifact source is `unknown`, never `green`. Owner gates unchanged — no spend, no publication, no release, no tag.

**6. Proof and rollback.** Focused proof: `python3 -m unittest tests.test_adherence` green; an early-refusal tick and a lock-skipped tick each still write their record; a missing, duplicated or gapped `(lane, window)` reads `RED`; a prompt edited by one byte changes `prompt_sha256` and fails the tick, and a missing layer marker fails it; a lane with `exit 0` and no new artifact for `N` windows reads `RED`; an unreadable source reads `unknown`. Rollback is one PR revert — the change is additive and inert until the supervisor calls the writer. Loop delta: a tick can no longer vanish and a busy-but-unproductive lane can no longer hide behind `exit 0`; [rounds.md](../rounds.md) records the round.

## Proposed tasks.md rows

| Task / outcome | Route | Depends on | Scope | Focused proof | Progress |
| --- | --- | --- | --- | --- | --- |
| C10-1 **Durable per-tick adherence record.** Write exactly one record per scheduled `(lane, window)` — including an early refusal and a lock skip — and read `RED` on a missing record, a gap or a duplicate; carry the resolved `model_id`, `prompt_sha256`, `prompt_bytes` and the required layer markers, failing on any mismatch. | N | C9 | `otto/adherence.py`, `otto/runtime/supervisor.py`, `tests/test_adherence.py` | `python3 -m unittest tests.test_adherence` green; a refused and a lock-skipped tick each write their record; a missing, duplicated or gapped `(lane, window)` reads `RED`; a one-byte prompt edit or a missing layer marker fails the tick. | [ ] |
| C10-2 **Artifact-age invariant and chunk record.** Track the age of the last real artifact (commit, pull request or comment) per lane so a busy-but-unproductive `exit 0` lane reads `RED` after `N` windows, surface `otto adherence`, and record this chunk: the six rubric lines, its rows, its classification inputs and its ACCEPT receipt. | N | C10-1 | `otto/adherence.py`, `otto/cli.py`, `dev/projects/live-improvement-loop/chunks/C10-fail-loud-adherence-invariants.md` | `otto adherence` prints each lane's window, prompt digests and artifact age; an `exit 0` lane with no new artifact for `N` windows reads `RED`; this page classifies as `complex` and its `chunk_sha256` recomputes; `otto check` stays green in `dev/`. | [ ] |

## Record

C10 was admitted by [#566](https://github.com/banodoco/otto/pull/566) (`c3ac03b`) on 19 December 2026 as the chunk card alone, and executed afterwards as one pull request covering both rows — on this repository (`banodoco/otto`) and this lane (`live-improvement-loop`), so "one chunk, one page, one pull request" reads here as one pull request for the whole chunk rather than one per row. The rows above landed as:

| Row | Pull request | Merge | What it proved |
| --- | --- | --- | --- |
| C10-1 | [#612](https://github.com/banodoco/otto/pull/612) | `a742663` | Every scheduled `(lane, window)` writes exactly one record — an early refusal, a deferral and a lock skip each write their own — so a missing record, a gap or a duplicate reads `RED`; the record carries the resolved `model_id`, `prompt_sha256`, `prompt_bytes` and the required layer markers, and any mismatch fails the tick rather than warning. |
| C10-2 | [#612](https://github.com/banodoco/otto/pull/612) | `a742663` | A lane that keeps exiting zero with no new artifact for `N` windows reads `RED`, while an unreadable record reads `UNKNOWN`; `otto adherence` prints each lane's window, prompt digests and artifact age and exits `0` only on `GREEN`; the chunk record itself is this page. |

Both rows landed in one pull request after admission, and neither moves a pin, tag, package or consumer. This is a record edit, so the `**Admission:**` line above is re-taken over the page's current body; reproduce the receipt with the command at the foot of this page. Admission is still not activation, integration, publication or deployment authority.

## Classification

The classifier's inputs, exactly:

```toml
touched_paths = [
  "otto/adherence.py",
  "otto/runtime/supervisor.py",
  "otto/cli.py",
  "tests/test_adherence.py",
  "dev/projects/live-improvement-loop/chunks/C10-fail-loud-adherence-invariants.md",
]
repos = ["banodoco/otto"]
lanes = ["live-improvement-loop"]
deleted_lines = 0
changes_authority_or_schema = false
```

`classify_chunk` returns `complex`: `otto/adherence.py`, `otto/runtime/supervisor.py` and `otto/cli.py` all match `otto/**`, the protected path that carries the package's mechanism and its command surface. It is a single-repository, single-lane, additive change and it is still `complex`, which is the point of proving the class mechanically instead of arguing it.

The record cannot carry a SHA-256 of itself. The immutable chunk SHA is recorded in the `**Admission:**` line above (`chunk_sha256`), taken over this page's canonical text with the admission line removed — reproduce it with `python3 -c "import sys; from otto.chunks import chunk_sha256; print(chunk_sha256(''.join(l for l in open(sys.argv[1]) if not l.startswith('**Admission:**'))))" dev/projects/live-improvement-loop/chunks/C10-fail-loud-adherence-invariants.md`. Any later material edit invalidates that acceptance. Admission is not activation, integration, publication or deployment authority.

# Chunk C9 — brief-derived wake schedules

[Plan](../plan.md) · [Tasks](../tasks.md) · [Rounds](../rounds.md) · [Chunk check rubric](../../../../templates/contribution/chunk-check.md)

**Chunk:** C9 · **Class:** complex · **Target repository:** `banodoco/otto` · **`pr_base`:** `main` · **Branch:** `loop/c9-brief-schedules` · **Depends on:** [C6](C6-ephemeral-wake-role.md), [C8](C8-default-aws-host-profile.md)

**Admission:** `ACCEPT` — receipt `chunk_sha256` `93e3bc75fd2482f39b7cbf8594e59c815359c30d75baeaaa50f0e1997b96fbf5` bound to this page's canonical text with this line removed ([Classification](#classification)); the class, `pr_base` and rows above and below are covered.

One chunk, one page, one pull request: the wake table stops being a list somebody remembers to edit. A lane whose brief reads `State: running` is scheduled, a lane that is done is not, and a lane that must not be woken says so in one declared word. The six lines below are answered in place; the classification is mechanical, not asserted.

**1. Prior art.** Searched `otto/`, `otto/hosts/` and `otto/runtime/`: the cadence authority is already landed and already exactly one — `otto/hosts/schedule.py::plan_schedule` selects exactly one declared row for an exact `(role, run, binding_id, generation, session)` binding from a caller-supplied `{"slots": [...]}` table and refuses any inferred cadence, timezone or fallback row, while `otto/dispatch_ports.py::read_command_schedule(registry, manifest, invocation, snapshot, window)` reads that same table once through a registered reader (`CommandSchedule`, `HB3SchedulePort`) and authors no schedule of its own. The gap is the table's *provenance*: every deployment hand-maintains it, so a lane whose brief flips to `State: running` is silently unscheduled until a human edits the list, and a retired lane keeps waking until a human removes it. `otto/runtime/context.py::resolve_check_in_policy` already reads the `[orchestration] check_in` cadence ([C8](C8-default-aws-host-profile.md)) and `otto/runtime/lanes.py` with `supervisor.py` already runs one pass over the configured lanes. Nothing derives the table from the briefs themselves; that derivation is new.

**2. Layer home.** Core, per `otto:workstreams/building-on-otto`: the derivation is a workspace-neutral, read-only projection (`otto/runtime/schedules.py`) surfaced as `otto schedules`. No repository, workspace, operator path or account is named in core; the workspace supplies its own brief source and the operator supplies nothing. The projection emits HB-3's existing input shape, so `plan_schedule` stays the single cadence authority and this chunk adds no second matcher, no scheduler, no host installer and no model call. `otto/hosts/schedule.py` is imported read-only and unmodified.

**3. Lane / project home.** No new lane and no new project. The chunk is the loop's own scheduler feed ([plan.md](../plan.md), standing task IL-0) and lands as rows under the existing `N` route in [tasks.md](../tasks.md). Its consumers already own their parts: [managed worker startup](../../managed-worker-startup/plan.md) and [task dispatch and flow](../../task-dispatch-and-flow/plan.md) consume the derived table through HB-3's unchanged port.

**4. Bounded scope.** Target repository `banodoco/otto`, `pr_base` `main`, branch `loop/c9-brief-schedules`, one PR. Two rows, depending on C6 and C8. Non-goals: no change to `plan_schedule`, to HB-3's `SchedulePlan` or to any host installer; no new cron or systemd writer; no inferred cadence or fallback row; no model call or spend; no release, tag or consumer pin; and no other worktree or running process.

**5. Authority and invariants.** Trusted `main` only; one writer on `otto/runtime/schedules.py`, `otto/cli.py` and `tests/test_brief_schedules.py`. The projection is read-only and fail-closed on four invariants: (a) a lane is scheduled **iff** its brief reads `State: running` — any other state, an unreadable brief or an ambiguous state schedules nothing rather than guessing; (b) `schedule: none` is the only opt-out and is honoured verbatim, so a running lane may stand itself down in one declared word; (c) a brief with no `check_in` resolves the `[orchestration] check_in` default and never zero or an invented cadence; (d) the derivation is a pure function of the brief bytes, so two reads of one tree produce one table. Owner gates unchanged — no spend, no publication, no release, no tag.

**6. Proof and rollback.** Focused proof: `python3 -m unittest tests.test_brief_schedules` green; a brief flipping to `State: running` appears in the derived table with no hand edit and one flipping away disappears; a `schedule: none` brief is absent while its lane still runs; an unreadable or ambiguous brief yields an empty table, never a guessed cadence; the derived table feeds `plan_schedule` unchanged. Rollback is one PR revert — the change is additive and inert until the verb is called. Loop delta: a running lane can no longer go silently unscheduled and a retired lane can no longer keep waking; [rounds.md](../rounds.md) records the round.

## Proposed tasks.md rows

| Task / outcome | Route | Depends on | Scope | Focused proof | Progress |
| --- | --- | --- | --- | --- | --- |
| C9-1 **Derive the slot table from the briefs.** Add the pure projection that reads every lane brief, keeps exactly the `State: running` lanes, honours an explicit `schedule: none` opt-out and emits HB-3's existing slot-table shape, with no inferred cadence. | N | C6, C8 | `otto/runtime/schedules.py`, `tests/test_brief_schedules.py` | `python3 -m unittest tests.test_brief_schedules` green; a running lane is scheduled with no hand edit; `schedule: none` is omitted; an unreadable or ambiguous brief yields an empty table. | [ ] |
| C9-2 **`otto schedules` verb and chunk record.** Surface the derived table as `otto schedules`, feed HB-3 unchanged, and record this chunk: the six rubric lines, its rows, its classification inputs and its ACCEPT receipt. | N | C9-1 | `otto/cli.py`, `dev/projects/live-improvement-loop/chunks/C9-brief-derived-schedules.md` | `otto schedules` prints the derived table and passes it to `plan_schedule` with no change to HB-3; this page classifies as `complex` and its `chunk_sha256` recomputes; `otto check` stays green in `dev/`. | [ ] |

## Record

C9 was admitted by [#566](https://github.com/banodoco/otto/pull/566) (`c3ac03b`) on 19 December 2026 as the chunk card alone, and executed afterwards as one pull request per row — both on this repository (`banodoco/otto`) and this lane (`live-improvement-loop`), so "one chunk, one page, one pull request" reads here as one pull request per row rather than one for the whole chunk. The rows above landed as:

| Row | Pull request | Merge | What it proved |
| --- | --- | --- | --- |
| C9-1 | [#572](https://github.com/banodoco/otto/pull/572) | `9cab24f` | The projection reads every lane brief, keeps exactly the `State: running` lanes, honours an explicit `schedule: none` opt-out and emits HB-3's existing slot-table shape, with no inferred cadence. |
| C9-2 | [#578](https://github.com/banodoco/otto/pull/578) | `98b4a16` | `otto schedules` prints the derived table and passes it to `plan_schedule` with no change to HB-3; the chunk record itself is this page. |

This is a record edit, so the `**Admission:**` line above is re-taken over the page's current body; reproduce the receipt with the command at the foot of this page. Both rows landed after admission and neither moves a pin, tag, package or consumer; admission is still not activation, integration, publication or deployment authority.

## Classification

The classifier's inputs, exactly:

```toml
touched_paths = [
  "otto/runtime/schedules.py",
  "otto/cli.py",
  "tests/test_brief_schedules.py",
  "dev/projects/live-improvement-loop/chunks/C9-brief-derived-schedules.md",
]
repos = ["banodoco/otto"]
lanes = ["live-improvement-loop"]
deleted_lines = 0
changes_authority_or_schema = false
```

`classify_chunk` returns `complex`: `otto/runtime/schedules.py` and `otto/cli.py` match `otto/**`, the protected paths that carry the package's mechanism and its command surface. It is a single-repository, single-lane, additive change and it is still `complex`, which is the point of proving the class mechanically instead of arguing it.

The record cannot carry a SHA-256 of itself. The immutable chunk SHA is recorded in the `**Admission:**` line above (`chunk_sha256`), taken over this page's canonical text with the admission line removed — reproduce it with `python3 -c "import sys; from otto.chunks import chunk_sha256; print(chunk_sha256(''.join(l for l in open(sys.argv[1]) if not l.startswith('**Admission:**'))))" dev/projects/live-improvement-loop/chunks/C9-brief-derived-schedules.md`. Any later material edit invalidates that acceptance. Admission is not activation, integration, publication or deployment authority.

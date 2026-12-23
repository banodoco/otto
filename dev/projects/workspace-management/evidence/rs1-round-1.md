# RS1 round 1 — Workspace management

**Verdict: HOLD.** One finding blocks. Finding 1: the `otto.time.v1` document leaves out the read parameters that give it meaning. The stale threshold is not emitted, and neither are the record kinds that were read. As a result the format cannot fully answer the plan's **Who can act?** question, which requires "the date and rule that triggered it". A consumer also cannot tell a kind that was left out of the read from a kind that was read and found empty. The core of the producer is sound. It reuses `read_milestones`/`assess_milestones` for readiness, prerequisite resolution and cycle refusal. An unknown due date can never become overdue. A missing progress date reads as unknown, not stale. Instants are refused rather than truncated. Findings 2–5 are nonblocking.

## Review identity and scope

| Item | Exact review boundary |
| --- | --- |
| Reviewer | boards-and-hosts-RS1-wm; independent of WM-1's author |
| Review | RS1, round 1 of the maximum 1 (`dev/projects/workspace-management/inputs.md` "Review rounds"; `tasks.md:16`) |
| Repository | banodoco/otto |
| Base | 17ef7d4d (as assigned; not independently verified, because no `git` was run) |
| Reviewed change | commit 8862b665 (PR #813). Files: `otto/time_snapshot.py`, `docs/time-snapshots.md`, `tests/test_time_snapshot.py`, `dev/projects/workspace-management/{plan.md,tasks.md,inputs.md}`, `dev/strategy.md`, `dev/README.md`, `dev/projects/README.md`, `dev/releases/README.md`, `dev/gaps/no-view-across-workspaces.md` |
| Authority | The user's RS1 assignment and the pack's RS1 row (`tasks.md:16`). The pack does **not** place this project on the boards-and-hosts lane or in the dispatch-mechanism release. `plan.md:5` says "No lane declared", and `dev/releases/README.md:107` says "The project remains outside any release". I found no lane brief or ruling naming this review. |

The question is whether WM-1's producer, its exchange format and its worked example form a sound first contract that WM-9 and WM-10 can exercise. That means answering the four questions in `plan.md:28-31` without a second date or readiness engine and without false overdue or stalled flags. This review does not cover the consumer (WM-9), Hub (WM-10), WM-2..WM-8, packaging, release, installation or adoption.

## Evidence and method

I read every boundary file above in the working tree. I also read the reused interfaces in full or at the relevant symbols:
- `otto/milestones.py`: `MilestoneTable`, `_resolve_prerequisite`, `_check_cycles`, `read_milestones`, `assess_milestones`
- `otto/records.py`: `Record`, `RecordBatch`, `load_records`
- `otto/markdown.py`: `headings`, `read_text`
- `otto/ids.py`: `SourceLocation`, `RecordRef`, `LocatedError`; plus `otto/outcomes.py:59` (`Refused(ValueError)`)
- `otto/views.py`: `chronological_key`
- `otto/tables.py`: `LocatedRow`
- `guidance/workstreams/milestones.md`
- `tests/test_milestones.py` (test names only)
- `.github/workflows/dev-workspace.yml` (steps only)

I worked out the trace in §Traceability by hand from the code. No command, test, build, workflow or `git` operation was run. The passing suite result recorded in `inputs.md` ("Candidate evidence") is **unverified** by this review. I could not confirm that the working tree matches commit 8862b665 byte for byte.

## Contract judgment

### The four first-version questions

- **When?** Each item carries `kind`, taken from the Type column (`time_snapshot.py:75-76`; `TYPES` at `:25`), so target, deadline, review and window are distinguished.
  - A past due date produces a different alert for each kind (`:112-120`): "past target", "review due", "window ended" or "overdue".
  - Undated rows have `due: null` (`:74`). Records without a table go to `undated_records` (`:187`).
  - Undated rows stay in the same `items` list, so "show undated work separately" relies on the consumer filtering on `due`. That is acceptable.
- **What changed?** `state` (the authored word), `evidence` and `status` (readiness from `assess_milestones`, `:77`) sit side by side.
  - An active row with an unfinished prerequisite reads `status: "waiting"` (`milestones.py` `assess_milestones`).
  - `done` and `cancelled` stay distinct in `status`. Both map to `coverage: "closed"` (`:108-109`).
- **Who can act?** `holder`, `next_actor`, `action` and `review` are present (`:78`, `:88-90`). Placeholder words are blanked (`:72`). A missing progress date gives "progress unknown" and `coverage: "unknown"` (`:163-165`).
  - **The rule behind "stalled" is not in the document** (Finding 1).
- **Where did this come from?** `workspace` and `revision` are top level (`:186`). `source` is `path#Lline` (`:79`), where the path is workspace-relative (`ids.py:15`). The owner is embedded in `id` (`MilestoneIdentity.__str__`, `"{owner} {table}:{key}"`).
  - A project and a campaign with the same key get distinct ids (exercised at `tests/test_time_snapshot.py:47-66`).
  - There is no separate `owner` field (Finding 2).

### No second engine

- Readiness, prerequisite resolution, duplicate-row refusal and cycle refusal all come from `read_milestones`/`assess_milestones` (`time_snapshot.py:58`, `:178`).
- The producer declares its own `MilestoneTable` per kind (`:55-57`) with `unset="TBD"` and a state map `STATES` (`:22-23`). That map is a declaration, not a new engine.
- Two places do re-derive logic in parallel. Neither changes results today (Finding 3):
  - the due/overdue test is a lexical ISO string comparison (`:112-124`);
  - the closed-record filter matches literal status words (`:207-208`).
- **A Period can never become a due date.** `period_bounds` only validates (`:39-44`, `:91-93`) and feeds the "needs date" suppression (`:127-129`). It never writes `due`.
- **A window's bounds are never treated as due dates.** A past window end produces "window ended", not "overdue" (`:117-118`), and `start`/`due` must be paired (`:96-97`).

### False overdue and false stalled flags

- **Missing or `TBD` due date.** `chronological_key` returns the unset key (`views.py:988-989`), and the producer emits `due=None` unless `due_key[0] == 0` (`time_snapshot.py:74`). Every overdue branch requires a truthy `due` (`:112`). A blank Due cell is refused, because `allow_empty_due` defaults to False and is not overridden (`milestones.py` `MilestoneTable`). That fails closed instead of reading as undated. **No path to a false overdue was found.**
- **Stale age** is `(today - day(progress)).days >= stale_days` (`:166`), where `today = day(as_of)` (`:177`). That is calendar days against the supplied `as_of`. There is no clock lookup in the module (grep: no `now(`/`today()`). The check is gated on `state == "active" and kind != "practice"` (`:161`). Progress dated after `as_of` is refused (`:98-99`).
- **At-risk prerequisites.** A dependent whose prerequisite is blocked, cancelled, late, or undated or due on or after the needed day gets "prerequisite at risk" (`:133-142`). That alert sits beside a future due date without "overdue" (exercised at `tests/test_time_snapshot.py:61-66`).
- Edge cases where a flag is absent or questionable are covered in Finding 4.

### Identity and duplicate ownership

- A bare key resolves only within the same owner's table (`milestones.py` `_resolve_prerequisite`, same-owner branch).
- An `owner-id:key` reference is refused when several read owners share the owner id (the `ambiguous_bare` path).
- `kind:owner-id:key` (the doc's `project:sample:rough`) binds through the typed branch.
- These cases are covered by `tests/test_milestones.py:174-225` and `:372-394`. The producer tests cover only the typed cross-kind reference (`tests/test_time_snapshot.py:51-52`).
- One document cannot hold two owners: the producer refuses it (`time_snapshot.py:52-54`; test `:97-101`).
- `read_milestones` refuses duplicate identities, and `build_snapshot` refuses colliding item ids (`:180-182`). I found no way for two rows to merge into one or for one row to appear twice within a snapshot.
- Deduplicating across snapshots by `(workspace, id)` is documented (`docs/time-snapshots.md:40`) but belongs to the consumer (WM-10).

### Missing, empty, stale and incompatible sources

- Through the CLI, an unreadable owner document raises `OSError` (`markdown.read_text`). Malformed rows raise `LocatedError`, which is a `ValueError` (`outcomes.py:59`). Both end in `parser.error` (`:212-213`), so no document is printed.
- A failed read therefore cannot be mistaken for an empty snapshot.
- `undated_records` really is the set of selected-kind, non-closed records minus the owners that have rows (`:185-187`, `:207-208`).
- `schema`, `revision` and `as_of` let a consumer detect an incompatible or stale input.
- The document does not record which kinds were read, and the library default `records=()` empties the inventory silently (Findings 1 and 4).

### Determinism and side effects

- `build_snapshot` performs no writes, makes no clock calls and opens no network. The only I/O on the CLI path is `read_text` in `read_timed_outcomes`/`read_milestones`, plus `load_workspace`, which may import trusted local adapters, as the module docstring (`:3-4`) states.
- Output order is deterministic:
  - assessments use a stable sort by `due_key` (`milestones.py` `assess_milestones`);
  - `goals` and `undated_records` are sorted (`:80`, `:187`);
  - JSON uses `sort_keys=True` (`:211`).
- Unchanged inputs and repeatable output are asserted at `tests/test_time_snapshot.py:54-57`.
- `day()` round-trips through `isoformat()` (`:31-33`), so compact or week forms and instants are refused. It is applied to `as_of` (`:177`), to Due (`:83-84`, which refuses a zoned instant that `chronological_key` would otherwise accept), and to Start, Review, Progress and Completed (`:85-87`).

### Traceability

I traced row `rough` (`docs/time-snapshots.md:14`), assuming it is pasted into the document of owner `project:sample` (the owner the doc implies at `:27`), with `--as-of 2027-01-07` (`:22`). The producer would emit:

- `id: "project:sample milestones:rough"`
- `kind: "target"`, `state: "active"`, `status: "ready"`
- `due: "2027-01-08"`, `start: null`, `review: "2027-01-07"`, `progress: "2027-01-04"`, `completed: null`, `period: "2027-01"`
- `holder: "Studio"`, `next_actor: "Editor"`, `action: "Compare takes"`, `evidence: "tasks.md"`
- `goals: []`, `prerequisites: []`
- `source: "<workspace-relative path>#L<row line>"`
- `alerts: ["review due", "stalled"]` (from `:123-124` and `:166-167`), `coverage: "covered"`

Row `show` gets `prerequisites: ["project:sample milestones:rough"]`, `status: "waiting"`, `alerts: []` and `coverage: "waiting"`.

This matches the prose at `docs/time-snapshots.md:25`. The source line format is confirmed by `tests/test_time_snapshot.py:60` (`project/cut.md#L7`).

One promised field is never filled through the documented path. `goals` is listed as an item field (`docs/time-snapshots.md:40`), but `main` never passes `goals` (`:209-210`), so CLI output always has `goals: []`.

### Generated-folder CI refresh

**This is a missing source.** No written proposal for a `dev/` generated-folder CI refresh exists in the reviewed boundary:
- `dev/projects/workspace-management/` contains only `plan.md`, `tasks.md` and `inputs.md`;
- a boundary grep for `views generate`, `dev-workspace`, `workflow` and `refresh` found only the generic instructions at `dev/strategy.md:91`, `dev/README.md:100,106` and `dev/projects/README.md:98`.

`.github/workflows/dev-workspace.yml:44-46` runs `otto skills build` and `otto check`. It runs neither `views generate` nor `otto.time_snapshot`. I make no fit judgment for a proposal I could not read.

## Finding 1. The v1 document leaves out the read parameters that give it meaning

**Classification: blocking contract gap.**

**Evidence and impact.**
- `build_snapshot` returns only `schema`, `workspace`, `revision`, `as_of`, `items` and `undated_records` (`otto/time_snapshot.py:186-187`).
- The stale threshold `stale_days` drives "stalled" (`:166-167`) and can be changed with `--stale-days` (`:200`; `docs/time-snapshots.md:34`), but it is never emitted. Alerts are bare strings (`:114-167`).
- The selected kinds (`--kind`, `:202-207`) decide which records are read and which appear in `undated_records`. They are not emitted either.
- `plan.md:30` requires stale progress to surface "with the date and rule that triggered it".
- `plan.md:51` requires missing inputs to be reported separately from an empty read.
- `docs/time-snapshots.md:40` itself says an empty source "only says that no timed outcomes were supplied for the requested scope", yet the requested scope is not in the document.

The impact on consumers:
- A Hub (WM-10) combining snapshots cannot state the rule behind "stalled".
- It cannot tell a workspace running `--stale-days 30` from one running the default.
- It cannot tell "campaigns not read" from "campaigns read and empty".

Fixing this after WM-9/WM-10 pin v1 would mean a format change.

**Outcome.** Add the read parameters to the v1 document. At minimum, emit the stale threshold and the selected owner kinds (or an explicit scope argument for library callers). Document both under "Exchange contract". Keep all other behaviour unchanged.
**Route.** S, as a bounded amendment to WM-1 before the WM-9 and WM-10 GO.
**Scope.** `otto/time_snapshot.py` (`build_snapshot`, `main`), `docs/time-snapshots.md` §Exchange contract, `tests/test_time_snapshot.py`.
**Depends on.** WM-1.
**Focused proof.**
- The same fixture at `stale_days=3` and `stale_days=4` yields documents that differ in the emitted threshold, with "stalled" present and then absent (extending `tests/test_time_snapshot.py:91-92`).
- A workspace with no campaign tables, read with kind `project` and then with `project` and `campaign`, yields documents that differ in the emitted scope.
- The existing tests still pass.

**Blocks or not.** **Blocks RS1 acceptance.** RS1 allows only one round, so the manager can check the amendment against the focused proof without another RS1 round.

## Finding 2. The worked example has no payload, and item field meanings are not stated

**Classification: nonblocking documentation clarification.**

**Evidence and impact.**
- RS1's scope is "the producer and example payloads" (`tasks.md:16`). `docs/time-snapshots.md` gives only a prose summary of the output (`:25`) and a field list (`:40`). There is no literal payload; I reconstructed one in §Traceability.
- The item field `kind` is the milestone Type (`time_snapshot.py:75-76`). Elsewhere, `--kind` (`:198`) and `RecordRef.kind` mean the record kind.
- The owner appears only inside the `id` string (`MilestoneIdentity.__str__`).
- The alert vocabulary (thirteen strings, `:114-167`) and the coverage vocabulary (`closed`/`waiting`/`unknown`/`uncovered`/`covered`, `:109-168`) are not documented. For example, the doc's own `rough` row comes out `coverage: "covered"` while carrying "stalled".

Consumers would have to reverse-engineer these from the code.

**Outcome.** Add the two-row example's literal JSON. List the alert and coverage words, and the `id` format, as part of v1. Either rename `kind` to something like `type`, or document that it is not the record kind; consider a separate `owner` field.
**Route.** N.
**Scope.** `docs/time-snapshots.md`, plus an optional payload assertion in tests.
**Depends on.** Best landed together with Finding 1.
**Focused proof.** A test that builds the doc example and compares it to the documented JSON.
**Blocks or not.** Does not block.

## Finding 3. Two parallel re-derivations beside the reused assessment

**Classification: nonblocking divergence risk.**

**Evidence and impact.**
- **Due and overdue.** These are computed by lexical comparison (`time_snapshot.py:112-124`) rather than from `MilestoneAssessment.due` and `.overdue`.
  - The results match only because `day()` forces both values to `YYYY-MM-DD` (`:83-84`, `:177`).
  - `milestones.py` states "No second lexical ordering exists here" (module docstring), and `guidance/workstreams/milestones.md` step 4 says lexical order can never invert due or overdue.
  - `docs/time-snapshots.md:42` claims "the same … assessment as the standard reader".
- **Closed records.** The undated inventory excludes records by the literal words `"done"`/`"cancelled"` (`:207-208`), not by the declared lifecycle categories exposed on `RecordBatch.categories` (`records.py:70`). A workspace whose closed word is something else would list closed records as unrepresented. Whether Otto's dev project kind declares categories is **unverified**.

**Outcome.** Derive the date alerts from `assessment.due`/`assessment.overdue`, or add a test pinning the equivalence. Use declared categories for the closed-record filter when they are present.
**Route.** N.
**Scope.** `otto/time_snapshot.py`, `tests/test_time_snapshot.py`.
**Depends on.** WM-1.
**Focused proof.** A record whose closed status word maps to `done` through a declared category is absent from `undated_records`.
**Blocks or not.** Does not block.

## Finding 4. Attention and inventory edge cases

**Classification: nonblocking clarification.**

**Evidence and impact.**
- An active item with no holder or no route returns `uncovered` at `time_snapshot.py:155-160`, before the progress check (`:161-167`). Neither "stalled" nor "progress unknown" is reported. This under-reports; it is not a false flag.
- An active item waiting on an unfinished prerequisite with no Review date gets "no recheck" (`:151-152`) and then falls through to the stale check (`:161-167`). It can therefore be called "stalled" while the same snapshot reports it as `status: "waiting"` (`plan.md:29`).
- `build_snapshot(records=())` defaults to an empty inventory (`:171`, `:187`), so a library caller who omits `records` gets `undated_records: []`, which looks like full coverage.
- CLI output never fills `goals` (`:209-210`).

**Outcome.** Record the intended behaviour for the first two cases and adjust if needed. Make `records` required, or document what omitting it means. Document that `goals` is filled only through the library.
**Route.** N.
**Scope.** `otto/time_snapshot.py`, `docs/time-snapshots.md`, tests.
**Depends on.** WM-1.
**Focused proof.**
- An unheld active row with old progress shows the agreed alert.
- A waiting active row with no Review shows the agreed alert set.
- Calling `build_snapshot` without `records` either refuses or is documented.

**Blocks or not.** Does not block.

## Finding 5. The CI refresh proposal and the lane placement are not in the boundary

**Classification: nonblocking missing source.**

**Evidence and impact.**
- No written proposal for the `dev/` generated-folder CI refresh exists in the boundary files (see §Generated-folder CI refresh). `.github/workflows/dev-workspace.yml:44-46` does no view generation.
- The assignment places this review on the boards-and-hosts lane of dispatch-mechanism. The pack says "No lane declared" (`plan.md:5`) and "outside any release" (`dev/releases/README.md:107`), and `inputs.md` ("Run start") records no release placement.

Neither gap is a defect in the contract. Neither can be judged here.

**Outcome.** The lane manager either supplies the CI refresh proposal for separate review or records that it does not exist, and reconciles the project's lane and release placement in the pack.
**Route.** Lane manager.
**Scope.** Pack and lane records only.
**Depends on.** None.
**Focused proof.** A cited proposal file, or a pack entry stating its absence, plus a consistent lane field.
**Blocks or not.** Does not block.

## Remaining implementation and adoption proof

These are follow-on boundaries, not new findings:
- **WM-9** must show a source change to a project's next check refreshing the consumer result, with no duplicated tasks or inferred dates.
- **WM-10** must combine fixtures with the same local key across workspaces. It must tell empty, missing, stale and incompatible inputs apart, using the parameters Finding 1 adds, and must make no dispatch or write.
- `plan.md:57` asks for a two-workspace same-key fixture and a missing-source case. The producer tests do not cover them; the two-workspace case belongs to WM-10.
- WM-2..WM-8, packaging, release, installation and real cross-workspace proof (`dev/gaps/no-view-across-workspaces.md:25-28`) are separate claims.

Signed: boards-and-hosts-RS1-wm

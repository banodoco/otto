# RD-7 — transfer receipt for Otto dev

**Status: PARTIAL.** The reviewed adoption delta was applied to Otto dev with the released `v0.4.0`, and preservation, a second-run no-op, the refusal controls and a tested rollback were proved. The two operations the review did not cover, retiring the local adapter `dev/delivery.py` and retiring the Astrid bootstrap, were **not applied**; the owner carried them to the software development template's SW-8 and SW-7 (see [Owner disposition](#owner-disposition)), which closes Gate C row 6. Gate C rows 1, 2, 3, 5 and 6 are closed. Row 4 stays open: `delivery-ready` still refuses on this branch, because the guard reads `main` and this branch's `[delivery]` block and Run start are not on `main` yet ([Supported handoff](#supported-handoff)). Row 7 (landing) stays with the lead. This is a worker receipt on a pushed branch, not a merge. The delivery manager records the card.

Authority: [GO RD-7](https://github.com/banodoco/otto/issues/61#issuecomment-7459234997) and the [ruling on the route](https://github.com/banodoco/otto/issues/61#issuecomment-7460964184), which accepted the delivery manager's [package preflight](https://github.com/banodoco/otto/issues/61#issuecomment-7460516960). Date: 6 December 2026.

## Identities

| Identity | Observed |
| --- | --- |
| Base `main` (`git ls-remote`, before and after) | `8a078356c56b0dd61077ad31b89205b6343884be`, tree `7b2f4f3287239e1853c4e127fbb5675d4b6d442e`; unchanged during the run |
| Tag `v0.4.0` | annotated `c4194b63fc962e43cba93c9383cd53c28b260e59`, `type commit`, peels to `6587318bf07f201d215f6ca859b29c3777e3d076`, tree `4de91b7b656f1eb9510600798ababb897749fff6` |
| Package files since the tag | `git diff --stat 6587318 8a07835 -- . ':!dev'` is empty: `main` changes only `dev/` |
| Pin in `dev/otto.toml` | `v0.4.0` / `6587318b…` (set by #152; unchanged here). Previous pin `v0.3.0` / `2c444949cf8a691431345c2199ca7df08ca8b65c` |
| Build, per [RELEASING.md](../../../../RELEASING.md#package-identities) | `SOURCE_DATE_EPOCH=1796563598`, Python 3.13.18, pip 26.2.2, setuptools 84.2.1, `pip wheel --no-deps --no-build-isolation git+https://github.com/banodoco/otto@v0.4.0`; wheel-internal `RECORD` `d462a6154aff2c9c7f0349c9711c1475a5d567ce8255d5f811fd7fb02e96dd06` (equals the recorded content identity); whole wheel `b90998f7771cdaf6dfa73d4331180ddccac1d8cdb807d75d2b601b970493a848`; `WHEEL` generator `setuptools (84.2.1)` |
| Install | fresh venv, setuptools 84.2.1, `pip install --no-build-isolation "banodoco-otto @ git+https://github.com/banodoco/otto@v0.4.0"`; `pip check` clean; `otto --version` → `otto 0.4.0` (exit 0) |
| Import origin | `<venv>/lib/python3.13/site-packages/otto/__init__.py`; inside `sys.prefix`, not inside the checkout; `sys.path` has no checkout path; `direct_url.json` `vcs_info.commit_id` `6587318b…`, `requested_revision` `v0.4.0` |
| Installed `RECORD` (this venv only) | `c094715a60e1a1b85c181428a336839c131920f4658e3be4139de47601ca3a88` |
| Setup package evidence | `verified_tag_commit` = `installed_vcs_commit` = `6587318b…`; `qualification: tag-and-installed-vcs-match` (`candidate=False`) |

Every Otto command used the venv's `bin/otto` or `python -I` by absolute path, from a directory outside the checkout, with `PYTHONPATH` unset. The host's `/usr/local/bin/otto` was never used.

## Before-manifest

Helper: [`rd7_manifest.py`](rd7_manifest.py), which extends [`rd6_manifest.py`](rd6_manifest.py) with the installed reader. It records the SHA-256 of every tracked and untracked `dev/` file, the scoped release/lane/five-pack files, every record ID with its path and status, every relationship, every task ID with its progress mark and a digest of its whole Progress cell, every owner decision mark, hold lines and board links per lane file, every evidence file, and the branch and tag heads from `git ls-remote origin`.

| Section | Entries | SHA-256 (before) |
| --- | ---: | --- |
| `dev_all` (every `dev/` file) | 140 | `6532e3936fac96155dc0abbda068b39706f4f2e4e265ed3c0189e3cbf4f13c1f` |
| scoped (release, lane, five packs) | 53 | `2962c32f6436eb111f082a6e2805b4628323ed6d7e3625e53ccf1b26fbd1a267` |
| records | 29 | `1efb07f74cf97718573d2218fb8c9a6ca8b7d6648736027c3ebdf55430269ea3` |
| relationships | 34 | `96316ab4486ab233200e0f7ca81afc10cab827100a59a22c7b882081e4481442` |
| task rows (all packs) | 144 | `ad63cb9ce7b43f6b11707b0dc76599df04e354a747fe1a3a4c127d8b42386a7a` |
| owner decisions | 17 | `4b1f50d7ca0b3e155e54cad17dd85fc3eea8bf3648ef29aff684cdda735c4448` |
| hold lines (files) | 36 | `2442b714e78fe6e3f132f3620b698c6574b86be490b952e01e9fae3bb307798e` |
| evidence files | 37 | `e067812d46c45b171562cfb12f347da208fe7c16e0d369ae990328f1155f1a45` |
| board links (files) | 32 | `12cd6683da753dbe36c2235ffe083158804e5912fef4e18784bbdbfe3b4a488d` |
| branch and tag heads | 141 | `ab90a3b4b491f239655261eb4bb06e047ff5872d01e6faa497c9ea6328677df8` |
| semantic (records … boards) | — | `5ba683ce67b95eefb516921c73f594f99eacad8bde5fc86b9ec473c6aebdc7de` |

The lane's state as it stands: release and lane `workspace-delivery` `active`; five `includes-project` and one `has-lane`. Foundation 11/11 tasks done; validation 9 done, CI-5S and CI-5T open; contribution 13/13 done; delivery 10 done, RD-7 open; astrid-dev adoption AD-1 and RS1 done, AD-2 to AD-5 and R open (in flight, transferred as it stands). All five project records still say `queued` ([#111](https://github.com/banodoco/otto/issues/111); preserved, not repaired). Project heads: foundation `e6923490…`, validation `b8136fd2…`, contribution `478ba6d1…`, delivery `87f6973b…`, adoption `8ab1c937…`.

Baseline on the base, installed Otto from `dev/`: `check` exit 1 (`skill-packages-current: generated skill packages are missing`, as expected in a fresh clone); `skills build` exit 0; `views generate` exit 0, no tracked change; `check` exit 0; `pipeline show delivery release:workspace-delivery` exit 0, five rows. `otto list` shows `delivery-invariants` and `delivery-qualification-policy` as `[adapter: delivery.py]`.

## Dry-run and comparison with the review

Mechanism: the installed `otto.delivery.delivery_setup`, through [`rd7_adoption.py`](rd7_adoption.py), exactly as RD-6 rehearsed it ([`rd6_rehearsal.py`](rd6_rehearsal.py)): release and lane `workspace-delivery`, the five lane projects, `create_records=False`; now `candidate=False`.

| Route | Preview | Reviewed equivalent | Same? |
| --- | --- | --- | --- |
| A, structural (no trust change) | effects `[]`, refusals `[]`, 347 preserved; manifest unchanged | RD-6 Route A: effects `[]` | yes |
| B, `[delivery]` trust declaration with the reviewed `dev/otto.toml` update | one effect: `dev/otto.toml` `update`, `b062cc61…` → `6db2a347…`; refusals `[]`; manifest unchanged | RD-6 Route B, reproduced by R: one `dev/otto.toml` update appending the same five lines | yes: the appended bytes are identical; only the hunk position and the before/after file digests differ, because `dev/otto.toml` now also holds the M2 adapter registration and the v0.4.0 pin |

No other operation was proposed. Preview IDs (bound to this venv's path and installed `RECORD`): A `23a0f836…`, B `685c6f01…`.

## Applied delta

| Step | Result |
| --- | --- |
| Route A apply (`23a0f836…`) | `no-op`; completed/failed/uncertain/unattempted `[]`; `preservation_changes` `[]` |
| Route B apply (`685c6f01…`) | `applied`; completed `["dev/otto.toml"]`; failed/uncertain/unattempted `[]`; `preservation_changes` `[]` |

~~~diff
@@ -90,3 +90,8 @@ RELEASE = "A manager frees a task's slot without a merge."
 REVIEW = "A manager starts a declared review round, naming base, head and reviewer."
 READY-REPORT = "A report-only chat pushed its report and stopped."
 PREFLIGHT-COMPLETE = "A manager's launch preflight finished, including the board round trip."
+
+
+[delivery]
+planning_origins = ["https://github.com/banodoco/otto.git"]
+planning_ref = "refs/heads/main"
~~~

**What this declaration does today.** It is validated on every load. The packaged guards are selected (the pipeline and relations are canonical), but the local adapter registers the same check and transition IDs, and a local entry with the same ID replaces the package's (N6). So `delivery-invariants`, `delivery-qualification-policy` and the three delivery transitions still run from `dev/delivery.py` and its `PLANNING_ORIGINS` constant. The declaration takes effect when the adapter's trust constant and transitions yield to the package; see [Stopped](#stopped-operations-the-review-did-not-cover).

## Proof after apply (installed Otto, from `dev/`)

| Command | Exit | Result |
| --- | ---: | --- |
| `otto skills build` (after removing `.generated/`) | 0 | 13 packages created; `.generated/` is ignored |
| `otto views generate` | 0 | no tracked change |
| `otto check` | 0 | no findings |
| `otto pipeline show delivery release:workspace-delivery` | 0 | 5 rows: release → lane → astrid-dev-adoption, change-aware-validation, complete-workspace-foundation, contribution-automation, release-lane-delivery |
| `otto list` | 0 | 10 checks; delivery checks `[adapter: delivery.py]` |
| `rd7_manifest.py --diff` before → after | 0 | `dev_all`: 1 differs, `dev/otto.toml` only (manifest entry digest `8e03498d…`, not a file hash); scoped, records, relationships, tasks, decisions, holds, evidence, boards and branches **identical**; semantic `5ba683ce…` unchanged; `git ls-remote` identical |

No project, record, board, branch or message was created, replaced or removed.

## Second run

The identical import was rerun on the adopted clone: Route A and Route B previews both gave effects `[]` and refusals `[]`; both applies were `no-op` with every effect list empty and `preservation_changes` `[]`. Route B passed no reviewed update, because the declaration now exists. `rd7_manifest.py --diff` after → after-second: every section identical. `views generate` and `check` exit 0 again.

## Refusal controls

Helper: [`rd7_controls.py`](rd7_controls.py). Each control runs in its own disposable copy, never in the real clone.

| Control | Command | Exit / status | Key output |
| --- | --- | --- | --- |
| Missing parent: unknown release | `delivery_setup(release="absent")` | refused | `missing canonical delivery record: release:absent` |
| Missing parent: release master's `has-lane` row removed | `otto check`; `delivery_setup` | 1; refused | `relationship-validity` and `delivery-invariants`: `lane:workspace-delivery has 0 incoming has-lane sources; expected one-or-more` |
| Conflicting active lane: a second active release and lane include `project:release-lane-delivery` | `otto check` | 1 | `delivery-invariants: project:release-lane-delivery: conflicting current lanes: lane:rival (…), lane:workspace-delivery (…)` |
| Drifted `pipelines/delivery.toml` (`per_source = "any"`) | `otto check`; `delivery_setup` | 1; refused | `delivery-guards-active: delivery guards are inactive: pipelines/delivery.toml differs from the package's templates/delivery/delivery.toml …`; `foreign or changed destination: dev/pipelines/delivery.toml` |
| Trust declaration without a reviewed update, on the base | `delivery_setup(planning_origins=…, planning_ref=…)` | refused | `foreign or changed destination: dev/otto.toml; preserve and resolve with its owner` |
| Stale preview after a later authored edit | apply of the earlier preview ID | refused | `stale or refused preview; inspect and preview again`; `dev/otto.toml` unchanged |
| Conflicting trust declaration on the adopted workspace | `delivery_setup(planning_origins=["https://example.invalid/fork.git"], …)` | refused | `conflicting delivery trust declaration; reconcile local policy before setup` |

The two `check` refusals for membership come from the local adapter (it replaces the package's IDs); `delivery-guards-active` comes from the package.

## Rollback

**Name:** RD-7 adoption rollback.

1. Precondition: `sha256sum dev/otto.toml` equals the landed `6828c6237918a9d1316d0c133b979b966136c603b82f96476c43ca4db1c2a851` (the widened declaration; the single-origin file at `fcb0741` was `6db2a347…`). If it differs, someone has changed the file since: stop and reconcile with its owner; never overwrite later work.
2. Restore only the reviewed prior bytes: restore `dev/otto.toml` from `8a078356` (`git show 8a078356:dev/otto.toml > dev/otto.toml`), before or after landing. Do not revert the landed commit as a whole: the PR is squash-merged, so that would also revert this receipt, the Run start and the SW-7/SW-8 clauses. Keep the receipt, the checklist and everyone's later work.
3. Rebuild from `dev/` with the installed Otto: `otto skills build`, `otto views generate`, `otto check`.

It does not remove board comments, tags or anything outside this repository, and none were created.

**Tested** (on the single-origin state at `fcb0741`; the restore of `8a078356`'s bytes is the same for the widened file) in a disposable copy of the adopted clone: precondition met; `dev/otto.toml` back to `b062cc61…`; `rd7_manifest.py --diff` before → rollback identical in every section (`dev_all` `6532e393…`, semantic `5ba683ce…`); `git status` clean; `skills build`, `views generate` and `check` exit 0. The `git revert` form was also tested after the adoption commit; see [Post-apply receipt](#post-apply-receipt).

## Supported handoff

A manager or lead resumes from the inherited guidance as follows. Each step was run with the installed Otto from `dev/`, exit 0.

1. `guidance show workspace:otto-dev:start` (the front door; it still routes the lane through the bootstrap), then the release master and lane brief.
2. `guidance show otto:workstreams/start-session` (content SHA-256 `4d827d15…`), `…/start-session/run-bindings`, `otto:workstreams/hand-over` (`9abe434c…`), `otto:workstreams/check-in`, `otto:workstreams/boards`.
3. The role documents: `otto:roles/leader`, `orchestrator`, `manager` (`7458edf0…`) and `worker`; `otto:workstreams/release-lane-delivery` (`3088f376…`, equal to RD-6's), `release-qualification`, `review` and `otto:operating-contract`.
4. `guidance list --json`: 34 entries (31 `otto`, 3 local). `workstreams --role manager --search resume` and `workstreams --role orchestrator --search "release lane"`: exit 0.

**The guard step does not pass yet.** `otto transition --dry-run delivery-ready` for `project:release-lane-delivery` task RD-7, with the real GO, ruling, board, manager and session:
- on the base: exit 1, `projects/release-lane-delivery/inputs.md: Run start is not an actual authorized start`. That project's Run start still reads "Prepared, not launched" (as do validation, contribution and adoption; only foundation records a launch). This is the stale state in [#111](https://github.com/banodoco/otto/issues/111). The manager owns that record; RD-7 did not edit it.
- after apply, before landing: exit 1, `otto.toml: local delivery policy differs from advertised source`. This is expected until the change is on `main`.

No live session, cold-read, actor, judge or wake was run.

**Follow-up, 6 December 2026 (lead ruling B).** The delivery project's Run start in [inputs.md](../inputs.md) now says what is true: launched, manager `otto-delivery-manager`, session `01a23920-f5f9-74f3-8869-985b578c4673`, board [#61](https://github.com/banodoco/otto/issues/61), launched 3 December 2026, current card RD-7 under [GO RD-7](https://github.com/banodoco/otto/issues/61#issuecomment-7459234997). The lead's brief named `plan.md`; the field lives in the pack's `inputs.md`, which is what the guard and the template read. Nothing else in the pack changed; the project record's `queued` status (#111) is untouched.

The guard, with the installed `v0.4.0` (`<venv>/bin/otto`, by absolute path, `PYTHONPATH` unset), from `dev/` on this branch:

~~~sh
otto transition --dry-run delivery-ready \
  --release release:workspace-delivery --lane lane:workspace-delivery \
  --source 106b88b3afbf29045f7496db129f225b0db915df \
  --project project:release-lane-delivery --task RD-7 \
  --run-start https://github.com/banodoco/otto/issues/61#issuecomment-7459234997 \
  --authority https://github.com/banodoco/otto/issues/61#issuecomment-7460964184 \
  --manager otto-delivery-manager --session 01a23920-f5f9-74f3-8869-985b578c4673 \
  --board https://github.com/banodoco/otto/issues/61 \
  --reservation https://github.com/banodoco/otto/issues/61#issuecomment-7459234997 \
  --custody https://github.com/banodoco/otto/issues/61#issuecomment-7460964184 \
  --hold-clearance https://github.com/banodoco/otto/issues/61#issuecomment-7459234997 \
  --review-allowance https://github.com/banodoco/otto/issues/61#issuecomment-7460964184 \
  --host "Claude worker in a cloud container, per the RD-7 ruling" --proof-owner otto-delivery-manager \
  --proof-venue "fresh clone of banodoco/otto with installed v0.4.0" --proof-command "otto check"
~~~

| Probe | Exit | Result |
| --- | ---: | --- |
| the command above, on this branch (source = advertised `main` `106b88b3`) | 1 | `refused`; `current-delivery: otto.toml: local delivery policy differs from advertised source`. The guard reads the advertised `main`, and this branch's `dev/otto.toml` (the `[delivery]` block) is not on `main` yet. Its Run start check also reads `main`, where the Run start still says "Prepared, not launched". |
| the adapter's own `_run_start`, `_task_ready` and `_invariants` for RD-7, on this branch's tree (installed `python -I`) | 0 | all three return no findings |
| the same three, on a worktree of `main` `106b88b3` | 1 | `_run_start`: `projects/release-lane-delivery/inputs.md: Run start is not an actual authorized start`; the other two pass |

So the Run start refusal is fixed in the record, but the guard cannot pass until this branch is on `main`. After landing, rerun the command above with `--source` set to the new `main`. Gate C row 4 stays open until then. Its evidence column also asks for a "supported real session/proof-owner handoff"; a real session handoff, cold-read and wake belong to Gate A rows 3–5 and are not claimed here.

## Planning origins

Lead ruling A widened the `[delivery]` declaration to the spelling a fresh clone actually uses. The installed package compares `git remote get-url origin` with `planning_origins` by exact string (`otto/delivery_guards.py`, the source snapshot: `origin not in origins`), with no normalisation. A fresh clone of `banodoco/otto` has origin `https://github.com/banodoco/otto`, so only that spelling was added:

~~~diff
-planning_origins = ["https://github.com/banodoco/otto.git"]
+planning_origins = ["https://github.com/banodoco/otto.git", "https://github.com/banodoco/otto"]
~~~

This is the only configuration change after the adoption commit. The adapter's `PLANNING_ORIGINS` constant already accepts both, so the adapter's behaviour is unchanged.

Adapter-free probe (as in [Stopped](#stopped-operations-the-review-did-not-cover): disposable copy, `[adapters]`, `[checks]`, `[views]` and `[transitions]` removed and `delivery.py` deleted; `otto list` shows both delivery checks as `[package: otto.delivery_guards]`; `check` exit 0), then the `delivery-ready` command above:

| Declaration | Exit | Refusal |
| --- | ---: | --- |
| before (`…/otto.git` only) | 1 | `origin does not match the configured planning repository` |
| after (widened) | 1 | `otto.toml: local delivery policy differs from advertised source`: the origin refusal is gone; the remaining one is the probe's own edited `otto.toml`, which can never equal `main` |

Rerunning the import on the widened workspace (fresh venv installed from `git+https://github.com/banodoco/otto@v0.4.0`, `qualification: tag-and-installed-vcs-match`): Route A preview effects `[]`, refusals `[]`, 351 preserved, and apply `no-op` with `preservation_changes` `[]`. Route B with the widened values previews effects `[]`. Route B with the original single-spelling values, as `rd7_adoption.py` still passes them, now refuses, as designed: `conflicting delivery trust declaration; reconcile local policy before setup`. A later rerun of Route B must pass the widened list.

## Stopped: operations the review did not cover

**1. Retiring the local adapter `dev/delivery.py`.** No reviewed delta removes it. The RD-6 Route B rehearsal ran on a `main` that had no adapter; the adapter arrived on `main` with the M2 merge. It is also not only a trust constant. It holds Otto-local policy that the package leaves out on purpose ("Publication/version-source/carry policy remains local"):
- the M1/M2/closure gates and their required `m1-publication-and-ci4` and `m2-qualification-publication` claims;
- publication-receipt and candidate-version checks;
- carry-forward checks;
- the `delivery-qualification` view of the release master's `qualification-receivers` region.

A disposable probe showed the loss. With `[adapters]`, `[checks]`, `[views]` and `[transitions]` removed and `delivery.py` deleted, `check` still exits 0 and the package's guards register. But after deleting the closure `m2-qualification-publication` row from the release master, the adapter's `check` exits 1 (`closure: missing required m2-qualification-publication claim`), while the adapter-free `check` exits **0**.

Also, with the adapter gone, `delivery-ready` refuses this clone with `origin does not match the configured planning repository`. The clone's origin is `https://github.com/banodoco/otto`, which the reviewed declaration does not list (it lists only `…/otto.git`); the adapter's constant accepts four spellings.

Decision needed (delivery manager → lead/owner): either keep `dev/delivery.py` as declared local policy and remove only its trust constant and transitions in a reviewed change, or retire it with an owner disposition for the lost local rules. Either way, decide whether to widen `planning_origins` to the spellings in use. Neither is a package change.

**2. Retiring the Astrid bootstrap** (`dev/releases/workspace-delivery/references/astrid-execution.md`) and switching its live callers. No reviewed delta covers these edits. The [adoption contract](../adoption.md#apply-repeat-and-refusal-discriminators) keeps the bootstrap while "full procedure or supported handoff is missing". Here:
- the supported-handoff guard step refuses (above);
- Gate A rows 3, 4 and 5 (live role handoff, live behavior per step, real handoff/cold-read/wake) are still open;
- the lane brief's live ChatGPT option binds the managers and chats to pinned astrid-dev procedures (`chatgpt-chats.md`, `chatgpt-task.md`, the Codex-app hourly automation and the Chrome lease on astrid-dev#2086), which the managers are using now (#61/7460510246). The installed guidance names a Codex-app/ChatGPT binding in general terms but carries no equivalent of the automation or the lease mechanics.

Live callers kept unchanged:
- `dev/agent/start.md`;
- the lane brief (the bootstrap link, the ChatGPT option, the task start message and the launch text);
- `dev/releases/workspace-delivery.md` (one link);
- the bootstrap itself.

Receiver: the delivery manager, with the orchestrator for the lane brief. **Disposed by the owner on 6 December 2026: see [Owner disposition](#owner-disposition).**

## Owner disposition

The owner approved carrying RD-7's two stopped operations into the organisations release's [software development template](../../software-development-template/tasks.md) project (owner, 6 December 2026, recorded on [#56](https://github.com/banodoco/otto/issues/56#issuecomment-7461627455)):

1. **Retiring `dev/delivery.py`** goes to **SW-8** (Otto dev adopts the template; `dev/delivery.py` retired), with a disposition for each local rule listed in [Stopped](#stopped-operations-the-review-did-not-cover). Until then it stays as declared Otto-local policy: the M1/M2/closure gates, publication and candidate-version checks, carry checks and the `delivery-qualification` view. Its rules are unchanged.
2. **Retiring the temporary Astrid bootstrap** (`dev/releases/workspace-delivery/references/astrid-execution.md`) and switching its live callers (`dev/agent/start.md`, the lane brief, `dev/releases/workspace-delivery.md`) goes to **SW-7** (Lead and lane procedures from the bootstrap). The bootstrap and its callers are unchanged.

Order: workspace-delivery, including the astrid-dev adoption, finishes before the organisations release resumes. Organisations is paused; its release page and briefs are untouched.

Applied here: one clause on each of the SW-7 and SW-8 rows; the release master's "Bootstrap lifetime" ruling now names SW-7; Gate C row 6 is closed by this carry, not by retirement. Nothing was retired at RD-7.

## Post-apply receipt

| Item | Value |
| --- | --- |
| Branch | `claude/rd7-transfer-1796576332` on `banodoco/otto`, based on `8a078356` |
| Adoption commit | `fcb0741`, which changes `dev/otto.toml` only (+5 lines, Route B); `git revert` of it was tested in a fresh clone: `dev/otto.toml` back to `b062cc61…`, manifest equal to the before-manifest in every section, and `skills build`/`views generate`/`check` exit 0 |
| Evidence commit | `4853c5c`: this receipt, `rd7_manifest.py`, `rd7_adoption.py`, `rd7_controls.py` and the Gate C ticks in [transfer-checklist.md](../transfer-checklist.md) |
| Follow-up commit | after merging `main` `106b88b3` into the branch (merge `3ac9423`): `planning_origins` widened (ruling A); the delivery project's Run start (ruling B); Gate C rows 4 and 6; SW-7 and SW-8 clauses; the release master's "Bootstrap lifetime" ruling; this receipt |
| Not changed | pin, `tasks.md` of this project, the other project packs, the lane brief, the front doors, `dev/delivery.py`, the bootstrap, the organisations release page and briefs, astrid-dev |
| Suite | see [Suite](#suite) |
| Remaining claims and receivers | `delivery-ready` on `main` after landing, which closes Gate C row 4 if it passes (delivery manager); a real session/proof-owner handoff, cold-read, wake and actor (Gate A rows 3–5, F4; carried); retiring `dev/delivery.py` with a disposition for each local rule (SW-8, by the owner's carry); retiring the bootstrap and switching its live callers (SW-7, by the owner's carry); the other four projects' stale Run start lines and all five `queued` statuses, #111 (each project manager); live cursors, writers, holds and review consumption not attested by this worker (each manager); landing through review with all hosted CI green, then the post-merge check on `main` (lead and delivery manager; Gate C row 7) |

## Suite

In a separate fresh venv (Python 3.13.18, setuptools 84.2.1), from the checkout root, as CI runs it:

| Command | Exit | Result |
| --- | ---: | --- |
| `python3 -m unittest discover -s tests`, run 1 with the adoption delta still uncommitted | 1 | 874 run, 1 error: `setUpClass (test_contribution_integration.InstalledContributionTests)` asserts `git diff --quiet HEAD -- … dev` and so requires a committed tree. This is a precondition of that test, not a defect. |
| the same, run 2 after the adoption commit `fcb0741` | 0 | **876 OK, 1 skipped**. `test_installed_symlink_polling_during_repeated_exchanges` passed with no rerun. |
| `otto skills build` again on the adopted clone | 0 | no output; `.generated/` digest `46cff484…` identical before and after |
| `git diff --check HEAD~1` (adoption commit) and `git diff --check` (evidence) | 0 | clean |

**Follow-up suite** (6 December 2026, after merging `main` `106b88b3` and committing the follow-up `b42c961`; a separate fresh venv, Python 3.13.18, setuptools 84.2.1, from the checkout root as CI runs it; installed `v0.4.0` at `<venv>/bin/otto`, by absolute path, from `dev/`, `PYTHONPATH` unset):

| Command | Exit | Result |
| --- | ---: | --- |
| `python3 -m unittest discover -s tests` | 0 | **876 OK, 1 skipped**; `test_installed_symlink_polling_during_repeated_exchanges` passed with no rerun |
| `otto skills build` (after removing `.generated/`) | 0 | 13 packages; `.generated/` is ignored |
| `otto views generate` | 0 | no tracked change |
| `otto check` | 0 | no findings |
| `otto pipeline show delivery release:workspace-delivery` | 0 | 5 rows |
| `otto transition --dry-run delivery-ready …` for RD-7 ([command](#supported-handoff)) | 1 | `otto.toml: local delivery policy differs from advertised source` (expected before landing) |
| `git diff --check HEAD~1 HEAD` (follow-up) and `git diff --check` (this receipt update) | 0 | clean |

## Reusable transfer method

For AD-4 on astrid-dev (adapt the names; keep the order):

1. **Identity.** `git ls-remote` the base and the tag. Check that the tag peels to the pinned commit. Build the tag with `SOURCE_DATE_EPOCH` set to the commit time and the recorded setuptools, `--no-build-isolation`, and compare the wheel-internal `RECORD` with the recorded content identity. Install into a fresh venv, check the import origin is in site-packages, and use that venv's `otto` by absolute path, outside any checkout, for everything that follows.
2. **Before-manifest.** Clone fresh. Run `rd7_manifest.py <repo> before.json <ls-remote.txt>`. Record the baseline `skills build`, `views generate`, `check` and `pipeline show`, plus `otto list`, to see which IDs are local adapters.
3. **Dry-run.** Run `delivery_setup` with the workspace's canonical release, lane and project IDs, `create_records=False`, `candidate=False`. Preview each route. Re-take the manifest to prove the preview changed nothing. Compare every effect, path for path and byte for byte, with the reviewed delta. **Any extra effect, or any manual edit the delta does not produce, stops the run.**
4. **Apply** the exact preview IDs from the same venv. A configuration change needs a reviewed update, with its prior observation, owner and authority.
5. **Prove.** Remove generated output and rebuild it. Run `views generate`, `check` and `pipeline show`. Take the after-manifest and run `--diff`: only reviewed paths may differ.
6. **Second run.** Preview and apply again: effects `[]` and `no-op`, with the manifest identical.
7. **Refusals.** Run the `rd7_controls.py` pattern in disposable copies: missing parent, conflicting lane, drifted pipeline, unreviewed configuration, stale preview and conflicting trust.
8. **Rollback.** Check the applied SHA, restore the reviewed prior bytes (or `git revert` the adoption commit) and rebuild. Prove the restore in a copy: the manifest must equal the before-manifest.
9. **Local policy and bootstrap.** List every local adapter ID that overrides a package ID, and diff what it adds. Retire an adapter or bootstrap only through its own reviewed change, after the guard-based handoff passes on the real records.
10. **Record** the receipt and tick only the rows that were proved.

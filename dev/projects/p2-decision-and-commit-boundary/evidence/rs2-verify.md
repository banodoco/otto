# RS2-verify — independent read-only route-S verification

**Project:** `p2-decision-and-commit-boundary`
**Head under review:** `banodoco/otto` `main@c0aa6988b03fc84a9373f988d3d700d4bfecc527` (PR #959 merge commit)
**Worktree:** `/tmp/otto-rs2v` (detached at the exact head)
**Route:** `S` — independent read-only verifier; not an author of P2-6.
**Pre-P2-6 control worktrees (read-only, outside the reviewed tree):** `/tmp/otto-base-e6610d5e` (`e6610d5e`, round-1 head), `/tmp/otto-pre31346fbf` (`31346fbf`, the author's stated branch base = `c0aa6988^`'s ancestor).
**Every command below was run from `/tmp/otto-rs2v` with `PYTHONPATH=tests:.`, `unittest` (never pytest). No file in the repo was modified; throwaway scripts live under `/tmp`.**

## Verdict: **HOLD**

Findings F1–F5 are closed at the reviewed seam and every mandatory attachment re-executes PASS, **but one new blocking defect is introduced by this patch**: the declaration path commits under a change identity that binds neither the resolved arguments nor the effect content, so on a normal (git-backed, therefore durable-journal) workspace a *second distinct invocation of the same declared transition is silently dropped and reported as a `no-op` success*. This is the production path of the shipped `pack:delivery` lifecycle (`otto transition task-claim …` → `invoke_declared`), so it blocks release.

## Provenance

Executed natively on this EC2 host under route assignment `S`; the session ran on the Modal DeepSeek family rather than route `S`'s provider (a disclosed deviation of the same kind RS2 round 1 recorded, not a finding). No external provider, network, gateway or consumer checkout was exercised; only local `unittest`, `git`, `sqlite3` and the repo's own `scripts/`. The "RED" observations at `e6610d5e` and `31346fbf` were produced from throwaway read-only worktrees of the same git dir.

---

## Evidence — repository-level gates

```
$ PYTHONPATH=tests:. python3 -B -m unittest tests.test_strata_dag tests.test_p2_6_commit_boundary \
      tests.test_p2_6_lifecycle_state tests.test_p2_6_release_gate
Ran 44 tests in 11.590s
OK

$ PYTHONPATH=tests:. python3 -B -m unittest tests.test_p2_1_pure_plan tests.test_p2_2_apply_boundary \
      tests.test_p2_journal_key_scope tests.test_p2_3_boards_codec tests.test_p2_4_health_projection \
      tests.test_p2_5_delivery_lifecycle tests.test_release_train tests.test_effects tests.test_send \
      tests.test_builtins tests.test_declarations tests.test_transitions
Ran 240 tests in 27.972s
OK

$ B=$(git rev-parse c0aa6988^); C=$(git rev-parse c0aa6988)
$ python3 -B scripts/check_review_limits.py --base $B --candidate $C
exit=0   (no findings)

$ PYTHONPATH=tests:. python3 -B -m otto.cli --root dev check     # exit 1
ERROR skill-packages-current: generated skill packages are missing
```
The single `skill-packages-current` error is **pre-existing and unrelated**: reproduced identically at the base `31346fbf` in `/tmp/otto-pre31346fbf` (`BASE_EXIT=1`, same one-line error). It is **not** a finding of this change.

### Structural claims (independently confirmed)

```
$ python3 -B -c "import otto.application as a, otto.transitions as t; print(a.apply is t.apply)"
True
$ grep -n "from . import application\|from otto import application\|_application" otto/declarations.py otto/transitions.py
NO MATCH
$ git diff --stat c0aa6988^ c0aa6988 -- dev/otto.toml tests/test_builtins.py tests/test_declarations.py tests/test_strata_dag.py
(empty — byte-unchanged; also empty vs 31346fbf)
```
`tests.test_strata_dag` is green at the head (44-suite above) and RED at the round-1 head:
```
/tmp/otto-base-e6610d5e $ python3 -B -m unittest tests.test_strata_dag
Ran 15 tests … FAILED (failures=2)
NEW module in a non-trivial core/workspace/engine SCC: otto.application
```
The P2-6 patch touches only `otto/application.py`, `otto/builtins.py`, `otto/declarations.py`, `otto/release_train.py`, `otto/transitions.py`, the three new `tests/test_p2_6_*.py` and `evidence/p2-6.md`.

---

## Finding-by-finding closure (F1–F5)

| # | Claim | Command / observation | Verdict |
| --- | --- | --- | --- |
| F1 | Runners commit through `application.apply` | Spy over `otto.transitions.apply` (the module global `run_transition` resolves; `otto.application.apply is otto.transitions.apply == True`): `run_transition` → `apply calls=['example']`, effect ran once (`changed=('tasks.md',)`). Negative control: a refusing authority leaves the effect unrun (`calls=[]`). RED at `31346fbf`: `commit-authority calls: 0`, effect ran directly. | **CLOSED** |
| F2 | Permission & resource scope bound, not asserted | `tests/test_p2_6_commit_boundary.py`: `policy-refused`, `custody-home`, `unowned-resource` (row-only authority refuses a mixed post, neither effect runs), `missing-generation`, `stale-generation`, `missing-holder`, `expired-grant` — all with `calls==[]` and unchanged bytes (my script re-derived each). | **CLOSED** |
| F3 | Durable journal / fail closed; identity binds target+payload; every key fenced | `apply(journal=None)` with no root → `no-journal`, no effect; with a root → `<root>/.otto/commit.db` created and reused (replay reconciled on reopen); two payloads under one label → distinct `change_identity`; competing intent at the planned revision → `stale-revision`; `reserve_many` fences all keys in one `BEGIN IMMEDIATE`. | **CLOSED at the `apply` seam — but NOT in its `invoke_declared` integration (new finding below)** |
| F4 | One resolution per selected release gate | `/tmp/f4_red.py`: pre-P2-6 `31346fbf` → `import attempts: 2, verdict ok: True, case: installed` (transient failure lost); head → `import attempts: 1, verdict ok: False, case: broken`. Suite `tests.test_p2_6_release_gate` 5/5 OK incl. `…raises_import_error_once_is_refused` asserting `calls["count"] == 1`. | **CLOSED** |
| F5 | `values` equality; seven dry plans; mismatched head refused; missing trusted state fails closed | `ExactHeadEqualityTests` 3/3 (equality vs membership, `_MISSING` fails closed, literal list stays membership); `PackagedLifecycleDryPlanTests.test_all_seven_dry_plan_their_own_edits_and_posts_without_writing` OK (all 7, file snapshot identical) + `test_a_requested_head_that_is_not_the_recorded_head_is_refused` (`field-in-denied` at `…/task-accept.toml#head`). RED control: the same guard as a membership list accepts the mismatch at `e6610d5e`/`31346fbf`. | **CLOSED** |

---

## Mandatory attachments — each re-executed

| Attachment | Command / evidence | Verdict |
| --- | --- | --- |
| Authority Map | `tests.test_p2_2_apply_boundary` + `tests.test_p2_6_commit_boundary` (`test_both_targets_fenced_when_the_map_covers_both`, `test_row_only_authority_refuses_a_mixed_post_before_mutation`, `test_a_foreign_target_is_refused_before_mutation`, `test_a_policy_revoked_after_planning_is_refused`, `test_an_omitted_or_stale_generation_is_refused`) — mixed row/post targets and trusted policy/custody now enforced at commit. | **PASS** |
| Denial / malformed board | Expired/revoked/denied/`missing-holder`/`wrong-holder` refusals with `calls==[]`; `test_an_actor_the_declared_roles_do_not_allow_is_refused` refuses **through the packaged writer before a row changes** (`authority-denied` at `templates/delivery/transitions/task-claim.toml#authority`); `tests.test_p2_3_boards_codec`, `tests.test_effects`, `tests.test_send` green. | **PASS** |
| Stale patch | `test_an_out_of_band_edit_is_refused_at_mutation` (`target-changed`, bytes preserved), `test_a_stale_patch_is_refused_before_mutation` (`stale-revision`, zero calls), `test_a_competing_distinct_pending_intent_is_refused`, and the default three-argument path `test_an_ordinary_three_argument_call_uses_a_durable_ledger`. | **PASS** |
| Lost-acknowledgement / replay | `test_a_replayed_change_set_is_refused_not_reapplied` (reconciled, one write), `test_two_payloads_under_one_label_are_distinct_intents`, crash-between-effects/lost-ack tests in `tests.test_p2_2_apply_boundary`, `tests.test_p2_journal_key_scope`, `tests.test_send`. | **PASS** |
| Release gate (unselected may skip / selected-but-missing refused / present-but-broken refused) | `tests.test_p2_6_release_gate` 5/5; three loader cases + exactly-one resolution proven (`/tmp/f4_red.py`). | **PASS** |
| F5 seven-dry-plan success + mismatched-head refusal | `tests.test_p2_6_lifecycle_state.PackagedLifecycleDryPlanTests` (`test_all_seven_dry_plan_their_own_edits_and_posts_without_writing`, `test_a_requested_head_that_is_not_the_recorded_head_is_refused`). | **PASS** |

My own black-box script (`/tmp/rs2_verify.py`, 20 assertions across F1/F2/F3/F5) reported `FAILED CHECKS: none`.

---

## New blocking finding

### A distinct declared invocation is silently dropped as a replay and reported as a `no-op` success

**File:** `otto/declarations.py:2379-2382` (the `ChangeSet` `invoke_declared` commits through `apply`).

`invoke_declared` builds its commit as

```python
change_set = ChangeSet(
    decl.name, tuple(Effect(item["id"], "change", lambda: True, _step(item))
                     for item in prepared), (),
    pending=tuple(item["id"] for item in prepared))
```

The third positional is `arguments`, and it is passed `()`; each placeholder `Effect` carries `name = item["id"]` with `target=None, payload=None`. `change_identity` (`otto/transitions.py:857`) hashes exactly `transition`, `arguments` and each effect's `(name, kind, target, payload)`. For a declared transition these are **content-free**: two invocations with different CLI arguments produce the **same** identity. On a git-backed workspace `workspace_journal` resolves a durable `<root>/.otto/commit.db`, so `reserve_many` finds the prior `applied` record for the same `(key, identity)` and returns `"replayed"`; `apply` returns a `replayed` `CommitResult` with no findings, and `invoke_declared` returns a receipt whose local `changed`/`posted` lists were never populated → **status `no-op`, nothing performed, no error surfaced.**

Before this patch `invoke_declared` called `eff.apply()` directly with no journal, so both invocations ran; the defect is introduced by P2-6.

**Reproduction** (`/tmp/repro_replay.py`, using the repo's own `tests/test_declarations.py` fixture — a declaration that sets a record's `Note`):

```
git=True  r1=applied  r2=no-op    r2.changed=()  b_updated=False
git=False r1=applied  r2=applied  r2.changed=('notes/b.md',) b_updated=True
```
`/tmp/identity_proof.py` shows the mechanism: `identities equal: True`, `cs.arguments: () ()`, `effect target/payload: [('set-note', None, None)]`, and the journal holds a single `applied` row. The identical mechanism is what ships for `pack:delivery`'s seven lifecycle commands (`otto transition task-claim …` → `transitions.invoke` → `invoke_declared`), so e.g. claiming a second task with the same declaration silently does nothing.

**Why the suite misses it:** every declaration test uses a non-git tempdir (fresh in-memory ledger per call) and/or `dry_run=True`, both of which suppress the collision — hence `tests.test_declarations` is green while the production path is broken.

**Impact:** silent no-op / lost work on the normal (durable-journal) deployment path; a legitimate distinct operation is refused-as-replay without any finding. Priority **P1**; confidence **0.95**.

**Fix direction (not applied — read-only review):** pass the resolved argument pairs (e.g. `_argument_items(args)`) into the `ChangeSet`, and bind each placeholder effect's `target`/`payload` to the item's canonical target and content so `change_identity` distinguishes distinct declared invocations while still recognising a genuine replay of one intent.

---

## Notes (non-blocking)

- The p2-6.md F1 write-up describes the spy as patching `otto.application.apply`; at the final head `run_transition` resolves the `otto.transitions` module global, so only patching `otto.transitions.apply` intercepts (they are the same function object, `a.apply is t.apply == True`, so the routing claim holds). Stale write-up detail, not a code defect.
- `workspace_journal` deliberately keeps an in-memory ledger for a non-git root (documented "never writes runtime state into a directory it does not own"); `apply(journal=None)` itself fails closed (`no-journal`). Consistent with F3's bar.

## What I did not do

No promotion, publication, live write, provider call, network, consumer checkout or repo modification. The RED controls at `e6610d5e`/`31346fbf` were run in throwaway read-only worktrees of the same git dir; `/home/ec2-user/astrid/otto` was not disturbed.

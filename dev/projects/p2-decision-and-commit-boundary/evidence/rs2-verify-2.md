# RS2-verify-2 — independent read-only verification (P2-7 correction)

**Project:** `p2-decision-and-commit-boundary`
**Head under review:** `banodoco/otto` `main@d1dcafe8e10ba5ecf122a88aaf6da18b38fbd113`
**Worktree:** `/home/ec2-user/wt/bh-orch-rs2v2` (branch `records/p2-decision-and-commit-boundary/rs2-verify-2`)
**Reviewed change:** P2-7, PR #962, merged as `61f29dbf502f062de8db439afe708418abde29b9` (pre-fix base `c937bcb963a5870e9e62596e7afd2355d4b606a7`)
**Base control worktree (read-only, /tmp):** `/tmp/rs2v2-base` at `c937bcb9`
**Route:** `S` — independent read-only verifier; not an author of P2-6 or P2-7.

## Verdict: **ACCEPT**

(i) The `invoke_declared` durable-journal change-identity defect is **closed on a git-backed workspace** — two distinct invocations of one declared transition both report `applied` and mutate their own distinct targets (generic fixture **and** the shipped `pack:delivery` `task-claim`/`review-start`), and a genuine replay of one identical intent reconciles without double-applying (append-only log keeps one line).
(ii) **No F1–F5 or mandatory-attachment regression**; every attachment re-executes PASS (not PARTIAL).
(iii) **Preserve checks intact** — the four pinned files are byte-unchanged versus `c937bcb9`, `tests.test_strata_dag` is green (15/15), and no structural claim regressed.
No new blocking finding.

## Provenance

Executed natively on this EC2 host under route assignment `S`; the session ran on the Modal DeepSeek family rather than route `S`'s provider (a disclosed deviation of the same kind RS2 round 1 and RS2-verify recorded, not a finding). No external provider, network, gateway or consumer checkout was exercised — only local `unittest`, `git` and the repo's own `scripts/`. The RED control ran in a throwaway read-only worktree of the same git dir (`/tmp/rs2v2-base`); `/home/ec2-user/astrid/otto` was not disturbed and no file in the reviewed repo was modified.

---

## RED → GREEN control (durable-journal identity)

Only change in the `/tmp/rs2v2-base` worktree is the copied test module `tests/test_p2_7_declared_change_identity.py`; nothing else was touched.

| Step | Exact command | Observed output |
| --- | --- | --- |
| RED (pre-fix base) | `cd /tmp/rs2v2-base && python3 -B -m unittest tests.test_p2_7_declared_change_identity` | `Ran 4 tests in 0.815s` / `FAILED (failures=4)`; every failure is `AssertionError: 'no-op' != 'applied'` — a second **distinct** invocation reports `transition <name>: no-op` … `changed: - none` (names: `set-note`, `log-line`, shipped `task-claim`, shipped `review-start`) |
| GREEN (reviewed head) | `cd /home/ec2-user/wt/bh-orch-rs2v2 && python3 -B -m unittest tests.test_p2_7_declared_change_identity` | `Ran 4 tests in 0.372s` / `OK` |

### Independent mechanism spy (my own `/tmp/rs2v2-work/spy.py`, patching `otto.declarations.apply`)

Same fixture, run at both revisions, capturing the committed `ChangeSet`:

```
BASE  /tmp/rs2v2-base  (c937bcb9):
  set-note r1.status: applied   r2.status: no-op
  args1: ()                     args2: ()
  eff1: [('set-status', None, None)]   eff2: [('set-status', None, None)]
  identity1 == identity2: True   distinct identities: False
  journal rows: 2

HEAD  /home/ec2-user/wt/bh-orch-rs2v2 (d1dcafe8):
  set-note r1.status: applied   r2.status: applied
  args1: (('record','a'),('value','yes'))   args2: (('record','b'),('value','no'))
  eff1: [('set-status', ('example','notes/a.md','','record-md-v1'), '383dc794ce90…')]
  eff2: [('set-status', ('example','notes/b.md','','record-md-v1'), '15e853b28d77…')]
  identity1 == identity2: False  distinct identities: True
  log-line r3.status: applied   r4.status: no-op     (replay identity equal: True)
  log lines after replay: ['one']            journal rows: 3
  identity stable across out-of-band byte change of notes/a.md: True
```

The last line is the content-binding proof: the identity binds a bound record's **path/kind/id/key**, never its current bytes, so replanning one unchanged intent still yields one identity (and a genuine replay reconciles) while two distinct intents diverge.

## Structural claims (independently confirmed)

```
$ python3 -B -c "import otto.application as a, otto.transitions as t; print(a.apply is t.apply)"
True
$ python3 -B -c "import otto.transitions as T; print(T.run_transition.__globals__['apply'] is T.apply, T.plan.__globals__['apply'] is T.apply)"
True True
$ grep -n "from . import application\|from otto import application\|_application" otto/declarations.py otto/transitions.py
(no match; grep exit 1)
$ git diff --exit-code c937bcb9 -- dev/otto.toml tests/test_builtins.py tests/test_declarations.py tests/test_strata_dag.py ; echo exit=$?
exit=0
$ python3 -B -m unittest tests.test_strata_dag
Ran 15 tests in 4.491s / OK
$ python3 -B scripts/check_review_limits.py --base c937bcb963a5870e9e62596e7afd2355d4b606a7 --candidate 7f8e4cd1997bb99edb87e0ac88dc59779bff2ca7 ; echo exit=$?
… p2-decision-and-commit-boundary exempt …   exit=0
$ python3 -B -m otto.cli --root dev check ; echo exit=$?
ERROR skill-packages-current: generated skill packages are missing   exit=1
```

`otto/declarations.py` and `otto/transitions.py` are byte-identical between `61f29dbf` and the reviewed head `d1dcafe8` (`git diff --stat 61f29dbf HEAD -- otto/declarations.py otto/transitions.py` empty), and `61f29dbf` is an ancestor of `HEAD`, so the reviewed code is exactly the merged correction.

### Pre-existing, unrelated error (not a finding of this change)

`python3 -B -m otto.cli --root dev check` exits 1 with the single line `ERROR skill-packages-current: generated skill packages are missing`. Reproduced **identically** at the base in my own worktree (`cd /tmp/rs2v2-base && python3 -B -m otto.cli --root dev check` → same one-line error, `exit=1`). Pre-existing on `main`; **not** a finding of P2-7.

## Finding-by-finding closure (F1–F5)

| # | Claim | Command / observation at reviewed head | Verdict |
| --- | --- | --- | --- |
| F1 | Both runners commit through `application.apply` | `otto.application.apply is otto.transitions.apply == True`; `run_transition`/`plan` resolve that same function object; `otto.declarations.apply is otto.transitions.apply`. No function-body `from . import application` remains. | **CLOSED** |
| F2 | Permission & resource scope bound, not asserted | `tests.test_p2_6_commit_boundary`: `test_a_policy_revoked_after_planning_is_refused`, `test_an_omitted_or_stale_generation_is_refused`, `test_row_only_authority_refuses_a_mixed_post_before_mutation`, `test_an_out_of_band_edit_is_refused_at_mutation`, `test_two_payloads_under_one_label_are_distinct_intents`, `test_an_ordinary_three_argument_call_uses_a_durable_ledger` — all `ok`. | **CLOSED** |
| F3 | Durable journal / fail closed; identity binds target+payload; every key fenced | Spy above: distinct intents → distinct identity; genuine replay → one identity and one line; `apply(journal=None)`/no root fails closed (`no-journal`, exercised by suite). Declaration path now passes `arguments=_argument_items(args)` and per-item `target`/`payload`. | **CLOSED** |
| F4 | One resolution per selected release gate | `tests.test_p2_6_release_gate.ReleaseGateResolutionTests.test_a_present_provider_that_raises_import_error_once_is_refused` asserts `calls["count"] == 1`, `published is False`, `case == "broken"`; plus unselected-skip / absent / present-without-attribute cases — all `ok`. `otto/release_train.py` is untouched by P2-7. | **CLOSED** |
| F5 | `values` equality; seven dry plans; mismatched head refused; missing trusted state fails closed | `tests.test_p2_6_lifecycle_state`: `ExactHeadEqualityTests` 3/3; `PackagedLifecycleDryPlanTests.test_all_seven_dry_plan_their_own_edits_and_posts_without_writing`, `…test_a_requested_head_that_is_not_the_recorded_head_is_refused`, `…test_an_actor_the_declared_roles_do_not_allow_is_refused` — all `ok`. | **CLOSED** |

## Mandatory attachments — each re-executed

| Attachment | Command / evidence | Verdict |
| --- | --- | --- |
| Authority Map | `tests.test_p2_2_apply_boundary` (`test_the_authority_map_declares_the_first_party_surfaces`, `test_competing_writers_are_refused`, `test_the_same_normalized_name_in_another_home_is_refused`, `test_a_commit_preserves_a_foreign_span`) + `tests.test_p2_3_boards_codec` (`test_the_authority_map_covers_a_board_post_named_by_the_codec`, `test_the_codec_post_effect_commits_once_through_the_same_authority`) + `tests.test_p2_6_commit_boundary` (row-only/mixed-post refusal) — all `ok`. | **PASS** |
| Denial / malformed board | `tests.test_p2_2_apply_boundary.test_an_expired_or_revoked_grant_and_a_stale_holder_are_refused`; `tests.test_p2_3_boards_codec.test_a_shape_violating_post_is_refused_by_the_codec_and_never_reaches_send`, `test_a_declared_body_form_is_enforced_by_the_codec_before_send`; `tests.test_effects.test_failed_or_malformed_get_never_posts_and_preflight_protects_files`; `tests.test_send.test_send_time_recheck_withdrawal_and_wrong_credential_scope` — all `ok`. | **PASS** |
| Stale patch | `tests.test_p2_2_apply_boundary.test_a_stale_patch_is_refused_before_mutation` (`stale-revision`, zero calls, bytes unchanged); `tests.test_p2_6_commit_boundary.test_an_out_of_band_edit_is_refused_at_mutation` (`target-changed`); default three-argument durable-ledger path `test_an_ordinary_three_argument_call_uses_a_durable_ledger` — all `ok`. | **PASS** |
| Lost-acknowledgement / replay | `tests.test_p2_2_apply_boundary` (`test_a_replayed_change_set_is_refused_not_reapplied`, `test_a_crash_between_effects_leaves_no_silent_partial_state`, `test_a_lost_acknowledgement_reconciles_across_restart`); `tests.test_p2_journal_key_scope` (`test_identical_intent_commits_independently_per_workspace`, `test_a_partial_commit_fences_only_its_own_workspace`); `tests.test_send` (`test_lost_acknowledgement_is_recovered_by_lookup_only`, `test_crash_after_post_before_confirmation_store_write`) — all `ok`. | **PASS** |
| Release gate (three loader cases) | `tests.test_p2_2_apply_boundary.ReleaseGateLoaderTests` (`test_an_explicitly_unselected_gate_may_skip`, `test_a_selected_gate_with_a_missing_module_is_refused`, `test_a_present_but_broken_gate_is_refused`); `tests.test_p2_6_release_gate` 5/5; `tests.test_release_train` (`test_publication_refuses_a_declared_gate_with_no_implementation`, `test_a_module_without_the_provider_attribute_is_not_installed`) — all `ok`. | **PASS** |
| `invoke_declared` journal identity | `tests.test_p2_7_declared_change_identity` 4/4 GREEN at head, 4/4 RED at `c937bcb9`; independent spy shows distinct identities/both-applied and replay-reconciles with one log line. | **PASS** |

## Suites re-run (observed totals)

| Command | Result |
| --- | --- |
| `python3 -B -m unittest tests.test_p2_7_declared_change_identity tests.test_p2_6_commit_boundary tests.test_p2_6_lifecycle_state tests.test_p2_6_release_gate` | `Ran 33 tests … OK` |
| `PYTHONPATH=tests:. python3 -B -m unittest tests.test_p2_1_pure_plan tests.test_p2_2_apply_boundary tests.test_p2_journal_key_scope tests.test_p2_3_boards_codec tests.test_p2_4_health_projection tests.test_p2_5_delivery_lifecycle tests.test_release_train tests.test_effects tests.test_send tests.test_builtins tests.test_declarations tests.test_transitions` | `Ran 240 tests in 23.031s … OK` |
| `PYTHONPATH=tests:. python3 -B -m unittest tests.test_p2_2_apply_boundary tests.test_p2_3_boards_codec tests.test_p2_journal_key_scope tests.test_p2_6_commit_boundary tests.test_p2_6_release_gate tests.test_release_train` | `Ran 88 tests in 5.143s … OK` |
| `PYTHONPATH=tests:. python3 -B -m unittest tests.test_declarations_primitives tests.test_declaration_dependent_refresh tests.test_declaration_verified_completion tests.test_pack_transitions tests.test_sw3_guards tests.test_delivery_guards tests.test_grammar` | `Ran 158 tests in 270.174s … OK` |
| `python3 -B -m unittest tests.test_p2_7_declared_change_identity tests.test_p2_6_commit_boundary tests.test_p2_6_lifecycle_state tests.test_p2_6_release_gate tests.test_declarations` | `Ran 58 tests in 10.178s … OK` |

## New blocking finding

None. The declaration path's per-item target/payload are derived from the same resolved inputs the item consumes; `workspace_authority` declares its map over exactly those effect targets, so the added targets are owned by the workspace writer and cannot trigger an `unowned-resource`/`wrong-holder` refusal that previously passed. Builtin effects bind no payload of their own, so `_content_identity(item["bound"])` covers the item's full resolved inputs; combined with the now-bound `arguments`, distinct invocations diverge while one intent keeps one identity.

## What I did not do

No promotion, publication, live write, provider/network call, consumer checkout or repo modification. `RS2`'s single round stays recorded as the round-1 HOLD; this is the uncounted `RS2-verify-2`.

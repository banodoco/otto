# RS2 round 1 — Decision and commit boundary

**Verdict: HOLD. Do not enable live writes.** The focused tests pass, but the packaged declarations and registered transitions still execute effects outside `application.apply()`. Even a direct three-argument call loses its replay history. The tests establish useful component guarantees, not one authorized, durable writer. This consumes the only RS2 round; return the blockers to the orchestrator for correction and disposition, not an automatic second review.

## Review identity and scope

| Item | Exact review boundary |
| --- | --- |
| Reviewer | Independent RS2 reviewer, assigned route `S`; not an author of the reviewed changes. Route is the assignment, not independent verification of a provider binding. |
| Review | `p2-decision-and-commit-boundary`, RS2, round 1 of 1, before first live write (`tasks.md:18,21`). |
| Repository | `banodoco/otto`, `records/p2-decision-and-commit-boundary/rs2-round-1`; clean at intake. |
| Base | Before #907: `6f2cf077`; #951 first parent `133209d2`; reviewed landed HEAD = local `origin/main` = `d6f65ac948bab8f275536519b08db49a9f780f42`. |
| Reviewed change | P2-1 #907 `14322411`; P2-2 #912 `911dd804` and #931 `b1d54a0b`; P2-3 #925 `16348c6b`; P2-4 #949 `40bbcfcd`; P2-5 #951 `719283dd`, `1fbb99ad`, `90eb0a21`, `070423eb`, `201d6195`, `d65ab595` → `d6f65ac9`. |
| Provenance | P2-5 assigned `X` (Bedrock Sonnet); reported execution native on this EC2 host using Modal DeepSeek instead (`p2-5.md:6–11` and assignment). Disclosed deviation, not a finding. |
| Authority | User's read-only review assignment and RS2 row; Lead [ruling](https://github.com/banodoco/otto/issues/176#issuecomment-8038511302) and orchestrator [dispositions](https://github.com/banodoco/otto/issues/176#issuecomment-8040514865) as supplied. Only this verdict and RS2 Progress authorized. No promotion, publication, consumer change or live write. |

## Evidence and method

I read the P2 plan, tasks, inputs and P2-5 evidence, the operating contract (exact proof, preserve checks, review and promotion), review guidance, architecture-consolidation release rulings and qualification criteria, relevant lane brief and RS1 exemplar. I inspected local commit identities and diffs, traced the landed plan, invocation, effect, journal, health, reader and publication paths below, and compared the assertions to the contract in `plan.md:50–54`. Static findings below are source traces, not live reproductions.

From the repository root at the reviewed HEAD:

```sh
PYTHONPATH=tests:. python3 -B -m unittest \
  tests.test_p2_1_pure_plan tests.test_p2_2_apply_boundary \
  tests.test_p2_journal_key_scope tests.test_p2_3_boards_codec \
  tests.test_p2_4_health_projection tests.test_p2_5_delivery_lifecycle \
  tests.test_release_train tests.test_effects tests.test_send \
  tests.test_builtins tests.test_declarations tests.test_transitions
```

**240 tests in 24.374s, OK.** No skips reported. No source, fixture or test changes. No live provider, installed wheel, consumer checkout or deletion branch exercised: this is a landed-source review limited to focused unit tests. The earlier host results below are attributed, not rerun or promoted to candidate parity.

### Mandatory attachments

Here `A` = `tests/test_p2_2_apply_boundary.py`, `B` = `tests/test_p2_3_boards_codec.py`. All named tests below ran in the command above. **Partial** means the named assertion passed but the wider contract is missing, not passed.

| Proof | Landed evidence and exact limit |
| --- | --- |
| Authority Map — **partial** | `A:270–276 test_the_authority_map_declares_the_first_party_surfaces` asserts plan, board and release owner; all three record defaults appear in `otto/application.py:152–155,205–221`. `A:96–110 test_competing_writers_are_refused`, `:112–124 test_the_same_normalized_name_in_another_home_is_refused`, `:144–158 test_a_commit_preserves_a_foreign_span`; `B:131–138 test_the_authority_map_covers_a_board_post_named_by_the_codec`, `:140–167 test_the_codec_post_effect_commits_once_through_the_same_authority`. The latter uses a fixed URL stub, even calling it directly at :150; it does not count sends. Missing: enforcement over actual mixed row/post targets and trusted policy/custody at invocation (1–2). |
| Denial / malformed board — **evidenced at component boundaries** | `A:126–142 test_an_expired_or_revoked_grant_and_a_stale_holder_are_refused` checks expired, revoked, denied and stale holder; `A:96–110` checks granted wrong writer. `B:66–78 test_a_shape_violating_post_is_refused_by_the_codec_and_never_reaches_send` and `:80–85 test_a_declared_body_form_is_enforced_by_the_codec_before_send` assert no delivery. `tests/test_effects.py:620–628 test_failed_or_malformed_get_never_posts_and_preflight_protects_files` checks zero posts and absent file; `tests/test_send.py:386–409 test_send_time_recheck_withdrawal_and_wrong_credential_scope` checks zero sends on denial. Missing: equivalent refusal through the packaged writer before a row changes. |
| Stale patch — **partial** | `A:52–71 test_a_stale_patch_is_refused_before_mutation` advances an explicit SQLite ledger to 1, submits a different transition at 0, checks `stale-revision`, zero calls and unchanged bytes. No proof for changed underlying bytes at unchanged ledger revision or the default three-argument path (3). |
| Lost acknowledgement / replay — **partial** | `A:73–83 test_a_replayed_change_set_is_refused_not_reapplied` returns `reconciled`, not a second write; `:160–191 test_a_crash_between_effects_leaves_no_silent_partial_state` leaves pending and refuses the same intent with `lost-ack`; `:193–206 test_a_lost_acknowledgement_reconciles_across_restart` reopens the database after completion, one call. `tests/test_p2_journal_key_scope.py:38–62 test_identical_intent_commits_independently_per_workspace` and `:64–76 test_a_partial_commit_fences_only_its_own_workspace` cover #931. `tests/test_send.py:177–197 test_lost_acknowledgement_is_recovered_by_lookup_only` and `:248–258 test_crash_after_post_before_confirmation_store_write` show one send after store reopen. Missing: default durable replay and exclusion of another intent while pending (3). |
| Release gate — **three loader cases evidenced; publication proof incomplete** | `A:282–290 test_an_explicitly_unselected_gate_may_skip`, `:292–304 test_a_selected_gate_with_a_missing_module_is_refused`, `:306–318 test_a_present_but_broken_gate_is_refused` check skip, missing and exportless broken respectively. `tests/test_release_train.py:331–338 test_publication_refuses_a_declared_gate_with_no_implementation` asserts `published=False`; `:371–378 test_a_module_without_the_provider_attribute_is_not_installed` asserts a problem, not `published=False`. No first-import failure/no-write sentinel through publication (4). |

Supporting purity: `tests/test_p2_1_pure_plan.py:48–83` covers repeatable plans and no effect; `:118–141` covers check evaluation. `B:173–193` checks removal of both private reaches in Otto, not consumer adoption.

## Findings

### 1. Blocking — the production runners bypass the commit authority

`otto/transitions.py:533–562` sends packaged and authored commands to `invoke_declared`. That function previews and returns a receipt on dry run, then directly calls `eff.apply()` and `reff.apply()` on live runs (`otto/declarations.py:2250–2299,2346–2360`). This is not the `transitions.plan()` path claimed in `p2-5.md:43–49`. Even the registered runner calls `plan` then `effect.apply()` itself (`otto/transitions.py:492–519`). `A:229–250` manually bridges plan to apply in a test, not in either runner.

**Correction:** Have both paths produce the same planned change and use the sole commit authority, including dependent result records and posts. Preserve ordering, confirmation and refusal semantics. Exercise a real packaged row-plus-post invocation on isolated stores: dry run writes nothing; denied, malformed and stale inputs mutate neither target; successful retry does not duplicate either effect.

### 2. Blocking — permission and resource scope are asserted, not independently bound

`otto/application.py:224–253,489–522` accepts a permission string defaulting to `granted`, no trusted policy revision, and a caller-supplied map. Omitting holder or generation skips that comparison even for a grant with explicit custody. `:405–425` stores holder/generation but reads only revision from the key row. `:558–594` checks one key then runs all pending callbacks without comparing their targets to it. The crash test itself uses `plan.md` authority (`A:43–45`) to change `one.md` (`A:160–185`). A map entry is not enforcement.

**Correction:** Bind each effect to its canonical workspace/resource/span/schema and validate all targets before the first mutation. Consume the permission resolver's decision at a trusted policy revision and independently verify required holder/generation against current custody; ordinary non-custodial edits need no lease. Prove omitted/stale generation, revoked policy after planning, foreign target and row-only authority for a mixed post all refuse without effects.

### 3. Blocking — the default journal forgets every call; reservations do not fence the resource

`otto/application.py:525–547,297–307` creates a new in-memory ledger on each call without `journal=`. Even `A:208–218` passes a shared object explicitly. `:405–426` checks pending only for the same identity and advances revision before `:590–618` runs effects and completes. A different intent at the advanced revision can reserve while the first remains unresolved. The check compares a counter, not the planned resource bytes (`otto/transitions.py:187–205`). Identity hashes transition, arguments and effect names/kinds, not bound payload (`otto/application.py:259–277`); two different `write_effect` payloads with the same label (`A:20–32`) can therefore receive the same receipt.

**Correction:** Resolve a shared durable ledger internally or refuse when unavailable. Fence each affected key through completion or explicit recovery, verify the planned resource revision at mutation, and bind durable intent to target and payload while excluding probe status. Test two ordinary three-argument calls, reopen after a crash, competing distinct intent during pending, out-of-band edits and different payloads under one label.

### 4. Blocking — a failed required gate can be resolved twice in one publication

`otto/release_train.py:377–402,413–424` permits only explicit nonselection to skip and distinguishes absent from broken imports. But `:428–433,491–495` reduces the first resolution to `.gate`; `None` triggers a second resolution. A provider failing its first import and succeeding on the second can lose the original refusal and contribute no problem to `published` (`:497–508`). Stable failures refuse, but the text calls both cases uninstalled and discards the detail. The exportless fixture does not test this path.

**Correction:** Resolve once per selected gate, retain the case and diagnostic, and stop publication on that failure. Exercise a present provider raising `ImportError` once, permanent breakage and absence through `publish`; assert one resolution, visible reason, false publication and zero writes. Keep the explicit nonselection control.

### 5. Blocking — seven declarations are discoverable, not proven usable replacements

`tests/test_p2_5_delivery_lifecycle.py:66–85,93–166` uses a generic workspace already selecting `packaged:software` and checks structure/resolution. For example `templates/delivery/transitions/task-accept.toml:57–83` needs `state.head` and `board.repository/number`. The packaged reader supplies project/evidence, dispatch authority and command-specific policy (`otto/software_lifecycle.py:397–439,464–465,537–555,568–569,654–671`); `task-accept` is not a policy command and those top-level values are absent on that path. The head check is membership in either value, not equality of requested and verified heads (`otto/builtins.py:329–341`). A present `landing` field is not a fast-forward receipt. With no `run`, `board-comment` selects plain `comment_issue` (`otto/builtins.py:482–489,695–698`), not proof of RESERVATION/RELEASE/MERGED envelopes or `reply_to` edges.

`p2-5.md:288–318` reports seven deterministic `otto/dev` refusals, not successful effect parity. `:188–228` records identical failing Astrid suites (6 failures, 236 errors), dangling call sites after deletion and no passing proof branch. The actual deletion belongs to Astrid adoption; the throwaway deletability proof still belongs to P2 (`plan.md:52`; release master:89). `:181–186` explicitly claims **no** live `2nd-RM@6f79e4fb` parity. I found no pin-labelled fixture in `tests/`; the generic fixture is shape evidence only. The live check is waived for this merge and carried to the Owner venue at `R`, not counted as passed or itself a blocker here.

**Correction:** Supply the required trusted state through the existing reader/bindings and prove all seven successful dry plans plus mismatched-head refusal. Compare row, envelope, reply and verified promotion behavior on the unchanged Astrid pin and an adapted throwaway deletion branch. Leave actual consumer deletion and promotion to the authorized adopter. Attach fixture provenance and the deferred Owner-venue result separately.

### 6. Nonblocking — the fallback is bounded, but its regression proof is mostly external

`070423eb` is 78 lines touched in `otto/declarations.py` (+61/−17) and +6/−2 in `otto/transitions.py`. `otto/transitions.py:533–562` offers fallback only on the packed branch; `otto/declarations.py:1427–1452,1550–1560,2045–2051` overlays workspace rules last. This is registry composition, not a new engine or per-consumer branch. `tests/test_declarations.py:577–591 test_unknown_rule_and_wrong_shapes_refuse_before_writes` preserves unknown authored-rule refusal. The specific empty-registry and `workspace.nowhere` controls are prior throwaway evidence (`p2-5.md:320–342`), not rerun here. The broad catch at `:1437–1441` and repeated registry loads needlessly complicate failure handling.

**Correction:** Reuse one resolved registry for validation and execution, surface load failures, and retain focused controls for missing packaged reader, workspace override and unknown authored rule. Preserve the builtin contract. The #951 first-parent diff changes neither `dev/otto.toml` nor `otto/effects.py`; across `6f2cf077..d6f65ac9` the only hunk in the two pinned test files is `test_builtins.py:5`. `tests/test_builtins.py:527–532` and `tests/test_declarations.py:769–785` are unchanged and ran. The latter checks builtin delegation, not seven successful lifecycle invocations.

### 7. Nonblocking — #949 `Finding(str)` works as a message, not structured identity

`otto/health.py:506–537,2533–2544` preserves structured attributes through the single `checks.evaluate` pass. `tests/test_p2_4_health_projection.py:80–100,109–135` compares projected fields and substitutes a canary registry. No second health engine is needed. String equality omits scope, severity, evidence and responsible role, and attributes are assignable independently of the rendered string.

**Correction:** Keep the message adapter for now; use `to_dict()` for structured comparisons, not string equality or set membership. Add a same-text/different-evidence projection control before using findings for deduplication. This does not block the write boundary.

# TD-3 — claim, accept and release

## First-pass interface map (amended GO)

Base: `79e418f8217bf9a0d0bb01b69b138f4d62112a7f`. Holder transitions-dispatch-TD-3; same conversation/reservation, route X Extra High. [Amended GO 7635634502](https://github.com/banodoco/otto/issues/177#issuecomment-7635634502), [Lead disposition 7635208294](https://github.com/banodoco/otto/issues/177#issuecomment-7635208294). Prior stops 7620128708, 7629350924 and 7635175927.

| Requirement | Writable consumer interface / existing boundary |
| --- | --- |
| Claim/readiness, source/authority, closed board, aggregate refusals | dispatch_commands.py registered DT predicates over dispatch.snapshot and canonical actor resolver; no new state reader. |
| Worker claim including cross-route/pool race and unknown POST, exact replay | dispatch_commands.py composes evaluate_admission, commit_admission, and exact receipt reconciliation; existing public CapacityStore/TaskGuard. |
| Chatless claim, competing with worker claim | dispatch_commands.py prepares typed HB effect then guard.register_chatless and applies under same lock; use existing safe-send receipt. |
| Claim note (166), note reference in generated progress | claim preparation in dispatch_admission.py, shared render/read in dispatch_ports.py, chatless registration; command supplies projection text/link for registered workspace progress effect. Closed typed payload unchanged. Inventory correction as ruled. |
| Release including removed row, full notes, same-head distinct attempts, transfer | dispatch_commands.py prepares exact checked RELEASE, uses release_event_id, verify_release or verify_transfer, observe_releases and existing HB reconciliation. Successor uses ordinary claim/admission. |
| Acceptance, exact run and holder chain, alternate/forward/repaired proof, inherited red, residual claims and known-red | dispatch_decisions.py and ProofPort / DecisionAuthorityPort consumer adapters with exact registered authority/evidence, existing known-red adapter; command-specific config validation and DT guard registration. |
| Per-repository promotion, preflight before write, partial and lost results | dispatch_commands.py and PromotionPort workspace effect adapter, PromotionTarget, verify_acceptance, recover_acceptance, observe_acceptances; existing exact HB closure. No Git implementation or runner edits. |
| Stranded no-effect retirement, stale authority, restart | One public TaskGuard retirement operation plus necessary acceptance record observation/validation in dispatch_capacity.py under amended reservation; command decision adapter, fresh exact promotion/post no-effect readback, preserved audit. Ordinary guarded release follows; never invent MERGED. [Lead 7633030974](https://github.com/banodoco/otto/issues/174#issuecomment-7633030974), [landing 7634678939](https://github.com/banodoco/otto/issues/174#issuecomment-7634678939). |
| Actual command entry, dry-run, configuration, receipts and proof | Package TOML templates, DT invoke through registered consumer rules, dispatch_config.py command decision and bindings only, own tests and fixtures, Commands/Recorded decisions doc subsections. No legacy callback or generic engine change. |

The initial implementation in this pass binds the complete note to the actual HB request before hashing, reads the typed portion strictly, checks the chatless prepared body against the authoritative card note, and corrects inventory test 166 per [7631518079](https://github.com/banodoco/otto/issues/177#issuecomment-7631518079). No-note bytes and no-note operation fingerprints remain unchanged. Other command and retirement implementation and proof are outstanding at this intermediate commit, not READY-PROOF.

Local preflight: `timeout 10 git ls-remote https://github.com/banodoco/otto.git HEAD` exit 128 (Could not resolve host github.com). Connector-only. Focused Python suites and otto check NOT RUN at this stage.

Retirement implementation: exact guarded `retire_acceptance` uses the existing recovery and held-read coverage, closed recorded authority subject including original record digest and relevant store identity/generation/revision map, per-ref positive no-effect ConfirmedResult and exact never-permitted-post evidence via trusted registered ports; CAS retains the immutable request and audit, resolves the fence without changing held custody. No-effect retirement refuses previously confirmed or closure-authorized records and cannot authorize a second acceptance for the same attempt. An ordinary release still requires its own stop evidence. Tests and command wiring pending.

## Source-case interface map — amended GO #2

Resume from 12af5c4f3f93041b2c2b846b0e3fe73e79eb36c5; merge 9e8ce1d65a097bf31e9436c2b02c58e01d3df8e4 has both that head and the specified main a690478b8f982318327ef8f90cbfb07e230fecfe as parents. Main had subsequently advanced to ec625a619b7629cf4f789acaed1b260556d5cb50 (two more records-only commits); the specifically directed parent is preserved. [Amended GO #2](https://github.com/banodoco/otto/issues/177#issuecomment-7636314207) / [Lead 114](https://github.com/banodoco/otto/issues/177#issuecomment-7636116896).

Every row maps to a planned consumer symbol in the new dispatch_commands.py, dispatch_decisions.py or three named port adapters, and/or an existing public boundary called without editing it. Case 114, case 166, and retirement alone have the three amended shared reservations. Prior holder evidence must be explicitly adopted/referenced by a current valid held proof; earlier evidence and independent per-repo receipts are never a replacement for the current custody attempt. No additional unreserved shared-file edit identified in this mapping. Review-start/task-close remain their existing separate commands; do not reimplement them. A named external workspace registration is an input contract, not an edit to a workspace or a substitute success callback.

| Source case | Retained operation | Planned symbol(s) | File boundary |
| --- | --- | --- | --- |
| 59 — `test_claim_accepts_an_open_card_with_a_note` | claim | claim_plan; reservation_note; claim_effects | Inside command/decision/consumer adapter files; call existing shared APIs unchanged |
| 60 — `test_an_open_note_naming_a_merge_without_the_dash_names_the_dash` | claim | claim_plan; readiness via snapshot (legacy punctuation excluded) | Inside command/decision/consumer adapter files; call existing shared APIs unchanged |
| 62 — `test_claim_still_refuses_an_open_cell_that_records_a_merge` | claim | claim_plan; terminal lifecycle check | Inside command/decision/consumer adapter files; call existing shared APIs unchanged |
| 106 — `test_a_board_reservation_progress_no_longer_names_is_released_then_claimed_by_progress_holder` | release then claim | release_plan; verify_release; claim_plan | Inside command/decision/consumer adapter files; call existing shared APIs unchanged |
| 112 — `test_deployer_claims_only_its_plans_cards_and_cannot_start_a_review` | claim/accept | claim_plan; accept_plan; scoped actor bindings and declared review work refusal (review-start remains outside command) | Inside command/decision/consumer adapter files; call existing shared APIs unchanged |
| 114 — `test_orchestrator_claims_a_deployer_plan_card_only_as_its_own_holder` | claim (self) | claim_plan; TaskGuard.register_chatless scoped self-claim clause (newly reserved) | Inside expressly amended chatless authority reservation; other guard behavior unchanged |
| 115 — `test_deployer_line_for_other_plans_leaves_this_plan_with_the_orchestrator` | claim | claim_plan; canonical card.dispatcher binding | Inside command/decision/consumer adapter files; call existing shared APIs unchanged |
| 116 — `test_accept_fast_forwards_closes_and_replies_to_the_reservation` | accept | accept_plan; acceptance_effects; verify_acceptance; checked MERGED | Inside command/decision/consumer adapter files; call existing shared APIs unchanged |
| 117 — `test_accept_is_allowed_to_the_orchestrator_and_refuses_other_sessions` | accept | accept_plan; canonical proof_decider | Inside command/decision/consumer adapter files; call existing shared APIs unchanged |
| 118 — `test_accept_refuses_when_behind_and_when_another_card_moved_the_branch_first` | accept | accept_plan; PromotionPort.select and preflight; verify_acceptance | Inside command/decision/consumer adapter files; call existing shared APIs unchanged |
| 119 — `test_accept_refuses_a_red_or_missing_run_and_a_wrong_tip` | accept | accept_plan; exact_run; no_new_failures_subject | Inside command/decision/consumer adapter files; call existing shared APIs unchanged |
| 120 — `test_accept_takes_a_run_on_a_proof_only_child_the_ready_proof_names` | accept | accept_plan; ProofPortAdapter.proof/run exact proof-only child/source attestation | Inside command/decision/consumer adapter files; call existing shared APIs unchanged |
| 121 — `test_accept_lists_a_red_run_and_claims_left_together_each_with_who_acts` | accept | accept_plan; typed gate findings including proof-result and claims | Inside command/decision/consumer adapter files; call existing shared APIs unchanged |
| 122 — `test_accept_takes_an_earlier_holders_proof_the_current_holder_or_orchestrator_accepts` | accept | accept_plan; holder-chain match_decision; current holder adoption of prior exact proof evidence | Inside command/decision/consumer adapter files; call existing shared APIs unchanged |
| 123 — `test_accept_takes_a_green_run_on_the_forward_merge_of_the_proof_onto_the_moved_plan_head` | accept | accept_plan; forward_subject and per-repo promotion | Inside command/decision/consumer adapter files; call existing shared APIs unchanged |
| 124 — `test_accept_takes_a_forward_merge_while_the_task_branch_holds_a_misordered_merge_of_the_tip` | accept | accept_plan; forward_subject checks named forward ancestry | Inside command/decision/consumer adapter files; call existing shared APIs unchanged |
| 125 — `test_accept_takes_a_red_proof_the_orchestrators_forward_merge_repaired` | accept | accept_plan; forward_subject and green repaired run | Inside command/decision/consumer adapter files; call existing shared APIs unchanged |
| 126 — `test_accept_takes_a_proof_run_on_another_commit_the_orchestrators_forward_merge_repaired` | accept | accept_plan; forward_subject exact alternate run | Inside command/decision/consumer adapter files; call existing shared APIs unchanged |
| 129 — `test_accept_takes_a_red_forward_merge_run_ruled_with_no_new_failures_by_id` | accept | accept_plan; forward_subject + no_new_failures_subject | Inside command/decision/consumer adapter files; call existing shared APIs unchanged |
| 130 — `test_accept_refuses_a_forward_merge_run_from_another_workflow` | accept | accept_plan; exact_run and forward-proof decision | Inside command/decision/consumer adapter files; call existing shared APIs unchanged |
| 131 — `test_accept_takes_a_forward_merge_run_from_another_workflow_the_ruling_names` | accept | accept_plan; exact forward-proof named workflow | Inside command/decision/consumer adapter files; call existing shared APIs unchanged |
| 132 — `test_accept_refuses_a_forward_merge_whose_second_parent_is_not_the_proven_tip` | accept | accept_plan; forward_subject strict parents | Inside command/decision/consumer adapter files; call existing shared APIs unchanged |
| 134 — `test_accept_claims_left_needs_none_a_listed_phrase_or_a_ruling` | accept | accept_plan; declared claims policy or claims-carried | Inside command/decision/consumer adapter files; call existing shared APIs unchanged |
| 135 — `test_accept_takes_a_red_run_the_orchestrator_ruled_has_no_new_failures_by_id` | accept | accept_plan; no_new_failures_subject and match_decision | Inside command/decision/consumer adapter files; call existing shared APIs unchanged |
| 136 — `test_accept_reads_a_ready_proof_whose_tests_and_claims_left_follow_on_later_lines` | accept | accept_plan; typed ProofPortAdapter.proof (legacy multiline syntax excluded) | Inside command/decision/consumer adapter files; call existing shared APIs unchanged |
| 137 — `test_accept_reads_claims_left_that_start_on_the_next_line` | accept | accept_plan; typed claims field (legacy multiline syntax excluded) | Inside command/decision/consumer adapter files; call existing shared APIs unchanged |
| 138 — `test_accept_reads_a_ready_proof_that_names_its_card_first_and_ends_the_sha_sentence` | accept | accept_plan; exact typed proof identity (legacy punctuation excluded) | Inside command/decision/consumer adapter files; call existing shared APIs unchanged |
| 139 — `test_accept_reads_claims_left_on_their_line_and_not_the_line_under_it` | accept | accept_plan; claims_digest of exact typed list | Inside command/decision/consumer adapter files; call existing shared APIs unchanged |
| 140 — `test_accept_refuses_a_ready_proof_that_names_another_card_first` | accept | accept_plan; proof task/attempt identity | Inside command/decision/consumer adapter files; call existing shared APIs unchanged |
| 141 — `test_accept_takes_an_exact_proof_with_another_run_label_or_the_branch_in_another_case` | accept | accept_plan; exact normalized refs from trusted adapter (legacy aliases outside strict form) | Inside command/decision/consumer adapter files; call existing shared APIs unchanged |
| 142 — `test_accept_takes_a_claims_left_phrase_the_lane_brief_lists` | accept | accept_plan; workspace declared claims policy | Inside command/decision/consumer adapter files; call existing shared APIs unchanged |
| 143 — `test_accept_refuses_while_a_review_stop_is_open` | accept | accept_plan; current proof and review readiness checks | Inside command/decision/consumer adapter files; call existing shared APIs unchanged |
| 144 — `test_accept_completes_a_pushed_but_not_closed_card_on_rerun` | accept recovery | acceptance_effects; recover_acceptance; readback and original effect | Inside command/decision/consumer adapter files; call existing shared APIs unchanged |
| 145 — `test_accept_refuses_a_released_holder_that_progress_still_names` | accept | accept_plan; current held proof not stale row | Inside command/decision/consumer adapter files; call existing shared APIs unchanged |
| 146 — `test_accept_rerun_posts_a_merged_reply_that_failed_after_the_record` | accept recovery | acceptance_effects; recover_acceptance; same HB safe-send effect | Inside command/decision/consumer adapter files; call existing shared APIs unchanged |
| 147 — `test_accept_with_a_ruling_keeps_long_claims_left_out_of_the_progress_cell` | accept | accept_plan; claims-carried; generated projection receipt | Inside command/decision/consumer adapter files; call existing shared APIs unchanged |
| 148 — `test_accept_closes_a_two_repository_card_with_one_ready_proof_per_repository` | accept | accept_plan; one receipt per repository via ProofPortAdapter.proof and exact current proof references | Inside command/decision/consumer adapter files; call existing shared APIs unchanged |
| 149 — `test_accept_lands_each_repository_of_a_two_repository_card_on_its_own_forward_merge` | accept | accept_plan; per-repo forward_subject/PromotionPort and exact independent receipt refs | Inside command/decision/consumer adapter files; call existing shared APIs unchanged |
| 152 — `test_accept_says_when_this_session_cannot_push_the_plan_branch` | accept | acceptance_effects; PromotionPort.prepare preflight and typed gate | Inside command/decision/consumer adapter files; call existing shared APIs unchanged |
| 154 — `test_accept_takes_a_ruling_that_replies_by_the_proof_comment_id` | accept | accept_plan; DecisionAuthorityPort lookup exact proof reference (native aliases resolved by registered adapter) | Inside command/decision/consumer adapter files; call existing shared APIs unchanged |
| 156 — `test_lane_without_a_deployer_line_keeps_the_manager_guards` | claim/accept/release | claim_plan; accept_plan; release_plan use declared card roles | Inside command/decision/consumer adapter files; call existing shared APIs unchanged |
| 157 — `test_a_deployer_named_session_on_a_manager_line_is_not_a_manager` | claim/accept/release | same canonical actor scope and generation checks | Inside command/decision/consumer adapter files; call existing shared APIs unchanged |
| 158 — `test_two_overlapping_claims_give_one_winner_and_cite_the_board_reservation` | claim | claim_effects; commit_admission and register_chatless shared TaskRef guard | Inside command/decision/consumer adapter files; call existing shared APIs unchanged |
| 161 — `test_a_released_holder_can_claim_the_card_again` | claim | claim_plan; current released state and fresh admission | Inside command/decision/consumer adapter files; call existing shared APIs unchanged |
| 162 — `test_two_holders_released_at_the_same_head_each_get_a_release` | release | release_plan; release_event_id bound to attempt | Inside command/decision/consumer adapter files; call existing shared APIs unchanged |
| 163 — `test_release_returns_a_held_card_to_ready_with_its_head_posted` | release | release_effects; exact stop evidence, shared state | Inside command/decision/consumer adapter files; call existing shared APIs unchanged |
| 164 — `test_release_keeps_the_notes_written_after_the_holder` | release | release_plan; retain exact notes and existing state.notes | Inside command/decision/consumer adapter files; call existing shared APIs unchanged |
| 165 — `test_release_moves_notes_too_long_for_the_cell_onto_the_release_post` | release | release_plan; typed release notes and generated projection reference | Inside command/decision/consumer adapter files; call existing shared APIs unchanged |
| 166 — `test_claim_moves_notes_too_long_for_the_cell_onto_the_reservation_post` | claim | reservation_note; checked_post_spec; render_dispatch_body; read_wire_payload; register_chatless; projection (amended files) | Inside amended note reservation + inventory; projection in command adapter |
| 167 — `test_release_frees_a_card_held_only_by_its_board_reservation` | release | release_plan; actual board reservation state; verify_release | Inside command/decision/consumer adapter files; call existing shared APIs unchanged |
| 168 — `test_release_of_a_reservation_only_stale_hold_unblocks_accept` | release then accept | release_plan; verify_release; current valid custody and holder-chain decision in accept_plan, original evidence retained | Inside command/decision/consumer adapter files; call existing shared APIs unchanged |
| 169 — `test_release_frees_a_reservation_whose_row_no_longer_exists` | release | release_plan; removed-row state and verify_release (no row projection) | Inside command/decision/consumer adapter files; call existing shared APIs unchanged |
| 170 — `test_release_refuses_an_unlisted_session_a_closed_card_and_a_multiline_reason` | release | release_plan; aggregate authority/lifecycle/reason refusals | Inside command/decision/consumer adapter files; call existing shared APIs unchanged |
| 189 — `test_accept_review_dependency_uses_verdict_not_merge` | accept | accept_plan; shared readiness and registered review evidence | Inside command/decision/consumer adapter files; call existing shared APIs unchanged |



## Amended GO #2 — implementation and proof handoff

The implementation following the completed 54-case map consumes the existing shared snapshot, admission, custody and safe-send boundaries through the three declared task commands and registered exact decision adapters. It does not change the generic transition engine, runner, Git provider implementation, live workspace adapters, or project task rows.

- Case 114: one narrowly extended chatless sender clause requires the actual current scoped orchestrator binding, the card's bound proof decider, authenticated sender, exact same actor/subject/holder, and the original custody/receipt checks. Ordinary dispatcher authority is unchanged. The command fixture exercises the same dispatcher-owned card for the accepted self-claim and refused other-holder claim, stale generation and foreign scope, occupied custody and replay; the actual reducer supplies resulting state. Direct guard refusal cases also check the scoped binding.
- Case 166: the complete note is appended to the canonical reservation body before send identity and digest are computed. Worker admission, checked chatless registration, and the shared wire reader use the same rendering/typed parser. The typed fields and no-note formatting remain unchanged. The projection references the original reservation rather than truncating the note; the authorized inventory row is corrected.
- Retirement: one public `TaskGuard.retire_acceptance` operation revalidates the original intent, current actor/attempt, fresh registered coverage and exact relevant store revisions, the recorded current orchestrator decision, and affirmative per-ref and post no-effect readbacks. The immutable request/receipt/audit remain in the existing index; retirement resolves only that acceptance fence and does not fabricate a closure. A subsequent ordinary guarded release still requires its own stop evidence. Tests cover restart, original audit identity, replay, stale/revoked/expired authority and partial, unknown and confirmed effect refusals.
- Acceptance: current held proof, explicit earlier-holder transfer/adoption, exact per-repository independent proof/run receipts, closed exact-subject decisions, all-effect preflight, individual promotion readbacks, original HB request recovery and final guarded closure. Claims-left handling and known-red use typed evidence and the existing register boundary. Reconciliation never grants a second first POST. Release/transfer uses existing guarded paths, including retained board custody after row removal.
- Tests: all 54 pinned source selector names under ImportedBehaviorTests, C01–C07 and D01–D06, including the shared reader's actual D05 fixture; focused case 114, case 166, retirement and additional command binding tests. The command tests invoke the real declared transition entry point against fixture-only external ports and the actual temporary durable stores and reader. These are authored tests, not observed passing results.

### Exact proof status

| Command / check | Result |
| --- | --- |
| `timeout 10 git ls-remote https://github.com/banodoco/otto.git HEAD` | exit 128, DNS: Could not resolve host github.com; no local checkout found. |
| `python3 -m unittest discover -s tests -p test_dispatch_commands.py` | NOT RUN — exact checkout unavailable. |
| `python3 -m unittest discover -s tests -p test_dispatch_decisions.py` | NOT RUN — exact checkout unavailable. |
| `python3 -m unittest discover -s tests -p test_dispatch_config.py` | NOT RUN — exact checkout unavailable. |
| `otto check` in `dev/` | NOT RUN — exact checkout unavailable. |
| Connector compare against required main parent a690478b8f982318327ef8f90cbfb07e230fecfe | Ahead 13, behind 0 at implementation head ad13c915fe3aa3a75814a75ddf42f8c7d2d6dbd5; 15 changed paths, all within the original card or expressly amended reservations/inventory correction. |
| Connector exact source/evidence selector comparison | 54/54 mapped and authored; zero missing or extra ImportedBehaviorTests selectors. C01–C07 and D01–D06 all present. |
| Connector push workflow lookup at implementation head | No push workflow runs returned. |

Implementation head before this evidence-only update: `ad13c915fe3aa3a75814a75ddf42f8c7d2d6dbd5`. The final pushed head is recorded on the project board; no runtime-tested head exists. The dispatcher must run all four exact checks on the final pushed head and merged head and resolve any test/implementation failures before treating this card as proved. Static inspection and selector presence alone are not runtime parity or acceptance proof.

No live task operation was executed. No new branch, PR, rebase, force-push, or independent reviewer. Only the required main-record merge was made to the existing task branch.


## Bounded dispatcher-RED correction

Base: `9f806bba2df40bd68181fad94612b68f50950399`. [Lead reproduction and disposition 7637532027](https://github.com/banodoco/otto/issues/177#issuecomment-7637532027), replying to prior READY-PROOF 7637487007.

Only the two specified causes are corrected: the adopted-proof fixture time is 11:00 UTC (equal to the generated-post fixture time; existing increasing native IDs retain causal order), and the two command decision-kind diagnostics explicitly name `resolver` and `allowed_gate_ids`. No production event timestamp, reducer, guard, reader, authority, send/retry behavior, or test assertion changed.

| Exact command | Author rerun on correction | Dispatcher/Lead reproduction on base 9f806bb | Lead minimal disposable-copy check |
| --- | --- | --- | --- |
| `python3 -m unittest discover -s tests -p test_dispatch_commands.py` | NOT RUN; no exit/count | 67 run, 2 failures (65/67) | 67/67 passed |
| `python3 -m unittest discover -s tests -p test_dispatch_decisions.py` | NOT RUN; no exit/count | 7 run, 1 failure (6/7) | 7/7 passed |
| `python3 -m unittest discover -s tests -p test_dispatch_config.py` | NOT RUN; no exit/count | 21 run, 1 failure (20/21) | 21/21 passed |
| `otto skills build` in `dev/` | NOT RUN; no exit | Not supplied for this correction | Not supplied |
| `otto check` in `dev/` | NOT RUN; no exit | Not supplied for this correction | Not supplied |

Author access preflight: `timeout 10 git ls-remote https://github.com/banodoco/otto.git HEAD` exit 128 (Could not resolve host github.com). No exact checkout available and no local `otto` executable. Connector listed no push workflow runs on the base, and the repository's two available Actions artifacts were SARIF reports for a different commit, not a checkout. The Lead's 95/95 is a separate disposable-copy result, not a runtime test of the pushed correction.

Final pushed head is recorded in the accompanying board reply (the containing commit cannot name its own SHA). Author runtime-tested head: none. Verified main for dispatcher integration: `42a4293161c66803e691844b963faa609f83b8f6`; dispatcher must prove the exact corrected head and its merged-with-main head, retaining the existing branch merge. Integrated tested head: none as of this author handoff; no merge authorized before green. All prior proof claims remain subject to that proof.

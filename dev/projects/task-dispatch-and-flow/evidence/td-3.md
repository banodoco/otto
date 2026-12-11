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

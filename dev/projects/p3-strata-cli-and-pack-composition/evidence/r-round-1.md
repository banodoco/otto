# P3 closing review R — round 1

**HOLD.** `r-reviewer`, independent of the authors, route S, rounds used: **1 of 1**. Escalate the blocking cards to the orchestrator. No further review round remains.

**Receipt.** HEAD and `origin/main` both `cf51125bd3c41a6b005280892f550dfa65c4d96f`, tree `f7caac02793f6cb95e28bb6dfbfc831d28f1f864`, source distribution `banodoco-otto` version `0.8.0`, `dev/otto.toml` SHA-256 `17fc8e531c5b060ea577231e89965d9a1e8ed3212e0cb40c617c5729c6076d4b`. Scope: integrated P3 through #1262, Completion 1–6, prior findings and adoption evidence. I used the project-linked `dev/technical-philosophy.md` §2; `guidance/technical-philosophy.md` is absent. This is not an installed-wheel, live-host, publication or consumer-adoption receipt.

## Landing and verification

First-parent `git log`, `git show` and merge-to-first-parent changes confirm the recorded landings, not all the claimed outcomes:

| Card | Merged PR and main SHA | Integrated result |
| --- | --- | --- |
| P3-1 | #819 `7a830770` | Inventory and graph ratchet, not a zero-debt gate |
| P3-2 | #885 `d3d7101b`, #1011 `9bc07de8` | Exit helper and CLI package; flag map `ce4b3559` in #861, blast radius #857, emitter map #865 |
| P3-3 | #1032 `1d09d2c8`, #1035 `dcaff114` | One `runtime.lanes` and lifted models |
| P3-4 | #1049 `2d554ffb`, #1059 `acb2564b` | Dispatch outcome migration and pack relocation; retain RS3's accepted diagnostic projection distinction |
| P3-4a | #1065 `d97eba0f` | Pack-declared templates; recorded T1 controls pass |
| P3-5 | #1066 `b4d8def2` | Shipped brief roles moved to guidance; permission policy remains trusted |

F1a–o in order: #1143, #1153, #1162, #1167, #1183, #1184, #1186, #1189, #1193, #1233, #1245, #1250, #1251, #1255, #1262. These moved lifecycle, guards, flow, board vocabulary/codec/readers, packaged rules, dispatch, guidance, navigation, boards, runtime, workspace and engine dependencies. The last merge reduced the **counted** protected membership from eight to zero. Findings 1–2 explain why this does not close F1.

F2 #1084, F3 #1126, F4 #1127, F5 #1076, F6+7 #1086, F8 #1136, F9/FT1 #1080 and F10 #1075 are all on the first-parent chain. F3's requested-root filtering works; both vendored marketing roots also showed no board/runtime verbs. F7 binds append, seed destination and seed bytes. F10 carries the trusted rename through packaged policy, fences and mutation with rank checks. FT1 fixes B1 (declared default), N1/F9 (declared escalation and shared board-read override) and N4 (order is not rank). B2's role-table distinction landed, but the boards description regressed. N2/N3 remain P5-4 work. No runtime relocation or runtime qualification is credited.

Fresh checks, all green:

- `python3 -m unittest tests.test_strata_dag -v` — 15 tests. Both `BASELINE_CORE_PATH_SCC_MEMBERS` and `BASELINE_CLI_IMPORTS` are empty. Lazy edges are collected and new/stale violations rejected, not all violations forbidden.
- 52 tests across `test_p3_ft1_role_neutrality`, `test_p3_f10_packaged_policy_rename`, `test_cli_pack_help`, `test_cli_flag_allowlist`, `test_cli_noun_extraction`.
- 67 tests across `test_pack_templates`, `test_first_party_packs` production-root and round-trip classes, `test_executable_prose_floor`, `test_cli_exit_codes`, `test_cli_output_emitter`, `test_p3_5_core_de_bleed`.
- `tests.test_p3_4a_consumer_replay` input and replay classes plus `PreviewTests.test_every_preview_shape_is_the_recorded_one_under_both_readings` — 8 tests. **Both `2c444949` and `31249c4d` pass** against PK-5b `b98bd550` and this conversion, including starter hashes, guidance, overrides, as-declared, direct-pin and both legacy preview cases. These are vendored inputs, not executions of the historical releases or live consumer clones.

## Finding 1. Count the package root and remove the second composition root

**Outcome:** One bootstrap boundary and genuinely acyclic protected imports. **Route:** X. **Scope:** F1j–o, `otto/__init__.py`, seam accessors and graph collector. **Depends on:** #1262. **Blocks:** yes, Completion 1.

`tests/test_strata_dag.py:259–273,291–298` omits bare `otto` and ignores one-component import targets. `otto/__init__.py:5–116` now uses that exemption to import providers and six engine modules. `otto/core/engine_seams.py:174–182` imports `otto` to trigger that wiring. Even without implicit package edges, `templates.py:29 → otto → templates` is a cycle. Adding the actual root to the collector's module map in memory and running its Tarjan algorithm on explicit edges alone found a **20-module SCC** containing `otto`, `otto.checks` and `otto.templates`. The passing test describes a smaller graph than the code runs.

**Focused proof:** Include explicit root imports, including bare function-body imports, without fabricating implicit parent cycles. Reject a second wiring root and a lazy root-mediated cycle. Require zero protected SCCs on the complete graph; exercise isolated library entry points after moving wiring to bootstrap.

## Finding 2. Close the allowlist, not just the SCC membership set

**Outcome:** Enforce §2 on eager and lazy imports. **Route:** X. **Scope:** F1, `tests/test_strata_dag.py:154–164,238–246,528–557,674–726` and offending imports. **Depends on:** finding 1 and the CLI/pack extractions below. **Blocks:** yes, Completion 1.

The green equality checks still admit **36 illegal eager and 54 illegal lazy-only pairs**. Examples: CLI → guidance, templates → Git, and `otto/packs/delivery/dispatch_types.py:208` → sibling `boards.health`. The test also grants bootstrap privileges to flat modules including `pulse` and treats any pack import of an allowed stratum as public. The named side SCCs are separate from these violations; deferring runtime does not waive the allowlist.

**Focused proof:** Empty both illegal-edge sets and outside CLI importers. Negative controls must reject a second privileged module, private pack reach, undeclared sibling access and lazy backedges. Keep exact side-component inventories and owners without reclassifying violations away.

## Finding 3. Make PK-S the only selection and activation path

**Outcome:** No provider activation before selection or after removal; correct B2 documentation. **Route:** X. **Scope:** F5/FT1, inventory, bootstrap, templates, brief roles and pack headers. **Depends on:** #1076, #1080, #1086. **Blocks:** yes, Completion 3.

`inventory.py:520–591` fixes production wheel lookup. But `runtime/context.py:179–205` independently walks wheel directories, adds caller roots and overwrites roles by ID without PK-S filters or conflict resolution. `templates.py:1601–1678` also constructs its own wheel/local selections and merges catalogues, albeit using the shared composer. One manifest parser is not one selection path. A fresh `import otto.cli` loaded 16 `otto.packs.*` modules before any workspace was supplied, including guidance and delivery. `cli/__init__.py:62–65` and `bootstrap/command_tree.py:17` import guidance eagerly; `packs/guidance/workstreams.py:581–591` registers behavior on import. `packs/boards/pack.toml:5–9` still claims no import behavior and a direct brief import, but `comms_inbox.py:498–510` registers on import and `views.py:66–67` now calls the root shim.

**Focused proof:** Feed effective PK-S contributions to all readers, distinguishing discovery from activation. In checkout and installed wheel, exercise each family through ordinary callers, partial selections, conflicts, required packs, tamper and removal. Check provider absence and retired behavior as well as digests and foreign bytes, including successive workspaces in one process. Align both headers with the actual boundary.

## Finding 4. Carry a selected third-party template through real creation

**Outcome:** A local or Git template can create a fresh workspace that reopens and upgrades. **Route:** X. **Scope:** F6, CLI `new`, `bootstrap/workspace_setup.py:406–455`, template presets and tests. **Depends on:** finding 3. **Blocks:** yes, Completion 3 and 6.

`cli/__init__.py:2397–2409` passes no source selection to workspace creation. `create_workspace` refuses existing targets and calls `compose_selections(target, ())`, so the requested template can only come from the default catalogue. `tests/test_pack_templates.py:45–93,100–130` creates a blank workspace first, writes the pack and pin into it, then checks a `workspace_files` projection. That proves reload and projection, not creation from the declared third-party selection.

**Focused proof:** Use normal local and vendored Git declarations to create a distinct fresh target via the public command and library, reopen it without injection, resolve guidance and preview upgrade. Reject filtered, missing, duplicate or tampered inputs before writes. Preserve both green T1 controls.

## Finding 5. Finish CLI decision and effect extraction

**Outcome:** Library callers reproduce decisions, effects and located refusals without the parser. **Route:** X. **Scope:** F2, `otto/cli/__init__.py` and application use cases. **Depends on:** #1084. **Blocks:** yes, Completion 2.

Setup, registry, host/watch and task operations moved, but the facade still decides whether to write permissions and writes the file (`1162–1233`), posts messages (`1442,1627,1725`) and writes schedule exports (`2048`). `main:2559–2570` distinguishes named defects but still handles arbitrary `RuntimeError` and `ValueError` as user refusals. An internal runtime failure can lose its traceback and be presented as bad input.

**Focused proof:** Compare library and CLI target, decision, bytes/effects, reason and location for each moved noun. Exercise refusal with no effects and an unexpected runtime failure distinct from a typed refusal. Keep the parser out of library imports.

## Finding 6. Complete status, output and pinned invocation proof

**Outcome:** One status and output contract with consumer-level compatibility evidence. **Route:** X. **Scope:** F4, CLI noun handlers, `exits.py`, emitter and replay evidence. **Depends on:** finding 5. **Blocks:** yes, Completion 2.

Both public doors now call `console`, but `cli/broker.py:33–51`, `docs.py:25–47` and `transitions.py:19–45` still decide literal statuses. `exits.py:75–77` prints separately. `test_cli_exit_codes.py:231–250` pins remaining exceptions and checks wiring. The flag map and blast radius enumerate spellings and hits, not before/after targets, effects, streams and statuses for each pinned invocation. F8 is a template replay, not that transcript. Respect the Lead's semantic splits recorded in RS3; do not collapse actor and recipient.

**Focused proof:** Exercise both doors for success, usage, refusal and pending. Replay the pinned invocation inventory including repeated destinations, state file versus directory and both together, and different actor/recipient sessions. Compare effects and stream bytes or actionable pre-effect refusal plus migrated parity. Retain the green allowlist injections and prose lint.

## Finding 7. Prove neutrality over the actual Core

**Outcome:** No organization-specific role contract in Core. **Route:** X under SP custody for any permission touch. **Scope:** P3-5/F9, `otto/core/delivery.py:71`, `tests/test_p3_5_core_de_bleed.py:44–52,109–126`. **Depends on:** #1153 and #1080. **Blocks:** yes, Completion 4.

The test scans only runtime context, brief and the flat dispatch alias. Running its own token check across graph-classified Core also flagged `RUN_CONTEXT`'s literal `manager`. The delivery run schema now lives in Core. Distinguish a stable field key from an actual role obligation explicitly; the existing three-file test proves neither neutrality nor rename behavior there. The distribution name and a duration matching a cadence are not by themselves organization identities.

**Focused proof:** Exercise all classified Core surfaces under both vocabularies, including delivery run validation with a renamed holder. Keep pack-specific required role data outside Core or demonstrate a vocabulary-independent field contract. Preserve trusted permission rank, defaults, fences and gates.

## Finding 8. Complete the framework-side adoption bundle

**Outcome:** Reproducible proof for each P3 consumer claim, separate from actual adoption. **Route:** X for evidence; orchestrator for unresolved owner dispositions. **Scope:** P3 evidence and handoff references only. **Depends on:** the corrected public seams above. **Blocks:** yes, R receipt.

The F8 JSON, vendored inputs, conversion witness and P3-5 seven dry-plan comparison exist. They do not supply the two-part evidence required by the lane brief line 65 and release master lines 89–101. The adapters still contain private reaches (`2c444949/scripts/workspace.py:27–28`, `31249c4d/scripts/candidate_adapter.py:151` under the respective fixture prefixes). I found no linked passing throwaway deletion-and-rewire comparison for these pins, nor a P3 disposition replacing it. The dry-plan record names a throwaway harness, not a reproducible integrated adoption comparison. The release matrix names owners; it is not a passing receipt.

**Focused proof:** Index each applicable consumer, exact baseline, candidate, unchanged run or clean refusal, disposable rewire diff and passing parity, plus the named adoption owner and tuple. Link existing proof where applicable. Record dated owner deferrals as deferred, never parity. Do not edit a consumer repository. Reconcile the stale `9cf69c74`/44-member plan snapshot and F1a–g task summary with the actual merges and this consumed round.
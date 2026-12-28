# RS3 · Strata DAG and pack boundary · round 1

Independent route S plan judgment by rs3-reviewer on `b4d8def20d68d08f305c58e81babb48c2b1db1b2`. Scope: [Completion 1–6](../plan.md#completion) and [P3-1 through P3-5, including P3-4a](../tasks.md). The pack and lane bind this project to architecture-consolidation and board #175. This is source and evidence review, not an adoption receipt or a runtime qualification.

**Decision basis.** A green ratchet is not a zero count. The integrated tree still contains a protected cycle, seven outside CLI importers and unselected pack behavior. The repeatable local template comparison does not supply either required consumer replay. These are join conditions, not P4 work.

I traced the first-parent diffs from [#819](https://github.com/banodoco/otto/pull/819) `7a830770` (the link in the task row), the flag inventory `ce4b3559` and #857/#861/#865/#885/#1011, #1032/#1035, #1049/#1059, [#1065](https://github.com/banodoco/otto/pull/1065) and [#1066](https://github.com/banodoco/otto/pull/1066). Later task cells are unticked; I used the merges, not ticks, as the landing record. Counts below are from the checked-in graph data; test results credited to the cards are not fresh executions. No consumer or runtime commands were run.

## Finding 1. Close the protected graph, not just the debt ratchet

**Outcome:** Enforce [§2](../../../technical-philosophy.md#2-the-cohesive-one-package-strata-dag-banodoco-otto) at the join. **Route:** X. **Scope:** P3-1/P3-3, graph test, composition root and remaining import sites. **Depends on:** findings 2, 5 and 6 for their edges. **Blocks:** yes (1, 5).

`tests/test_strata_dag.py:439–475,523–555,669–785` collects even function-body edges and classifies a cycle touching any protected member correctly. But its success criterion is equality to **56 illegal module edges, 94 lazy-only illegal edges, 7 CLI importers and 72 protected-cycle members**, not zero. Members are not a count of SCCs. A concrete cycle is `cli/__init__.py:27 → checks.py:2089 → cli`; another is `cli → config.py:26 → checks → cli`. The other six importers are `declarations:1670`, `templates:225`, `transitions:70` and delivery's `contribution_auto_merge:19`, `contribution_setup:15`, `delivery:15`. #1032 consolidated lanes into `runtime.lanes` and #1035 lifted models, not the whole component. `runs → delivery_guards`, `impact → agent_tests` and `records → checks` survive #1059. The rule table names all seven strata and bootstrap but grants `pulse` bootstrap standing (`:162`), permits whole strata instead of public pack seams (`:92–95`) and checks a sample of rules against itself (`:637–646`).

**Focused proof:** Run the graph collector and assert empty illegal eager/lazy sets, outside CLI importers and protected SCCs, without reclassification exemptions. Exercise a second root, private pack reach, sibling reach and lazy backedge as negatives. Keep separate exact side inventories (controller 4, hosts 5, session_logs 4); record any newly isolated runtime-only component with its P4 handoff in the same change. No runtime relocation or behavioral qualification here.

## Finding 2. Move decisions and effects out of the CLI facade

**Outcome:** Per-noun parsing over importable use cases with no library dependency on the parser. **Route:** X. **Scope:** P3-2 CLI, setup, registry, host/watch, queue, workstreams and their callers. **Depends on:** #1011. **Blocks:** yes (1, 2).

Seven noun handlers landed, but `otto/cli/__init__.py` is still 4,995 lines. It owns setup observation, planning and writes (`1461–1983`), upgrade comparison, `_workspace_registry`, task admission/queue, board watch and host control. Delivery calls `cli.preview_setup` and private CLI helpers. `main:4979` handles broad `RuntimeError`/`ValueError` as ordinary diagnostics, so an internal failure can look like a user refusal.

**Focused proof:** For each moved noun compare public-library and CLI targets, decisions, effects, refusal reason and source location, including bad input with no writes and a distinct internal failure. Require no library import of CLI, including parser-dependent lint and registry readers.

## Finding 3. Render actual selected help at the requested root

**Outcome:** Marketing help contains no runtime or board verbs. **Route:** X. **Scope:** P3-2 root parser, help and `test_cli_pack_help.py`. **Depends on:** finding 5. **Blocks:** yes (2).

`otto/cli/__init__.py:53–105,298,4808–4811` appends a section to the full parser and static epilog, never filters commands, reads the parser default rather than the parsed `--root`, and falls back to raw declarations when composition fails. The positive test sets the default directly and checks a local pack name, not the visible command set.

**Focused proof:** Invoke real `main` from another workspace with `--root <marketing> --help`; check usage, choices, body and epilog, contrast a selected boards workspace, and cover a refused selection and no workspace without host/network activity.

## Finding 4. Complete exit, output and consumer parity at public entry points

**Outcome:** One status decision and emitter contract with pinned compatibility proof. **Route:** X. **Scope:** P3-2 entry points, handlers, flag/exit/emitter tests and replay evidence. **Depends on:** finding 2. **Blocks:** yes (2).

`otto.exits.run` wraps the module door but `pyproject.toml:15` points at `main`; handlers still decide literal statuses (e.g. `cli/__init__.py:3326,3360,4981`). `test_cli_exit_codes.py:135` checks allowed numbers, not a common decision. The package uses `emitter`, but the package-only print guard misses delegated commands (`plan_cli.py:130–139`, `dated_cli.py:288ff`) and `exits.refuse` prints separately. The mechanical recursive flag allowlist does reject extra spellings; the map and blast-radius inventory are not a before/after transcript of every pinned consumer.

**Focused proof:** Compare both doors for success, malformed input, refusal and pending; test stream bytes, exit, target and effects for every recorded invocation or actionable pre-effect refusal plus migrated equivalent. Include repeated skills destinations, routing file versus directory and both together, and distinct sender/recipient sessions. Re-run P1-7 dead-verb/dead-flag lint; inject an unlisted flag and a public alias regression into the parser test.

Decline — Do not force a literal four-way synonym collapse: [Lead ruling](https://github.com/banodoco/otto/issues/175#issuecomment-7995872148) supersedes the initial table; `--out` and routing `--state-dir` have hidden compatibility forms, check-in state is an enum, `--format` carries non-JSON choices, and `--to` role plus `--to-session` binding must coexist independently of `--actor-session` (`cli/__init__.py:185–186,306–308,371,531,1110–1114,1356–1373`).

## Finding 5. Make first-party wheel selection work through the production root

**Outcome:** PK-S resolves each shipped family at its real installed location and only activates selected capabilities. **Route:** X. **Scope:** P3-4 inventory, package layout, composition callers, pack entry ports and round-trip tests. **Depends on:** #1059. **Blocks:** yes (3).

`inventory.py:406–416` looks under `<package_root>/packs/<id>`. `pack_cli.py:52,304,332` and `cli/__init__.py:2944` use the asset root (checkout root or `otto/_assets`, `core/resources.py:23–46`). The four manifests are in **`otto/packs`**, not the checkout's `packs` collection. `test_first_party_packs.py` supplies `OTTO` directly, bypassing that mismatch. Its local boards add/remove checks foreign notes, override and bindings; a separate manually pinned delivery tree tests digest tampering. Neither exercises installed selection of all four. Also `cli/__init__.py:28–31` imports guidance providers before selection and `runtime/context.py:165–193` independently scans all wheel directories and installs their ladder at import. An empty inventory test alone cannot demonstrate inert readers.

**Focused proof:** In checkout and installed wheel through ordinary callers, select each of guidance, boards, delivery and marketing, check effective items and digest, remove and compare foreign bytes and absence of former behavior. Include a partial selection, tampered Git bytes, required-pack refusal, and an unselected provider that must not be loaded. Preserve the existing asset-pack collection; use one inventory, not a second resolver.

Decline — No additional dispatch carrier rewrite: #1049 removed the two translations and `_GateFailure`; `dispatch_state` raises `Refused`, `builtins.Refusal` carries the original gate caught at `declarations.py:2342`, and the non-raised diagnostic projection was [accepted by Lead](https://github.com/banodoco/otto/issues/175#issuecomment-8141119907); its sibling import remains in finding 1.

## Finding 6. Resolve templates from effective PK-S selections end to end

**Outcome:** A selected third-party template works from configuration through creation, reload and upgrade without manual directory injection. **Route:** X. **Scope:** P3-4a templates, config, inventory and CLI bundle callers. **Depends on:** finding 5. **Blocks:** yes (3, 6).

`_SOFTWARE_V1` is gone, but `templates.py:1397–1444,1524–1532` uses the manifest parser to walk all wheel directories, build private catalogues and overlay raw contributions by name. This is separate selection logic: a directory does not convey item filters or conflict refusals. `config.py:1153` and `cli/__init__.py:2194,2226` supply no composed layers. `ThirdPartyPackTests:245–280` manually supplies roots and inspects projected bytes, not a reload of that organisation. `starter_paths` are read solely from the framework starter directory (`1554,1731–1732`).

**Focused proof:** Select a Git and local template with pack-owned starter bytes via normal workspace declarations; create, reopen, resolve guidance and preview upgrade. Check excluded items, duplicate names, missing resources and removed packs refuse before effects. Preserve the shipped T1 pins and keep discovery distinct from activation.

## Finding 7. Bind all starter-affecting data to verified identity

**Outcome:** A changed starter cannot silently retain the same verified inputs. **Route:** X. **Scope:** P3-4a template declarations, bundle identity and preview. **Depends on:** finding 6. **Blocks:** yes (3, 6).

`templates.py:1328–1329,1486–1489,1581,1608–1609` omits seeds and appends from the entry digest and does not require seed sources in the document set. `workspace_files:1743–1746` nevertheless reads them and appends manifest prose. Changing only an append or seed destination changes the output without changing the organisation digest. This is distinct from the Git tree check; current bundle resolution does not bind it to the effective pack identity.

**Focused proof:** Vary only append prose, seed destination and a non-document seed's bytes; require a verified change or refusal, never unchanged certification. Keep exact legacy digests through explicit compatible verification, not by re-recording expected bytes.

## Finding 8. Supply both missing consumer replays and comparative previews

**Outcome:** Close the second T1 gate with reproducible evidence. **Route:** X. **Scope:** P3-4a parity harness and evidence. **Depends on:** findings 6–7. **Blocks:** yes (6).

[Conversion evidence](p3-4a-template-to-pack.md) and #1065 explicitly report no marketing checkout/replay. The `b98bd550` reader over common resources is a useful control for the four starter sets, resource hashes, resolved guidance, allowed/refused overrides and replacement rules. `tests/record_p3_4a_pre_conversion.py:80–106` records no upgrade previews. `UpgradePreviewTests:186–209` distinguishes legacy `projects@1` and checks one exact software pin with no effects; that is not comparative preview parity or either consumer baseline.

**Focused proof:** Replay `astrid-marketing` **`2c444949` and `31249c4d`** separately against PK-5b and the integrated conversion. Record exact inputs and compare starter bytes, effective guidance, overrides/refusals and complete preview changes, obligations and effects, including direct pin skipping and a legacy pin needing previous bytes. Publish both results, not an unrelated local-pack substitute.

## Finding 9. Remove the rendered escalation recipient from the framework brief

**Outcome:** Role renaming also changes actual routing instructions. **Route:** X. **Scope:** P3-5 guidance declarations, brief renderer and neutrality harness. **Depends on:** finding 5. **Blocks:** yes (4).

The six-entry guidance ladder now supplies role order, cadence, routes and orientation; the [card evidence](p3-5-role-ladder-de-bleed.md) records the P1 two-vocabulary tests and seven unchanged dry plans. But `runtime/brief.py:203,1605` emits `to: chairman` verbatim in every brief. That is a recipient instruction, not commentary. `test_p3_5_core_de_bleed.py:92–98` matches role tokens by whole-string equality, missing embedded addresses and old spellings after renaming.

**Focused proof:** Render both vocabularies through the normal brief path and assert the correct escalation target and absence of old addresses; preserve default bytes. Scan the actual §2 Core modules and the three card surfaces for organisational identities, roles, locations, route literals and workspace paths.

Decline — `banodoco-otto` in `core/resources.py:38` identifies the distribution, `/dev/fd` is an OS path, and `owner-computer` in delivery is pack-owned; none is a workspace identity or location in neutral Core.

## Finding 10. Carry trusted vocabulary through packaged policy and fence comparison

**Outcome:** A trusted rename works with shipped policy, not just a separately authored ledger. **Route:** X under SP custody. **Scope:** P3-5 `otto/permissions.py` and policy fixtures. **Depends on:** #1066, not the whole SP project. **Blocks:** yes (4).

The shipped five roles, strict decision order, owner gates and default policy remain trusted; the permissions module does not read selectable packs. But `packaged_permissions(vocabulary=CRAFT)` passes unchanged `worker` etc. actors (`967–1034,1084–1086`) to `_rule:604`, which rejects those names. `verify_fences:2079–2102` uses the default vocabulary and literal `worker`; `apply_mutation_text:2026` reparses with defaults. The alternative tests author a different ledger and wildcard gates. Moreover `RoleVocabulary:159–176` checks membership, not equivalent escalation rank, while `_check_authority:1900–1919` uses the chairman target as write custody. An arbitrary mapping is not necessarily a rename.

**Focused proof:** Exercise the same packaged policy under a trusted one-to-one rename across resolve, fence comparison and textual mutation; compare all role/action decisions, precedence, four gates and self-widening refusals. Refuse reordered or collapsed custody mappings, and demonstrate selectable guidance cannot alter authority. Preserve shipped defaults byte-for-byte.

HOLD — Findings 1–10 block P3 completion.

# DS-1 — declared workspace shapes contract and proof handoff

**Author:** boards-and-hosts-DS-1-1  
**Date:** 10 December 2026  
**State:** repaired after the ENOSPC manager return; revised-head runtime proof outstanding with boards-hosts-manager  
**Task base:** `737ceadf7a0b139d3eed51942d23de548d83f7f8`  
**Prototype commit:** `15873f408264671b4fc2a33595d6e4cf67bb0f65`

This receipt fixes the DS-1 boundaries and supplies an executable experiment, declarations, fixtures and the manager's commands. It does **not** claim runtime parity. The dispatch gives this author connector-only read/push access and prohibits executing the prototype; the dispatcher proves the exact task head in its own checkout and records both runs and unavailable commands.

**Land this file only.** The prototype and fixtures stay on `task/declared-workspace-shapes/DS-1` and are never merged. Links below pin their code commit so this contract remains useful after its separate landing. No consumer migration, package release, owner-policy change, task tick or PR is part of this delivery.

## Authority and custody

The [lane brief](../../../releases/dispatch-mechanism/briefs/boards-and-hosts.md) and explicit DS-1 dispatch govern. The [Otto bindings](../../../releases/organisations/references/astrid-execution.md) apply the pinned astrid-dev worker rules without running an astrid-dev command. The [plan](../plan.md), [inputs](../inputs.md), record-model [proposal](../../../proposals/record-model/design.md), [first sense check](../../../proposals/record-model/evidence/sense-check.md), [dispositions](../../../proposals/record-model/dispositions.md) and [second sense check](../../../proposals/record-model/evidence/sense-check-2.md) were read. Findings 1–9 are addressed below; their historical runtime results are not copied onto today's heads.

The connector read all three repositories and proved Otto write access by pushing checkpoint `c81378f7fb77b13d050f6f6e81644f38618ffd8d`, whose parent is the exact task base. The dispatcher's [custody ruling](https://github.com/banodoco/otto/issues/130#issuecomment-7573630520) identifies this chat and checkpoint as the sole continuing lineage after a duplicate launch. All later commits are additive. Author session: [recorded ACK chat](https://chatgpt.com/c/6b1a11eb-7f9c-83eb-b7a5-33745942826c). Three helpers did bounded inventories, reading, fixture authorship and static checks; schema and contract decisions remained with this author.

## Rechecked sources and disposable witnesses

| Input | Exact identity and meaning |
| --- | --- |
| Otto project/task base | `737ceadf7a0b139d3eed51942d23de548d83f7f8` |
| Otto main observed during inventory | `5cf9fdd115b9f716c8a00609d71c6873e25b14b4`; not the branch base |
| Otto v0.3.0 | `2c444949cf8a691431345c2199ca7df08ca8b65c`, tag rechecked |
| Otto v0.3.1 | `c9769e72a1339ca8dcfd9b360374b27e7bab82f9`, tag rechecked |
| Otto dev declared pin | v0.4.0 / `6587318bf07f201d215f6ca859b29c3777e3d076`; task `dev/otto.toml` and annotated tag rechecked during repair |
| Marketing planning witness | `d81275ff9def01aa452aaada0af783d49b2ea294`; v0.3.0 |
| Marketing selected current witness | `ff9a8107951c5619404c9fd6dac80c02191f2b08`; still v0.3.0 |
| astrid-dev planning witness | `fc5ff479869f35ffc2228fb8ac03fb4766a8aaa7`; v0.3.0 |
| astrid-dev selected current witness | `c261c5ab845b490e96a41ac0b8f6780bef8e020a`; now v0.3.1 |
| Accepted AD-1 inventory | Otto `a8af9d2edd399693c37a663db7c0c36203630157`, classifying astrid-dev `ca595a399688a834c97cbd755d135dcea7ced882` |

Planning pins are regression witnesses, never migration bases. The selected current commits are frozen inputs for this disposable experiment. DS-10/11 must rebaseline on their actual owner-authorized adoption heads; Release 18's existence alone authorizes no switch.

The [source locks](https://github.com/banodoco/otto/blob/15873f408264671b4fc2a33595d6e4cf67bb0f65/dev/projects/declared-workspace-shapes/prototype/fixtures/source-locks.json) contain paths, Git blob identities, measured lines and counts. Raw private Marketing snapshots are not embedded in Otto. The manager supplies local clones; the proof runner makes new detached baseline/candidate/rollback copies.

| Static source inventory | Selected current witness |
| --- | --- |
| Marketing kinds | 8 pieces, 0 project packs, 4 series, 8 channels, 2 campaigns: 22 records |
| Marketing graph and posts | 29 header edges; 9 post rows |
| Marketing views | 16 custom views plus default Now: 17 comparisons |
| Dev plan headers | 127 plans: 105 with gaps, 22 enablers; six required headers each |
| Dev graph | 165 project-to-gap edges; 24 gap records; 31 existing aspiration identities and 52 gap-to-aspiration edges |
| Dev task slice | Plans 66, 67, 70, 107 and 123; Plan 107 has 10 rows |
| Dev issue slice | 131 frozen issue identities and memberships: release 14 contributes 94, release 16 contributes 37 |
| Pulled ledgers | Release 15 has 123 rows and release 17 has 126; neither contributes frozen memberships |

These counts came from static inventory. The later manager run at `1e6608c3b41f6fd8e1d2fe421d6af8a487b7d082` also passed the Marketing snapshot and independent Dev comparisons; that historical result does not establish a revised-head pass. The [slice expectations](https://github.com/banodoco/otto/blob/15873f408264671b4fc2a33595d6e4cf67bb0f65/dev/projects/declared-workspace-shapes/prototype/fixtures/slice-expectations.json) retain row locations and HP-1's dependency text.

Two planning changes matter. Marketing's package-layout discriminator moved from `creative-journey` to `made-with-astrid`; current Creative Journey uses the ordinary header. Its existing test file is now `tests/test_made_with_astrid_posts.py`, with six tests. HP-1 still names the same four rows, but CC-7d is now ticked; the planning sense check's first readiness refusal at CC-7d is stale.

| HP-1 target | Current authored row location | Interpretation |
| --- | --- | --- |
| project:66 / Tasks / CC-13b | `plans/66-h3-composable-core/tasks.md:59` | Ticked |
| project:66 / Tasks / CC-14 | Same file, line 60 | Ticked |
| project:70 / Tasks / CC-7d | `plans/70-h3-continuation-bridges-inserts/tasks.md:25` | Now ticked |
| project:67 / Tasks / CS-13 | `plans/67-h3-community-steering/tasks.md:48` | Open carry; readiness remains Dev policy |

HP-1 is at Plan 107 line 15, in a table whose header is line 13 before any H2. Plan 123 has the same workflow header at lines 7 and 22. Resolution uses canonical project IDs, not a copied folder label.

## Contract

### 1. Bind authored fields after one canonical identity load

Normalize compact `[kinds.*]` and expanded `[[record_kinds]]` by stable kind name, while retaining the existing rule that a workspace chooses one configuration form. Existing readers own record identity, source path, source line and anchor. An adapter-owned record supplies its canonical SourceLocation; binding enriches that object and never emits a second project/gap/release identity.

Read **occurrences before a field map**. An occurrence contains its declared name, raw authored value and source location. Preserve zero-to-three-space indentation, explicit empty reference values and original strings. Duplicate declared fields fail at the later line and name the first line. Missing required fields fail at the owner. Reference spelling, multiplicity, allowed empty spellings, target kind, relation and role are explicit. A declaration without `relation` validates a reference without emitting an edge.

The experiment refuses unknown declaration options/types, unsupported table match values, mixed forms, duplicate kind declarations and unregistered local names. This is a bounded vocabulary, not an expression language. Production DS-2 must complete closed-schema/type validation and define required occurrence versus permitted empty value precisely, including misspelt required headers. Unbound headers remain available to existing domain readers.

The five Marketing bindings are piece→series (`in-series/member`), piece→channel (`on-channel/planned`), piece→campaign and project→campaign (`in-campaign/included`), and series→channel (`defaults-to/default`). Dev's `Vision gaps` emits `addresses` with authored primary/supporting roles. Relative Markdown targets must resolve to the canonical file of the expected kind, not merely contain a plausible ID. The named Dev grammar selects only the declared gap-document path family before canonical resolution; explanatory plan/input/procedure links on that same header are outside the emitted graph. Unknown or wrong-filename links within the gap family still fail. Enabler vocabulary, exactly-one gap/enabler choice and first-primary ordering remain named local rules.

Bindings feed the existing relationship schema and index, preserving role, duplicate, cardinality and pipeline checks. A relation outside a pipeline remains possible without weakening that pipeline's declared constraints.

### 2. Keep raw dates/states; expose normalized meaning explicitly

A lifecycle field maps workspace words into waiting, active, blocked, done or cancelled. Unknown opted-in words fail. The experiment maps piece, campaign and project states; raw authored status remains readable. Common projections may opt into categories. Existing Now behavior stays unchanged unless the workspace opts in; the complete Marketing comparison includes Now.

Dates accept real ISO calendar dates, or a time with an explicit UTC offset or IANA zone. A configured unset word is permitted. No host timezone is inferred. Ambiguous/nonexistent zone-local times require an explicit offset. Ranges require like endpoint types and increasing order. Raw strings are retained. Marketing's named `campaign_dates` check validates concrete ISO ranges, including the witnessed trailing annotation. It also retains nonempty event-relative prose as authored intent without inventing endpoints. The generic date type does not parse natural language. Marketing Planned stays date-only: `date_only = true` avoids broadening its old rule.

DS-2's production completion also exposes date roles due/starts/ends/happens to workspace management, with a range providing starts and ends. This metadata surface and opt-in Now integration are later-card work, not runtime claims of this sidecar experiment.

### 3. Locate the table before addressing a row

A logical table declares owner-relative document (`.` or a sibling such as `tasks.md`), whole-document or exact heading scope, exact ordered header, and `match = one | all`. One refuses ambiguity with both header locations; all combines matching physical tables in document order. Return matched header locations, omitted table locations, each row's source and width-validity, and orphan table rows. Do not conceal omitted work in a key-uniqueness count.

Keys are optional. Read-only counts preserve unkeyed rows. Addressable rows use an explicit column or Otto's existing leading-token grammar. Uniqueness is within the selected logical table by default; broader uniqueness needs a consumer opt-in and preview. Blank, duplicate and malformed keyed rows fail with locations. An intervening note cannot silently orphan a selected row. Track the latest selected/omitted physical-table context: an unrelated omitted Unit table's continuation is not an orphan in Tasks. Reset context at headings; unattributed rows remain refusals. Future holder metadata names one declared column; it does not infer a session or custody from prose. DS-3 owns that public integration.

Reads and proposed updates call the **same selector**. A Posts update cannot reach Archive. Updating a key requires an explicit migration map. The prototype returns proposed text only; actual writes, locking and conditional-write authority remain DT. Production DS-3 reuses this locator in effects/templates and retains existing write guarantees.

### 4. A row address is structured

`RowAddress(owner: RecordRef, table: str, key: str)` is the internal identity. Never split an arbitrary RecordRef on every colon: existing IDs already contain colons and slashes. A typed row column fixes its target kind and table; simple qualified owner-ID/key spelling is resolved against actual canonical identities. Local spelling must be declared.

The bounded Dev compatibility function handles HP-1's `Plan 66 CC-13b, CC-14; Plan 70 CC-7d; Plan 67 CS-13`: a plan carries across commas within one semicolon group. A bare key present both locally and in the carried plan is ambiguous and requires qualification. Unknown, renamed or duplicate keys fail. Whole-plan and external prose prerequisites remain Dev's existing guard. A synthetic milestone prerequisite exercises the same typed lookup, while DS-7 separately owns readiness, cycles and as-of time.

### 5. External issue identity and ledger membership are separate

An issue identity is `#number` in the configured repository or `owner/repo#number` otherwise. A Markdown issue URL must agree with its label and repository. It has no source file or live network fetch; a referring occurrence supplies provenance. A supplied closed offline inventory can refuse an unknown issue. Without that inventory, this proves syntax/identity, not existence on GitHub.

For Dev, deduplicate the external issue record, **not** its memberships: the same issue in two frozen releases has two located edges. Emit `issue → release / listed-in / frozen` only after named ledger validation. The current witness is frozen by its validated `Frozen on ...` stamp, not by `State: Final` alone. Pulled rows emit zero frozen edges even on a synthetic Final owner. Generic owner-state gating is supported separately; it does not replace the witnessed freeze rule.

The local validator preserves the single Issues section and controlled marker pair, exact stamp/header, real date, local repository/label agreement, type/state vocabulary, unique ascending issue numbers and unique sorted Via routes. Issue #579's release-16 membership remains at source line 153. Live intake, freeze transitions and release-owner authority remain local domain logic. DS-2/4a must integrate external issues and validated emissions into the installed core batch.

### 6. Reuse bounded projections; keep domain joins local

The common operations are `list`, `backlinks` and `calendar`. Columns select raw fields, links, relation IDs, kind, row values/counts, or a bounded filtered row summary. Ordering is declared kind order then canonical ID, with explicit row/date sort columns. No expressions, arbitrary joins or query language are introduced.

A channel page groups by linked piece and includes a piece with no matching posts. Its summary filters Posts by that channel. Calendar retains tied deliverables, sorts TBD last, labels package rows and rebases links relative to its target. Campaign output includes pieces and project packs. Synthetic fixtures cover the pack half absent from the current corpus, empty lists, escaped titles, relative links, tied dates, malformed/duplicate markers and duplicate view names/destinations. Otto's existing view registry/writer owns final generation and stale checks.

Dev's catalog priority ordering, release reconciliation/status joins and carry projections remain domain functions consuming common reads. Generated carry tables derive from authored move decisions. Sixteen unchanged regression tests preserve catalog regions/order, Draft refresh, Final preservation, carry output/idempotence/staleness, gap guards and issue graph distinctions. Full current-output comparison after those readers are switched belongs to DS-10; this prototype does not claim it.

### 7. Preserve historical evidence and check triggers

Grandfather by immutable base content or an explicit adoption inventory of path→content SHA-256. Both modes reduce to the same exact-byte predicate: unchanged admitted content is grandfathered; new/changed content is checked. Renaming does not silently inherit an exemption. A state edit to done/cancelled cannot bypass a check. Continue enumerating historical records and targets; a live reference to an ambiguous or missing historical row still fails.

The prototype tests that predicate and planted live-orphan/terminal defects; it does not implement Git diff-to-inventory construction. DS-4b owns that boundary and its base/inventory parity. Preserve the existing Dev PR trigger on changed eligible task files and its Final snapshot comparison, Draft-to-Final gate and refusal to refresh a Final page. Do not replace those guards with an always-run sweep over history or a terminal-state exemption.

### 8. Named local policy and the public API

The runtime engine imports public Otto records, IDs/provenance, graph types, Markdown helpers, task-row reader, checks and views. It imports no private Otto helper. A local registry admits explicit `local:name` hooks; absent names fail, and declarations cannot evaluate arbitrary code strings.

| Named function/boundary | Reason to remain local |
| --- | --- |
| `exact_approval` | Marketing structural rules for draft/approved/posted, approver placeholders and posted links |
| `exact_version` test seam | Stable post IDs grant no approval of edited copy/media/account/destination; real evidence and pre-send guards remain Marketing/DT |
| `folder_exclusivity` | Marketing's piece-versus-pack folder convention |
| `campaign_dates` | Marketing's event-relative prose stays unresolved; concrete ISO ranges receive validation after removing the witnessed annotation |
| `vision_gaps`, `project_vision` | Dev's first-primary and supported enabler policy atop canonical located references |
| `ledger_frozen`, `ledger_check` | Dev's controlled stamped ledger grammar and freeze evidence |
| `dev_dependencies` | Bounded legacy prose compatibility; no claim of readiness/closure |

New common types need two witnessed workspaces; otherwise use a named local function. Shared parsing is earned by Marketing and Dev, while approval, release reconciliation, custody and live host behavior are not generalized from one workspace's policy.

## AD-1 residue: every script has a disposition

The complete [352-path script map](https://github.com/banodoco/otto/blob/15873f408264671b4fc2a33595d6e4cf67bb0f65/dev/projects/declared-workspace-shapes/prototype/fixtures/ad1-script-map.json) records each path, its AD-1 rule/reason, declared/named-local/domain boundary, and membership in AD-1's 41 individually named retained paths. It includes 329 Python/shell paths plus 18 historical Node scripts and five extensionless historical wrappers. The named subset is 15 production scripts, six agent/host scripts and 20 tests. Test, qualification, environment and historical proof paths keep their original assertions and evidence; no shape declaration authorizes deleting or executing them.

| Current production script | Boundary fixed by DS-1 |
| --- | --- |
| `scripts/agent_reference_inventory.py` | Domain audit: `inventory`/`mapped_target` inspect lexical migration references |
| `scripts/board_health.py` | Declared row reads can replace `plan_rows_text`; named `quiet`/`unanswered`/`moved_dependency` and health meaning stay HB-owned |
| `scripts/boards.py` | `roster`/`compose`/`inbox_rows`: addressed transport, session/cursor semantics; HB domain |
| `scripts/check_gap_boundaries.py` | Named `assess_boundary`/`needs_boundary_review` consume located fields/headings |
| `scripts/claim_project.py` | Domain `verify_claim`/`verify_live_claim`/`eligible`: actor trust and live write conditions |
| `scripts/export_public_vision.py` | Declared field/edge reads feed `build`/`build_roadmap`/`project_subject`; App export schema and publication remain domain |
| `scripts/golden.py` | Domain proof oracle `collect`/`_overlay`; preserve assertions |
| `scripts/model_usage.py` | `make_record`/`append_record`/`summarize`: HB usage record/telemetry contract |
| `scripts/project_contract.py` | Declare existing numeric identity and located references; `plan_gap_links` retains enabler/first-primary policy |
| `scripts/project_query.py` | Declared common fields/filter/list reads; `filter_projects` retains strategic target/release/late-allocation joins |
| `scripts/release_branches.py` | Declared `release_rows`; `verify`/ancestry/live repository mapping remain domain |
| `scripts/release_gate.py` | Domain approval of exact merged Draft-to-Final bytes |
| `scripts/release_issues.py` | Declare issue/table identity and memberships; named stamp/render policy; live `refresh`/`issue_data` and freeze authority remain domain |
| `scripts/release_record.py` | `final_errors`/`change_errors`/`verify`: immutable product SHA tuple, version and installed readback |
| `scripts/sweep_check.py` | `mapped_tests`/`run_test`/`run`: cross-repository product proof and venue rules |

The six host paths are `agent/shared/run-contract/inbox.py` and, under `agent/shared/workstreams/codex-in-claude-cloud/`, `board-read.sh`, `codex-hold-daemon.sh`, `codex-hold.sh`, `codex-runner.sh` and `fetch-artifacts.sh`. All retain domain transport, restart/custody or artifact behavior until HB accepts an equivalent; DS-1 gives no unattended delivery guarantee. “Domain” here does not veto a later HB replacement.

AD-1 classified `records.py`, `views.py`, `release_status.py` and `release_carry.py` as replace rather than keep-as-local. They are not missing from the 41-path list. Their common reads can move while their catalog/reconciliation/freeze/carry policies and output assertions remain.

## Finding fixtures and results

The [fixture result inventory](https://github.com/banodoco/otto/blob/15873f408264671b4fc2a33595d6e4cf67bb0f65/dev/projects/declared-workspace-shapes/prototype/fixtures/finding-results.json) names each test method, retained selector, expected result and manager step. All runtime rows below are **NOT RUN by this author**, as required by the connector limit. A manager result must identify its exact task/package/consumer heads; syntax success never substitutes for it.

| Finding | Fixture and expected result | Author runtime result |
| --- | --- | --- |
| 1, occurrences | Core f1; paired duplicate/indent/empty cases; full located-edge multiset | NOT RUN |
| 2, adapter kinds | Core f2, retained wrong-file/right-ID and enabler tests; 127-project slice | NOT RUN |
| 3, Posts layouts | Both layouts, all deliverables and state rules in the Marketing module; 13 paired diagnostics and six original tests | NOT RUN |
| 4, table location | Core f4; document/all versus heading/one; Plan 107/123; Archive isolation, duplicate/blank/orphan/width refusals | NOT RUN |
| 5, row references | Core f5; four HP-1 addresses, local/carried ambiguity, unknown/renamed keys and milestone target; no readiness inference | NOT RUN |
| 6, external issues | Core f6; same issue in two frozen releases, Pulled/Final zero edge, stamp/date/repository validation; 131 memberships | NOT RUN |
| 7, history | Core f7; exact-byte base/inventory predicate, terminal defect, frozen target; retained Dev Final guards | NOT RUN |
| 8, projections | Exact synthetic calendar/channel/campaign bytes, empty/tied/escaped/marker cases; all 17 Marketing views; retained catalog/Draft/Final/carry fixtures | NOT RUN |
| 9, separate producers | Disabled old candidate provider, paired outcome/primary-line comparison, duplicate provider refusal, stale detection, no-op generation, old-pin rollback; two-role nested generated-link copy regression | NOT RUN |

Explicit changes from old acceptance stay separate: impossible dates are refused; over-indented declared fields, ambiguous/malformed table structure, orphan rows and unknown lifecycle words are refused by an opted-in declaration. Duplicate declared required fields are diagnosed before map reduction rather than silently collapsed. Concrete campaign ranges receive real range validation; event-relative prose remains accepted without fabricated dates. The current witness must still match; any additional old-accept/new-refuse case discovered by the manager must be listed and reviewed, not relabelled as parity. The 13 paired cases allow only the planted impossible date to differ. These tightenings require owner approval at adoption; DS-1 changes no consumer.

### Existing heading locator trial — executed

Before proposing a section kind, unchanged base `otto/markdown.py` and `otto/ids.py` were loaded in isolation. Their `section`, `markdown_heading_anchors`, SourceLocation and IdResolver resolved seven aspiration headings in artistic-ambition and open-by-design. A duplicate H3 section was refused; duplicate anchors were `a`/`a-1`; an unknown anchor returned no target. Exit **0**.

This ran no consumer code. It supports **no new section-record kind for these witnesses**: existing adapter identities and heading locations suffice. The manager repeats [the same probe](https://github.com/banodoco/otto/blob/15873f408264671b4fc2a33595d6e4cf67bb0f65/dev/projects/declared-workspace-shapes/prototype/heading_locator_probe.py) on the exact task checkout and disposable Dev source.

## Measured size and actual author checks

Physical lines include blank/comment lines; nonblank counts and SHA-256 values are emitted per file by the [static checker](https://github.com/banodoco/otto/blob/15873f408264671b4fc2a33595d6e4cf67bb0f65/dev/projects/declared-workspace-shapes/prototype/static_check.py). No generated byte count or unexecuted test is called a runtime result.

| Measured component | Lines |
| --- | ---: |
| Existing Marketing `scripts/workspace.py` at selected witness | 369 physical / 304 nonblank |
| Existing 15 current AD-1 production scripts | 3,793 physical |
| Prototype common engine: shapes + projections | 737 |
| Prototype registration bridge | 35 |
| Named local policy module, both witnesses | 188 |
| Declarations: Marketing + Dev | 149 + 46 = 195 |
| Synthetic test/paired-diagnostic code | 1,150 |
| Proof runner, snapshot/comparison, retained tests, heading probe, static tool | 654 |
| Branch-only source/script/expectation/result inventories | 6,707 |
| Branch-only runbook | 248 |
| Production code deleted or migrated | 0 |

This is a prototype measurement, not a claim that adding 772 common/bridge lines already saved 369 production lines. Future adoption deletes common Marketing parsing/rendering only after installed parity. In the disposable candidate the 369-line old provider is disabled. Marketing's three runtime local policy function bodies total 35 lines in this combined witness module; the three-line exact-version seam is separate and grants no actual consent.

| Command/check actually run here | Result |
| --- | --- |
| Connector reads of all repositories/docs/tags, branch/tree/parent verification and additive pushes | Succeeded; connector operations have no shell exit |
| `python .../prototype/static_check.py > ds1-enospc-static.json` | Exit 0: 13 Python files and both inline probes AST-parsed/compiled without importing/executing them, 2 TOML and 5 JSON files parsed; 54 test methods, all 352 map paths/41 named paths |
| Cached source Git-blob SHA-1 validation against connector metadata | Exit 0: Marketing 34/34, Dev 197/197, Otto 25/25 |
| Existing heading-helper probe described above | Exit 0: seven headings and negative cases |
| `python ds1-enospc-audit.py` against returned head `1e6608c3...` | Exit 0: all 52 prior test-method bodies preserved; diagnostic AST differs only by `symlinks=True` at its two copy calls; all 13 case definitions/evaluator/containment unchanged; runner and comparator bytes identical; new synthetic provider text compiles from literals; prior proof history preserved |
| Mechanical retained-selector/source checks | Earlier static checks confirmed all 16 exact-source selectors and 69 unique steps with backward-resolving dependencies; this repair leaves both the runner and retained-check source unchanged |
| Prototype/unit suites, consumer checks, generation/parity/revert, installed candidate and `otto check` | NOT RUN in this author host |

## Manager commands and proof ownership

The complete [runbook](https://github.com/banodoco/otto/blob/15873f408264671b4fc2a33595d6e4cf67bb0f65/dev/projects/declared-workspace-shapes/prototype/README.md) lists bootstrap commands and all 69 inner steps. Extract `prototype/run_manager.py` from the **full READY-PROOF task SHA**, then run it with local Otto, Marketing and Dev clone paths and a new run directory. Its `--list-commands` emits exact argv, working directories and dependencies; execution emits `report.json`, individual logs, exits and explicit NOT_RUN reasons. No network operation, consumer main write or astrid-dev CLI is in the runner.

Proof uses four locally installed packages: Marketing v0.3.0, Dev v0.3.1, Otto dev's declared v0.4.0 and the exact task candidate. The runner records its absolute interpreter, backend availability/versions, installed package paths and each checkout identity. It sets and records `ASTRID_DEV_REPOSITORY=banodoco/astrid-dev`; no undocumented outer export is needed. It builds skills before both separate Otto workspace checks and before checks in each Marketing copy. Marketing's candidate old adapter path is physically disabled and only the declaration bridge is registered. Snapshots compare full identities/fields/locations, sorted located-edge multisets, every view name/region and actual `read_bytes()` hashes. Diagnostic providers execute separately; full wording is retained while outcome and primary authored location must match except the named tightening.

Diagnostic seed and per-case copies preserve symlinks, including generated skill-package `repo` links, with target text unchanged. Generated regular package files stay present; absolute links are not rebased. The only omissions remain `.git` and `__pycache__`. Unplanted configured-provider preflight, contained-adapter loading and all 13 paired cases remain mandatory. Full generated-package validity is proved by the separate real skills-build/`otto check` gates, not inferred from that provider preflight. Setup errors, including ENOSPC, stay failures before diagnostic results.

Dev's baseline supplies canonical identities and sources only. The independent candidate slice reads actual selected headers/tables/ledgers and derives its own edges and external issues. Its separate `astrid-pinned-source-check` uses existing Dev registrations with their actual v0.3.1 pin. It proves stock consumer validity on that pin only. The independent slice and retained candidate fixtures still use the task package. Full unadopted Dev compatibility with the later package defaults remains disproved by the recorded duplicate-leader/delivery-guard failures; DS-1 does not perform that migration.

The manager must build skills and run `otto check` on this exact task head and again on the contract-only merged project head under the lane's proof rule, using the declared v0.4.0 pin and source package in separate workspace copies. The latter cannot run yet because this author cannot merge. Preserve baseline failures and unavailable prerequisites as failures/claims left; do not mark all green because later generation repaired an initially stale disposable view. There is **no Otto Proof: trailer run**.

### Cutover and revert for later adoption

Run old and candidate producers in separate copies of the same authored tree. Never co-register both in the real graph/view registry: duplicate edges, names and destinations are failures. In one owner-controlled adoption PR, change pin, declarations, templates/IDs and matching producer removals together. Repeat installed proof on the immutable release, then rehearse old pin/config/adapter restoration. The present rollback fixture is the old selected tree in a third disposable copy; it does not prove a future post-ID-backfill migration reversible. DS-9/10 must supply that migration-specific receipt.

## Implementation boundaries and estimates after DS-1

The sidecars are experimental transport, **not currently accepted otto.toml keys**. The current additive adapter API cannot replace already-loaded generic record objects, so the Marketing bridge emits edges and keeps its bound batch inside checks/projections. Dev's bridge is the explicit independent slice. DS-2 must integrate binding once after identity loading, before graph/checks/views. This is a required production boundary, not an adoption claim.

Keep the existing task graph/routes. Estimates below are authoring effort in engineering days, excluding package/owner/review waits; they are revised planning estimates from the measured experiment, not observed runtime cost. No dispatched card should exceed three days. A larger integration finding requires the manager to split it before GO and reserve exact shared symbols.

| Card | Scope and focused acceptance fixed here | Estimate |
| --- | --- | ---: |
| RS1, S | One independent contract/prototype review; findings dispositions recorded | One round |
| DS-2, N | `otto/config.py`, `otto/records.py`, `otto/relationships.py`, public contract: both forms, occurrence binding after one identity load, closed validation, lifecycle/date roles, external issue identities | 1.5–2 days |
| DS-3, N | New `otto/tables.py`, effects/templates reuse: document/scope/header/match, located rows, optional keys, holder column and shared write selector; ambiguity/Archive fixtures | 1.5–2 days |
| DS-4a, N | Declared type/state/key/within checks and validated emission; both Posts layouts, planted failures and frozen-only graph | 0.75–1 day |
| DS-4b, X | Base/diff and adoption inventory integration, preserved PR triggers/history lookup; unchanged/changed/terminal/Final boundary fixtures | 1–1.5 days |
| DS-5, N | `otto/views.py`: bounded columns/grouping/order/calendar and opt-in lifecycle Now; all Marketing bytes plus synthetic missing halves | 1–1.5 days |
| DS-6, N | Public named-local registry/helpers/docs, no private consumer imports; retained policy through declarations | 0.5–1 day |
| DS-7, N | Declared milestone tables/prerequisites, explicit as-of readiness/due/overdue/cycle/unknown/cancelled cases, guidance/template/calendar; MC acceptance unchanged | 1.5–2 days |
| DS-8, N | Installed clean wheel, root/nested workspaces, populated upgrade, default compatibility and independent full proof/revert reports on exact package | 1–1.5 days |
| R, S | One independent final review, then owner publication on exact reviewed identity | One round |
| DS-9, N | Owner-only Marketing PR: pin+declarations+post IDs/templates+removals, Tires milestones, idea/critique issue links and outreach-channel relation; full parity and migration revert | 1–1.5 days |
| DS-10, N | Owner ruling required; Dev layer 1 only, actual adoption-head shadow then switch. Headers/gaps/releases/lanes/ledger; date fields and Target milestone rename; full catalog/status/carry/frozen-byte comparison | 2–3 days |
| DS-11, X | Owner ruling required after DS-10; live task-table/row-reference family. Key/collision preview, history boundary, HP-1 resolution and unchanged integrity/closure behavior | 2–3 days |
| DS-12, N | Otto dev and starter opt-in declarations; default outputs/checks and fresh starter pass | 0.5–1 day |

That is about 10–15 engineering days for core capability, Marketing and starter, plus 4–6 for the two Dev adoption cards, before review/owner waits. The task dependency edges stay unchanged. Shared config/effects/contract surfaces must be reserved with the other lane. DS-9 remains owner-only; DS-10/11 get no GO until the owner names who lands them.

## Manager proof return and bounded repairs

The [manager's return](https://github.com/banodoco/otto/issues/130#issuecomment-7574346624) is evidence on original head `5f6c059d8526debbc08591cd1af6207d0be89c9f`. Its three venues, passing steps and real failures are preserved in [manager-proof-return.json](https://github.com/banodoco/otto/blob/15873f408264671b4fc2a33595d6e4cf67bb0f65/dev/projects/declared-workspace-shapes/prototype/fixtures/manager-proof-return.json). Raw logs remain at the manager's named local paths; this author read the board report, not those local files. No old failure is relabelled as a pass and no old pass proves the revised head.

| Returned item | Repair and proof boundary |
| --- | --- |
| Python 3.14.3 lacked setuptools.build_meta | The runbook selects the observed Python 3.11.18 venue explicitly (setuptools 84.2.1/wheel 0.48.0). Absolute `--python` drives all venvs. Backend availability and versions are checked before every offline install; unavailable dependencies fail with no fetch/substitution. |
| Otto source check lacked skills | Matching source-package `skills build` is a prerequisite. The manager already independently observed source build and check exit 0 at the old exact head. |
| v0.3.1 rejected current Otto dev `[delivery]` | That was the wrong package: the task's own declaration pins v0.4.0. A new named v0.4.0 gate builds/checks a separate copy of the exact task workspace; the earlier v0.3.1 failure remains historical evidence. |
| All three Marketing copies lacked skills | Each copy builds skills using its own baseline/candidate/rollback package before check. |
| Event-relative campaign Dates rejected | Named local policy accepts nonempty prose without producing dates; validates concrete ranges. Four added fixtures cover prose/raw output, annotated range, impossible range and empty required value. |
| Both diagnostic providers failed containment preflight | Canonicalize the temporary root at the containment and evaluation boundaries. Baseline/candidate registration forms were correct. Keep all 13 paired cases; add six root-alias, escape, missing-provider and enabled-legacy/registration refusal fixtures. |
| Five Dev headers treated explanatory links as gaps | Scope named gap-link grammar to its declared path family before canonical lookup. Retain unknown/wrong-file refusal and exact located-edge equality. A fixture covers the observed explanation-link forms, four genuine gaps and an unknown gap-shaped target. |
| Plan 66 Unit continuations misattributed to Tasks | Track selected/omitted table context through prose. Report omitted headers; retain selected/unattributed orphan refusal and exact key/cell/line equality. Add a focused context fixture; do not disable orphan checks. |
| Full Dev check hit later guidance/delivery adoption rules | Keep stock checks on declared v0.3.1 and task-package independent shape computation separate. Do not invent lanes, guidance replacements or guard suppression. Repository identity is an explicit recorded environment overlay for every command. |

At the original head, the manager reported PASS for all original 40 synthetic tests, static payload, heading locator, six original Marketing tests, producer-disabled, full Marketing snapshot parity, no-op/rollback, and (with explicit repository identity) the Dev baseline check/snapshot and both 16-test retained suites. Those observations are retained. The first repair had **52** tests: the original 40 plus six harness, four campaign and two gap/table regressions. Its exact-head manager result follows.

### Recovery run at `1e6608c3b41f6fd8e1d2fe421d6af8a487b7d082`

The manager's recovery return was relayed into this author chat under the existing GO and sole-custody ruling. The full 69-step runner completed with **outer exit 1: 66 PASS, 2 FAIL, 1 NOT_RUN**. The report, failure logs and repair notice remain at `/tmp/bhm-ds1-recovery.g3eVFr/proof`; this author has not read those manager-local files. The appended immutable proof-history fixture preserves the notice and named paths.

| Gate | Manager result at that head | Remaining proof |
| --- | --- | --- |
| `marketing-baseline-diagnostics` | FAIL, exit 1; `shutil.Error` / `Errno 28` during disposable-copy setup | Unplanted preflight and all 13 baseline cases on revised head |
| `marketing-candidate-diagnostics` | FAIL, exit 1; same recursive generated-repo-link copy failure | Unplanted preflight and all 13 candidate cases on revised head |
| `marketing-diagnostic-parity` | NOT_RUN; both dependencies failed | Unchanged case/outcome/primary-location comparison after both producers succeed |
| All other 66 steps | PASS, including 52 synthetic fixtures, Marketing full snapshot parity/no-op/revert, Dev pinned stock checks/independent slice/both retained 16-test environments, source and declared-v0.4.0 Otto checks | Preserve these exact-head claims; rerun the full inventory on the new head |

The failure occurred before the unplanted preflight and any paired case. It supplies no diagnostic acceptance/refusal result. The bounded repair adds `symlinks=True` at both copy stages and retains all generated files and existing checks. No runner step, adapter containment condition, case definition or parity assertion changes.

Two new nested-link regressions bring the suite to **54**. Both roles exercise the real harness/evaluator/configured-module path with tiny synthetic contained providers; only workspace discovery and known reference identities are fixture-controlled. They assert the preflight and all 13 authored case documents reach their registered checks, generated regular bytes and relative/absolute link text survive both stages, and the original source manifest is unchanged. A traversal guard fails at the first attempted symlink descent if the copy regresses, before recursive copying can exhaust disk. The synthetic providers deliberately refuse planted documents, so these regressions require exit 1 and a FAIL report; they prove copy/orchestration and located refusal propagation, not consumer diagnostic parity.

The manager will rerun the unchanged 69-step inventory at the new READY-PROOF head in a fresh directory. Completed disposable clones/environments may be reclaimed while preserving reports and logs. No consumer source checkout or HB-2a preserved worktree is touched by this repair. Two bounded helpers authored the new regression and independently reviewed its static behavior; the copy contract and proof claims remained this author's decisions.

## Claims left with the manager

Run the full 69-step exact-head command inventory and record every exit and unavailable command. New-head claims left: 54 synthetic tests, both unplanted diagnostic preflights and all 13 paired cases, unchanged diagnostic parity, and the complete rerun of the 66 previously passing gates (including Marketing check/full-view/record/edge/no-op/stale/revert, six original Marketing tests, Dev pinned checks/127-plan bindings/selected rows/HP-1/131 frozen memberships and both retained 16-test environments, source and declared-v0.4.0 Otto skills/check). The prior 66 passes remain valid evidence only at `1e6608c3...`; they do not discharge the failed diagnostic gate. The contract-only merged-project skills/check remains the manager's later landing proof. No readiness, consent, live issue existence, host delivery, package publication or consumer adoption is claimed.

# P1-1 — Read-model baseline freeze

**Card:** P1-1 (read-only; evidence directory only). **Base:** `banodoco/otto` @ `a38ae500a9e26aa2857e3b637d9939f02975e5cd` (2026-12-21); project-declared framework pin `c2667fc1ec7e`, which is **270 commits behind** the base — all `path:line` rows below are read at the **base**, per the Lead's *"private-reach ledger matching current `main`"* (`#175/7928266965`).

## 1. Import-graph scopes

Declared in `plan.md`: **130** framework files / **127** non-test-non-dev / **121** graphed.

| Scope | Definition used here | Command | Measured |
| --- | --- | --- | --- |
| Framework files | every `*.py` under `otto/` and `deploy/`, excluding `__pycache__` | `find otto deploy -name '*.py' -not -path '*__pycache__*' \| wc -l` | **130** ✓ |
| Non-test, non-dev | framework files minus test/dev-only modules | see §3 | **not reproducible** — recipe is in Dossier A §A6, absent from this repo |
| Graphed | modules reached from package entrypoints | see §3 | **not reproducible** — recipe is in Dossier A §A6, absent from this repo |

The **130** figure reproduces exactly as `otto/**/*.py ∪ deploy/**/*.py`. The partition into **127** and **121** requires the exact inclusion/exclusion rule in **Dossier A §A6**, which is not a file in `banodoco/otto`; P1-1 cannot freeze those two numbers deterministically without it. **Located gap:** Lead to supply Dossier A §A6 (or ratify the mechanical definition above) before the 127/121 counts are frozen. Recorded as a finding, not guessed.

## 2. Pin fixtures (read-path neutrality fixtures)

| Fixture | Pin | Role |
| --- | --- | --- |
| `astrid-marketing` main (`mkt_main`) | `2c444949` (v0.3.0) | older declaration vocabulary |
| `astrid-marketing` adoption (`mkt_adopt`) | `31249c4d` (v0.5.0) | current declaration vocabulary |

Both are consumer checkouts read **read-only** by P1; neither is cloned or mutated here (P1 is read-only over consumers; external network is out of this tick's scope).

## 3. Private-reach ledger

Every **cross-module** reach from a framework file to a `_`-prefixed (private) symbol, at `a38ae500a9e26aa2857e3b637d9939f02975e5cd`: **160 reaches** across **24 distinct target modules**. Reproduce: static `ast` scan for `ImportFrom` nodes whose imported name begins with a single `_` (script `reaches.py`).

Distribution by target module:

| Target module | Reaches |
| --- | --- |
| `.contribution` | 28 |
| `.config` | 22 |
| `.records` | 16 |
| `.delivery_guards` | 10 |
| `.skills.builder` | 9 |
| `.templates` | 9 |
| `.declarations` | 7 |
| `.views` | 6 |
| `.dispatch_capacity` | 6 |
| `.dispatch_state` | 6 |
| `.boards` | 6 |
| `.effects` | 5 |
| `otto.calibration.corpus` | 5 |
| `.builder` | 5 |
| `.checks` | 4 |
| `.skills` | 4 |
| `.cli` | 3 |
| `.dispatch_admission` | 2 |
| `.markdown` | 2 |
| `.skills.documents` | 1 |
| `.ids` | 1 |
| `.contribution_auto_merge` | 1 |
| `.contribution_setup` | 1 |
| `.delivery` | 1 |

### Rows

| Site (`path:line`) | Reach |
| --- | --- |
| `otto/builtins.py:20` | `from .declarations import _MISSING` |
| `otto/builtins.py:20` | `from .declarations import _actor` |
| `otto/builtins.py:20` | `from .declarations import _allowed` |
| `otto/builtins.py:20` | `from .declarations import _canonical_role_word` |
| `otto/builtins.py:20` | `from .declarations import _field_value` |
| `otto/builtins.py:20` | `from .declarations import _find_tables` |
| `otto/builtins.py:23` | `from .effects import _cell_value` |
| `otto/calibration/capture.py:25` | `from otto.calibration.corpus import _canonical_kind` |
| `otto/calibration/capture.py:25` | `from otto.calibration.corpus import _check_from` |
| `otto/calibration/capture.py:25` | `from otto.calibration.corpus import _rubric_from` |
| `otto/calibration/capture.py:25` | `from otto.calibration.corpus import _validate_case_id` |
| `otto/calibration/capture.py:25` | `from otto.calibration.corpus import _validate_rel_path` |
| `otto/checks.py:375` | `from .delivery_guards import _project_done` |
| `otto/checks.py:375` | `from .delivery_guards import _state` |
| `otto/checks.py:536` | `from .delivery_guards import _present` |
| `otto/checks.py:536` | `from .delivery_guards import _sha` |
| `otto/checks.py:596` | `from .skills.builder import _output_root` |
| `otto/checks.py:846` | `from .records import _value_tokens` |
| `otto/checks.py:1550` | `from .config import _suspend_workspace_input_capture` |
| `otto/checks.py:1596` | `from .records import _live_lines` |
| `otto/checks.py:1671` | `from .records import _load_bound_records` |
| `otto/checks.py:1682` | `from .config import _suspend_workspace_input_capture` |
| `otto/checks.py:1707` | `from .config import _suspend_workspace_input_capture` |
| `otto/chunks.py:32` | `from .checks import _matches` |
| `otto/cli.py:1481` | `from .skills.builder import _assert_package_dir` |
| `otto/cli.py:1481` | `from .skills.builder import _output_root` |
| `otto/cli.py:2218` | `from .skills.documents import _lookup` |
| `otto/cli.py:2219` | `from .skills.builder import _real_anchors` |
| `otto/cli.py:2867` | `from .config import _read_validator` |
| `otto/cli.py:2884` | `from .config import _DURATION` |
| `otto/cli.py:3164` | `from .config import _read_validator` |
| `otto/config.py:33` | `from .skills import _checkout_relative_path` |
| `otto/config.py:33` | `from .skills import _legacy_path` |
| `otto/config.py:33` | `from .skills import _single_name` |
| `otto/config.py:33` | `from .skills import _validate_generated_header` |
| `otto/config.py:1972` | `from .checks import _DeclaredBatchProvider` |
| `otto/contribution.py:21` | `from .effects import _api` |
| `otto/contribution.py:21` | `from .effects import _repository` |
| `otto/contribution.py:22` | `from .ids import _IDENTITY_PATTERNS` |
| `otto/contribution.py:767` | `from .contribution_auto_merge import _check_destination` |
| `otto/contribution_auto_merge.py:20` | `from .config import _read_validator` |
| `otto/contribution_auto_merge.py:21` | `from .contribution import _branch` |
| `otto/contribution_auto_merge.py:21` | `from .contribution import _identity` |
| `otto/contribution_auto_merge.py:21` | `from .contribution import _inspect` |
| `otto/contribution_auto_merge.py:21` | `from .contribution import _number` |
| `otto/contribution_auto_merge.py:21` | `from .contribution import _path` |
| `otto/contribution_auto_merge.py:21` | `from .contribution import _plain` |
| `otto/contribution_auto_merge.py:21` | `from .contribution import _repo` |
| `otto/contribution_auto_merge.py:21` | `from .contribution import _sha` |
| `otto/contribution_auto_merge.py:21` | `from .contribution import _snapshot` |
| `otto/contribution_auto_merge.py:21` | `from .contribution import _text_sha` |
| `otto/contribution_auto_merge.py:21` | `from .contribution import _tree` |
| `otto/contribution_auto_merge.py:21` | `from .contribution import _verified_author` |
| `otto/contribution_auto_merge.py:25` | `from .effects import _api` |
| `otto/contribution_auto_merge.py:237` | `from .contribution_setup import _settings_holds` |
| `otto/contribution_intake.py:16` | `from .contribution import _blob` |
| `otto/contribution_intake.py:16` | `from .contribution import _branch` |
| `otto/contribution_intake.py:16` | `from .contribution import _identity` |
| `otto/contribution_intake.py:16` | `from .contribution import _number` |
| `otto/contribution_intake.py:16` | `from .contribution import _pages` |
| `otto/contribution_intake.py:16` | `from .contribution import _path` |
| `otto/contribution_intake.py:16` | `from .contribution import _plain` |
| `otto/contribution_intake.py:16` | `from .contribution import _repo` |
| `otto/contribution_intake.py:16` | `from .contribution import _snapshot` |
| `otto/contribution_intake.py:16` | `from .contribution import _tree` |
| `otto/contribution_intake.py:21` | `from .records import _live_lines` |
| `otto/contribution_intake.py:226` | `from .contribution import _text_sha` |
| `otto/contribution_setup.py:17` | `from .contribution import _branch` |
| `otto/contribution_setup.py:17` | `from .contribution import _number` |
| `otto/contribution_setup.py:17` | `from .contribution import _path` |
| `otto/contribution_setup.py:17` | `from .contribution import _repo` |
| `otto/contribution_setup.py:17` | `from .contribution import _sha` |
| `otto/declarations.py:21` | `from .config import _path_reason` |
| `otto/declarations.py:23` | `from .records import _live_lines` |
| `otto/declarations.py:24` | `from .templates import _tables` |
| `otto/declarations.py:24` | `from .templates import _task_cell` |
| `otto/declarations.py:178` | `from .config import _read_validator` |
| `otto/declarations.py:1124` | `from .cli import _workspace_registry` |
| `otto/delivery.py:16` | `from .config import _Validator` |
| `otto/delivery.py:21` | `from .templates import _matches` |
| `otto/delivery.py:255` | `from .delivery_guards import _ref` |
| `otto/delivery.py:255` | `from .delivery_guards import _release_context` |
| `otto/delivery.py:255` | `from .delivery_guards import _verify_release` |
| `otto/delivery_guards.py:24` | `from .records import _live_lines` |
| `otto/delivery_guards.py:26` | `from .templates import _tables` |
| `otto/delivery_guards.py:1177` | `from .config import _Validator` |
| `otto/delivery_guards.py:1178` | `from .records import _header_fields` |
| `otto/delivery_guards.py:1178` | `from .records import _title` |
| `otto/delivery_guards.py:1179` | `from .templates import _base_commit` |
| `otto/delivery_guards.py:1179` | `from .templates import _matches` |
| `otto/delivery_guards.py:1371` | `from .delivery import _regular_bytes` |
| `otto/delivery_navigation.py:10` | `from .records import _read_source` |
| `otto/delivery_navigation.py:12` | `from .views import _blank_fences` |
| `otto/delivery_navigation.py:12` | `from .views import _block_regions` |
| `otto/delivery_navigation.py:12` | `from .views import _now_label` |
| `otto/delivery_navigation.py:141` | `from .views import _with_marker` |
| `otto/dispatch_admission.py:11` | `from .dispatch_capacity import _hash` |
| `otto/dispatch_admission.py:11` | `from .dispatch_capacity import _json` |
| `otto/dispatch_admission.py:11` | `from .dispatch_capacity import _lane` |
| `otto/dispatch_admission.py:11` | `from .dispatch_capacity import _require` |
| `otto/dispatch_admission.py:11` | `from .dispatch_capacity import _token` |
| `otto/dispatch_capacity.py:1179` | `from .dispatch_state import _receipt_matches` |
| `otto/dispatch_capacity.py:1316` | `from .dispatch_admission import _config_key` |
| `otto/dispatch_capacity.py:1368` | `from .dispatch_state import _event` |
| `otto/dispatch_capacity.py:1368` | `from .dispatch_state import _task_event` |
| `otto/dispatch_capacity.py:1446` | `from .dispatch_admission import _config_key` |
| `otto/dispatch_capacity.py:1630` | `from .dispatch_state import _event` |
| `otto/dispatch_capacity.py:1630` | `from .dispatch_state import _task_event` |
| `otto/dispatch_capacity.py:1843` | `from .dispatch_state import _receipt_matches` |
| `otto/dispatch_commands.py:14` | `from .declarations import _canonical_role_word` |
| `otto/effects.py:326` | `from .dispatch_capacity import _promotion_outcome` |
| `otto/effects.py:1114` | `from .boards import _continuation_link` |
| `otto/effects.py:1272` | `from .boards import _continuation_link` |
| `otto/effects.py:1333` | `from .boards import _MAX_SEGMENTS` |
| `otto/gh.py:39` | `from .effects import _repository_name` |
| `otto/health.py:78` | `from .boards import _payload_digest` |
| `otto/health.py:78` | `from .boards import _validate_header_value` |
| `otto/landing_scope.py:23` | `from .checks import _matches` |
| `otto/pipelines.py:11` | `from .config import _Validator` |
| `otto/pipelines.py:11` | `from .config import _inside` |
| `otto/policies.py:52` | `from .checks import _matches` |
| `otto/records.py:16` | `from .config import _inside` |
| `otto/shared_reads.py:36` | `from .boards import _DELIVERED_STATES` |
| `otto/skills/documents.py:340` | `from .builder import _active_lines` |
| `otto/skills/documents.py:382` | `from .builder import _active_lines` |
| `otto/skills/documents.py:635` | `from .builder import _rewrite_links` |
| `otto/skills/installer.py:9` | `from .builder import _assert_package_dir` |
| `otto/skills/installer.py:9` | `from .builder import _inherited_marker` |
| `otto/software_lifecycle.py:279` | `from .delivery_guards import _graph` |
| `otto/software_lifecycle.py:303` | `from .delivery_guards import _graph` |
| `otto/software_lifecycle.py:338` | `from .delivery_guards import _project_done` |
| `otto/tables.py:25` | `from .records import _live_lines` |
| `otto/tables.py:26` | `from .templates import _cells` |
| `otto/tables.py:26` | `from .templates import _tables` |
| `otto/tables.py:26` | `from .templates import _task_cell` |
| `otto/templates.py:32` | `from .config import _path_reason` |
| `otto/templates.py:36` | `from .records import _live_lines` |
| `otto/templates.py:36` | `from .records import _read_source` |
| `otto/templates.py:250` | `from .cli import _workspace_registry` |
| `otto/transitions.py:65` | `from .cli import _workspace_registry` |
| `otto/views.py:357` | `from .config import _read_validator` |
| `otto/views.py:370` | `from .config import _workspace_input_digest` |
| `otto/views.py:550` | `from .config import _capture_workspace_inputs` |
| `otto/views.py:550` | `from .config import _workspace_input_digest` |
| `otto/views.py:682` | `from .records import _live_lines` |
| `otto/views.py:866` | `from .markdown import _heading_spans` |
| `otto/views.py:867` | `from .records import _live_lines` |
| `otto/views.py:886` | `from .records import _read_source` |
| `otto/views.py:1265` | `from .records import _read_source` |
| `otto/views.py:1361` | `from .config import _InputReadProvenanceError` |
| `otto/views.py:1361` | `from .config import _capture_workspace_inputs` |
| `otto/workstreams.py:211` | `from .config import _read_validator` |
| `otto/workstreams.py:337` | `from .markdown import _heading_spans` |
| `otto/workstreams.py:338` | `from .views import _blank_fences` |
| `otto/workstreams.py:338` | `from .views import _index_parts` |
| `otto/workstreams.py:386` | `from .skills.builder import _real_anchors` |
| `otto/workstreams.py:474` | `from .skills.builder import _LINK` |
| `otto/workstreams.py:474` | `from .skills.builder import _active_lines` |
| `otto/workstreams.py:474` | `from .skills.builder import _mask_code_spans` |
| `otto/workstreams.py:500` | `from .skills.builder import _rewrite_links` |

## 4. Dossier A §A6 cross-check

The three reaches `inputs.md` attributes to Dossier A §A6 — `otto/config.py:2249`, `otto/views.py:1353`, `otto/checks.py:1550` — are the `_capture_workspace_inputs` / `_suspend_workspace_input_capture` backedge sites. Re-read at the **pin** `c2667fc1ec7e`:

| Declared row | At pin `c2667fc1ec7e` | Verdict |
| --- | --- | --- |
| `otto/views.py:1353` | `views.py:1354` — `from .config import _InputReadProvenanceError, _capture_workspace_inputs` | ✓ (off by one line) |
| `otto/checks.py:1550` | `checks.py:1550` — `from .config import _suspend_workspace_input_capture` | ✓ exact |
| `otto/config.py:2249` | `config.py:2252` — `with _capture_workspace_inputs(root) as reads:` (the symbol's own local use, not a cross-module reach) | ✓ (same site; intra-module) |

At the **base** the two cross-module sites have moved: `views.py:1361` and `checks.py:1550/1682/1707` — all now caught by the §3 ledger.

## 5. Verdict

Framework-file count (**130**) freezes cleanly and reproduces by command. The private-reach ledger (**160 rows**, 24 modules) is fully resolved to `path:line` and verifies/corrects all three Dossier A §A6 rows. The **127/121** graph partitions stay **unfreezable** until Dossier A §A6 is supplied or the definition above is ratified — the one located gap this card reports.

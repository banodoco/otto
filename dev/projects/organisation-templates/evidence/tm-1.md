# TM-1 — Template model, empty base, inheritance and upgrade contract

**Project:** Organisation templates  
**Task:** TM-1 · Route S · Read-only contract  
**Author:** `tm-1-author`  
**Otto base:** `2e3ab530dd7a2bf9f913f301693c81983263ca10`  
**Otto correction base:** `dda12638f96e6771f74b2390e3c2b69d701f75dc`  
**Disposition:** Author correction for RS1.1 and RS1.2. The published RS1 HOLD stands, 1 of 1 rounds used. Open decisions and their owners are recorded in §9.

## 1. Decision and evidence boundary

Otto should create a usable workspace without selecting an operating model. The empty base retains Foundation's identity, source pin, entry point, stand-up interview and default-on vision structure. An organisation chooses a versioned bundle of declarations and guidance. Its workspace retains its own records, decisions, product bindings and explicitly permitted overrides.

The contract preserves Foundation's shipped vocabulary and the existing `goal` identities. It proposes no automatic terminology migration.

The governing decisions are O3 and D1 in `O:dev/projects/organisation-templates/inputs.md`, the standing rulings in `O:dev/releases/organisations/briefs/templates.md`, and the Foundation records in §2. The project card and focused proof are in `O:dev/projects/organisation-templates/tasks.md`, TM-1.

### Immutable sources

Throughout this document, `O:`, `OC:`, `A:` and `M:` qualify a repository-relative path with the following exact checkout and commit. Multiple paths under one prefix have the same commit.

| Prefix | Repository and checkout | Commit |
|---|---|---|
| `O:` | `banodoco/otto` at `/Users/peteromalley/Documents/Codex/2026-12-11/can/work/templates-run/work/tm-1` | `2e3ab530dd7a2bf9f913f301693c81983263ca10` |
| `OC:` | `banodoco/otto` correction checkout at `/Users/peteromalley/Documents/Codex/2026-12-11/can/work/templates-run/work/tm-1-correction` | `dda12638f96e6771f74b2390e3c2b69d701f75dc` |
| `A:` | `banodoco/astrid-dev` sparse checkout at `/Users/peteromalley/Documents/Codex/2026-12-11/can/work/scout/astrid` | `f3f390c9cca53c32b9cc3390fbf3bb42be305c63` |
| `M:` | Astrid Marketing at `/Users/peteromalley/Documents/Codex/2026-12-11/can/work/templates-run/inputs/marketing`, restricted to `templates/` and `pipelines/` | `d81275ff9def01aa452aaada0af783d49b2ea294` |

The three original study HEADs were checked. A read-only comparison of selected evidence files against their Git blob identities found no differences across 128 Otto files, 40 astrid-dev files and 17 Marketing files. The manifest and pipeline observations below come from those inputs. The earlier planning snapshots in `O:dev/projects/organisation-templates/inputs.md` are historical context.

The RS1.1 and RS1.2 correction uses `OC:`, `A:` and `M:`. The correction checkout adds the original TM-1 evidence and published review report to `O:`. The findings and focused proof are in `OC:dev/projects/organisation-templates/evidence/rs1-round-1.md:51–86`, also [#134/7641648092](https://github.com/banodoco/otto/issues/134#issuecomment-7641648092). The correction preserves the reviewed candidate's other contract decisions.

The design's independent assessment returned HOLD on end-to-end parity. Its dispositions adopt the smaller empty base, require two workspaces before promoting content or hooks, and retain specialist procedures locally. The current project pack governs where a proposal and its disposition differ.

Sources: `O:dev/proposals/otto-only-organisation/design.md` §§2, 4, 6–7, `O:dev/proposals/otto-only-organisation/dispositions.md` findings 1–3 and 7–8, `O:dev/proposals/otto-only-organisation/evidence/independent-map.md` and `O:dev/proposals/otto-only-organisation/evidence/sense-check.md` findings 7–8.

## 2. Shipped Foundation decision

The following records establish the baseline against which this contract is checked.

| Decision or receipt | Consequence for TM-1 |
|---|---|
| Foundation owner decisions D-operating-layer and D-default-generic, `O:dev/projects/complete-workspace-foundation/inputs.md` | Retain the operating contract, anchored settings, inherited guidance and configurable vision structure. |
| [Foundation RS1-F2 disposition](https://github.com/banodoco/otto/issues/57#issuecomment-7369436321), task `18cf64adc8ba288adf3c59d7aa47c7566bcc4685` | Reuse the common pack and loop, preserve existing authored material, and require a second use for additional common content. |
| [F-4 merge](https://github.com/banodoco/otto/issues/57#issuecomment-7375714589), task merge `c472d16e5b2f13a20f129642686d9342931bd41f`, and [F-4 implementation handoff](https://github.com/banodoco/otto/issues/57#issuecomment-7372376050) | Standard and loop share a creation path. Structured vision includes pillars, principles, aspirations, typed gap links and a generated summary. Vision has an off control. |
| [F-3 merge](https://github.com/banodoco/otto/issues/57#issuecomment-7390904567), integrated head `d7bc4464c7a493e1e30fed5fbc9313c63d5320b5` | Preserve setup's source evidence, preview/apply boundary, root and nested workspace behavior and explicit release-pin verification. |
| [Foundation release disposition](https://github.com/banodoco/otto/issues/57#issuecomment-7401328151) and `O:dev/projects/complete-workspace-foundation/tasks.md`, R1.1–R1.3 | Preserve the upgrade front door, refuse an authored vision-summary collision and exclude protected inputs from setup observation. |
| [5 December handover](https://github.com/banodoco/otto/issues/57#issuecomment-7439524619) | Records O3 and D1, including the owner's wording “pillars, goals, gaps”. It leaves the terminology agreement for TM-1. |
| [6 December Foundation closeout](https://github.com/banodoco/otto/issues/57#issuecomment-7461715215), project head `e69234909e3c1e76c92abd363591be35acf7def0` | Foundation remains closed. No task or decision is requested from its former manager. |
| `O:dev/releases/workspace-delivery.md`, Closure, and `O:dev/otto.toml` | The release records published candidate `6587318bf07f201d215f6ca859b29c3777e3d076`, `v0.4.0`, and closure on 10 December. Otto dev declares that pin. The TM-1 study base is a different commit. |

Foundation's historical unchecked D1 in `O:dev/projects/complete-workspace-foundation/inputs.md` is not an approval to change its shipped behavior. Its recorded review dispositions and implementation establish the compatibility baseline. The later owner decision in the Templates project changes which operating defaults a **fresh** workspace selects.

The current lane brief supersedes the older suggestion to consult Foundation's manager. Remaining agreement goes to `otto-lead` under `O:dev/releases/organisations/briefs/templates.md`, Cut line and coordination.

## 3. Goal and aspiration vocabulary

### Existing terms to preserve

| Surface | Exact vocabulary and meaning | Source |
|---|---|---|
| Owner's direction model | **Vision**, **pillars**, **goals**, **gaps**. Goals connect a pillar to observable practice. | `O:dev/vision.md`, especially lines 5–9 and 92–102, `O:dev/projects/organisation-templates/inputs.md`, D1 |
| Otto dev's authored gap | `**Goal:**` links to an existing heading in `vision.md`. | `O:dev/gaps/templates/gap.md`, `O:dev/gaps/new-organisation-needs-a-copy.md`, `O:dev/gaps/pin-bump-misses-copies.md` |
| Foundation subject | Ordered `## Statement`, `## Explanation`, `## Aspirations`, with `### First aspiration` as the example outcome. Applies to a pillar or driving principle. | `O:templates/vision/subject.md`, `O:templates/vision/pillars.md`, `O:templates/vision/principles.md` |
| Foundation aspiration fragment | `### Aspiration title`, followed by the outcome sentence and practical explanation. | `O:templates/vision/aspiration.md` |
| Foundation gap | `**Primary aspiration:**`, `**Supporting aspirations:**`, `**Assessment:**`. The supporting prompt itself uses “goals”. The typed relation is `gap-pillar`, with `primary` and `supporting` roles. | `O:templates/vision/gap.md`, `O:otto/templates.py` `_VISION_DECLARATIONS` |
| Foundation summary | `render_vision_summary` requires the ordered heading `Aspirations` and links its H3 headings. The declared kinds are `vision`, `pillar`, `principle` and `gap`. | `O:otto/templates.py` `starter_files`, `vision_summary_view`, `render_vision_summary` |
| astrid-dev records | Stable `[ids.goal]`, record kind `goal`, `RecordRef("goal", …)`, and `measures` targeting `goal`. Identity payload is `pillar:<subject>/<slug>` or `principle:<subject>/<slug>`. | `A:otto.toml`, `A:scripts/otto_dev.py` lines 126–176 |
| astrid-dev authoring | `## Aspirations`, `**Aspiration:**` and `**Assessment:**`. The gap template explicitly treats the Aspiration key and links as compatibility identifiers for a vision goal. | `A:templates/gap.md`, `A:scripts/vision_subject.py`, `A:scripts/gap_relationships.py` |
| Project outcome | `**Goal:**` is an existing project header describing that project's outcome. | `O:templates/project/plan.md`, `A:templates/project/plan.md`, `M:templates/loop/plan.md`, `O:otto/contribution_intake.py` |

**Compatibility contract.** Preserve every existing key, heading, anchor, record ID, relation endpoint and project header above. Foundation's typed primary link names a pillar. Astrid's `measures` names a goal. Otto dev's gap uses an authored heading link. These representations remain distinct. A shared consumer can resolve the applicable heading and its provenance without inventing a new record for every heading.

The independent sense check explicitly recommends trying the existing heading locator before adding section records. See `O:dev/proposals/otto-only-organisation/evidence/sense-check.md` finding 8 and `O:dev/proposals/otto-only-organisation/dispositions.md` finding 8.

### Proposed wording change, pending agreement

Use **goal** in new explanatory prose for the outcome connecting a pillar to practice. When explaining existing Foundation documents, introduce it as “goal (called an aspiration in the Foundation templates)”.

This proposal changes no serialized vocabulary. In particular, it does not rename `Aspirations`, `Aspiration`, `Primary aspiration`, `Supporting aspirations`, `Goal`, `goal`, `goals`, existing `characteristics` compatibility data, or any heading-derived identity. The operative project decision retains Foundation's shipped terms pending the Lead's ruling in §9.

## 4. Empty base and selected organisation

### 4.1 Fresh workspace boundary

| Surface | Empty base contract | Selected-template or local responsibility | Source |
|---|---|---|---|
| Identity | Declaration schema version, workspace name and skill namespace. | Local naming and destinations. | `O:otto/starter/otto.toml`, `O:otto/config.py` |
| Otto source | Exact Otto commit and available verified release tag. Keep creation-version evidence separately. | Owner selects an authorized pin change. | `O:otto/cli.py` `_verify_release_pin`, `_setup_package`, `_new_workspace`, `O:otto/starter/README.md` |
| Entry point | Human-readable README, agent start and stand-up pointers, directions for locating inherited guidance and selecting a template now or later. | Local vocabulary, product navigation and additional instructions. | `O:otto/starter/README.md`, `O:otto/starter/agent/start.md`, `O:otto/starter/agent/stand-up.md`, `O:guidance/stand-up.md` |
| Vision | Default-on vision, pillar and driving-principle structure, aspiration authoring, gap scaffold, typed pillar links and generated summary. Preserve `--without-vision`. | Actual direction, goals, assessments, gaps and evidence belong to the workspace. | `O:otto/templates.py` lines 1074–1236, `O:templates/vision/`, `O:otto/starter/vision.md` |
| Common mechanism | Loaders, checks, views, command discovery, setup and guidance readers remain installed. Common authority, proof, custody and handoff rules continue to apply. | Local rules may add constraints within accepted authority. | `O:guidance/operating-contract.md`, `O:guidance/workstreams/workspace-setup.md`, `O:dev/projects/organisation-templates/plan.md` §1 |
| Operating model | No selected organisation by default. Available catalogue entries and guidance can be inspected. | Active roles, workstream assignments, project conventions, release process, pipelines, forms, workflows, cadence and host bindings require selection. | `O:dev/proposals/otto-only-organisation/dispositions.md` finding 7, `O:dev/releases/organisations/briefs/templates.md` |
| Repository wiring | No automatic workflow, external action, live skill installation, release enrollment or owner GO. | Explicitly selected, previewed wiring and owner-authorized effects. | `O:otto/starter/README.md`, `O:guidance/workstreams/workspace-setup.md` |

The implementation must distinguish **available**, **selected** and **authorized**. Discovering an installed role does not assign that role. Selecting a release template does not enroll existing projects or grant publication authority.

### 4.2 Existing starter behavior requiring an explicit transition

The observed starter currently contains a project declaration, project navigation, intake and triage material, an agent-test scaffold and generated skills. Its vision-off path removes the structured vision resources and declaration while retaining basic gap, intake and behavioral scaffolding.

The empty default should preserve standalone gap authoring and usable entry points, remove references to omitted structures, and leave the project's operating conventions and optional scaffolds available for deliberate selection. A fresh empty workspace must pass `otto check` with zero operating-model records. An established workspace keeps its existing declarations and files.

Sources: `O:otto/starter/otto.toml`, `O:otto/starter/.github/ISSUE_TEMPLATE/intake.md`, `O:otto/starter/agent-tests/README.md`, `O:otto/starter/gaps/templates/gap.md`, `O:otto/templates.py` `starter_files`, `O:dev/proposals/otto-only-organisation/evidence/sense-check.md` finding 7.

### 4.3 The unread copy

`O:otto/cli.py` `_new_workspace` copies `PACKAGE_ROOT/templates/project` to `projects/templates/project`. The configured default template root is `templates`. `O:otto/templates.py` `discover_templates` reads the installed inventory and that configured workspace root. `_common_source` uses the installed common pack unless `paths.pack_templates` explicitly selects a local replacement.

Consequently, a default starter's copied project folder has no authority over the common pack.

**TM-2 contract.** Stop writing that unused copy. Create new records using the selected manifest and its owned resources. Preserve an existing folder at upgrade, report it as local material and require an explicit disposition before removing or repurposing it. Never silently begin reading an old copy as policy.

Sources: `O:otto/config.py` `_DEFAULT_PATHS`, `O:otto/templates.py` lines 366–382 and 564–574, `O:otto/starter/projects/README.md`, `O:dev/projects/organisation-templates/plan.md` item 8.

### 4.4 Pin and CI disposition

The current `new` interface accepts `--pin-commit` with `--pin-tag` and requires both when supplied. Without them, the current starter can be created without `[otto]`. `otto-version.txt` records the installed version at creation. It cannot establish the exact source commit.

The target empty base retains an exact Otto pin. Obtain it from verified provenance or explicit source selection. A candidate with insufficient evidence must disclose that limitation and require the missing pin before claiming reproducible creation. Preserve compatible commit-only declarations in existing workspaces. Never construct a commit from a version string.

CI remains an explicit `--ci` choice. The existing root workflow verifies the advertised tag, installs the exact commit, checks installed VCS provenance, builds skills and runs `otto check`. Nested workspace wiring belongs at the repository root. CI setup neither starts a workflow nor authorizes automation.

Sources: `O:otto/cli.py` lines 34–54, 549–620 and 891–1060, `O:otto/config.py` `pin`, `O:guidance/workstreams/workspace-setup.md`. This is the contract disposition of [#46](https://github.com/banodoco/otto/issues/46) identified in `O:dev/projects/organisation-templates/plan.md`.

## 5. Manifest contract

The tables distinguish shipped fields from proposed semantic fields. Proposed names describe what the contract must represent. They do not assert that the current parser accepts new TOML keys.

### 5.1 Workspace selection and organisation bundle

| Field or group | Ownership and requirement | Source |
|---|---|---|
| `version` | **Base.** Existing workspace declaration schema version. Keep separate from release versions. | `O:otto/starter/otto.toml`, `O:otto/config.py` |
| `workspace.name`, `workspace.skill_namespace` | **Base identity.** Required and workspace-owned. | `O:otto/config.py`, `O:dev/otto.toml`, `A:otto.toml` |
| `otto.commit`, `otto.tag` | **Base pin.** Commit is the immutable identity. A tag is release evidence when verified. | `O:otto/config.py` lines 961–975, `O:otto/cli.py` `_verify_release_pin` |
| Entry-point and stand-up resource references | **Base entry point.** Retain canonical locations and access to the installed interview. | `O:otto/starter/agent/start.md`, `O:otto/starter/agent/stand-up.md` |
| Vision selection and applicable kinds, paths and relations | **Base direction.** Preserve Foundation's on/off behavior and vocabulary. | `O:otto/templates.py` `_VISION_DECLARATIONS`, `starter_files` |
| Organisation `name`, selected `version`, resolved source commit | **Chosen template.** Optional as a group. Absence means no organisation selected. Catalogue identity and source must resolve together. | `O:dev/projects/organisation-templates/plan.md` items 3–5, `O:dev/proposals/otto-only-organisation/design.md` §6 |
| Record templates and declarations | **Chosen template.** Named record manifests, kind and field bindings, states, relations, pipeline definitions and selected command/check/view registrations. | `O:dev/projects/organisation-templates/tasks.md` TM-3, `O:dev/otto.toml`, `A:otto.toml`, `M:pipelines/production.toml` |
| Guidance | **Chosen template.** Active role and workstream identities, procedures and references, including explicit specializations. | `O:otto/skills/documents.py`, `O:guidance/stand-up.md`, `A:otto.toml` |
| Forms and workflows | **Chosen template.** References to owned resources and declared destinations. Any required repository file is a reviewed projection with explicit ownership. | `O:dev/projects/organisation-templates/plan.md` item 3, `O:guidance/workstreams/workspace-setup.md` |
| Settings | **Chosen template.** Named defaults at stable anchors, or typed values backed by an actual consumer. Local values remain visible. | `O:guidance/settings.md`, `O:dev/proposals/otto-only-organisation/evidence/sense-check.md` finding 7 |
| Allowed overrides | **Chosen template.** Explicit inventory of replaceable, omissible or extensible targets and permitted operations. Unlisted targets are protected. | `O:dev/projects/organisation-templates/plan.md` items 1 and 4, `O:dev/proposals/otto-only-organisation/dispositions.md` finding 7 |
| Actual overrides and binding | **Workspace-owned.** Qualified target, operation and local value or source, with the selected template identity that gives it meaning. | `A:otto.toml` `[guidance.replacements]` and `[paths]`, `O:otto/config.py` lines 1295–1300 |
| Resolution provenance | **Derived evidence.** Effective identity, original and selected source, paths, digests, pin, replacement and extension lineage, and source location for diagnostics. | `O:otto/skills/documents.py` `document_provenance`, `O:otto/templates.py` `project_template_files`, `O:dev/projects/complete-workspace-foundation/evidence/f1-inventory.md` §4.1 |

The organisation manifest composes the existing declaration mechanisms. It does not own another implementation of records, transitions or proof evaluation.

### 5.2 One record manifest model

The existing `O:otto/templates.py` `load_manifest` accepts only `version`, `name`, `workstream` and `documents`. It checks the referenced resource and heading locations. TM-3 generalizes that contract.

| Field | Contract | Source and status |
|---|---|---|
| `version` | Required declaration schema version. Existing integer `1` remains readable. Incompatible schema changes need an explicit version boundary. | `O:otto/templates.py` `load_manifest`, shipped |
| `name` | Required stable lowercase kebab-case name matching the owning template directory. Resolve uniquely within its declared inventory. Preserve reserved built-in names. | `O:otto/templates.py` `load_manifest`, `discover_templates`, shipped |
| `kind` | Required stable declared record kind for the generalized format. Existing project manifests retain their project interpretation. A template name alone cannot identify a kind. | `O:dev/projects/organisation-templates/tasks.md` TM-3, proposed |
| `documents` | Ordered required document declarations. Preserve the existing common project pack plus additional documents. Non-project kinds declare their own applicable shape. | `O:otto/templates.py` `COMMON`, `common_shape`, `load_manifest`, `M:templates/README.md` |
| `documents[].path` | Record-relative destination. Reject traversal, escapes, duplicate normalized paths and file/directory conflicts. | `O:otto/templates.py` `load_manifest`, `project_template_files`, shipped |
| `documents[].source` | Existing contained resource relative to the manifest directory. Resolve from its actual owner. | `O:otto/templates.py` `load_manifest`, shipped |
| `documents[].headings` | Ordered required headings, unique and nonempty where declared. Validate both the example source and instantiated document, preserving existing common-pack rules. | `O:otto/templates.py` `_heading_problem`, `_pack_errors`, shipped |
| `documents[].task_reference_field` | Optional existing field identifying exactly one real task in the owning project. Only meaningful for a kind with that task contract. | `O:templates/loop/template.toml`, `A:templates/project/sweep/template.toml`, shipped |
| `workstream` | Required authoritative procedure, with a resolvable source and optional checked anchor. Preserve current owner-relative Markdown references and resolve the effective canonical identity. | `O:otto/templates.py` `load_manifest`, `O:templates/standard/template.toml`, shipped and generalized |
| `commands` | Declared command names relied upon by the template. An empty list means no dependency. Resolve each through the applicable command or transition registry. | `O:dev/projects/organisation-templates/plan.md` item 2, `A:scripts/otto_dev.py` `register_dev_transitions`, proposed |
| `checks` | Declared check names relied upon by the template, resolved against actual registrations. Retain the local check's owner and invocation boundary. | `O:dev/delivery.py` `register_checks`, `A:scripts/otto_dev.py` `register_dev_checks`, proposed |

Every record-manifest field belongs to the available or selected template inventory. The empty base retains the reader and Foundation's own direction scaffold. No organisation manifest is required to express workspace identity.

**Resolution rules.** Resolve kind, documents, workstream, commands and checks before admitting a selection. Reject unknown keys, unsupported schema versions, duplicate names, missing kinds, invalid targets, missing anchors and unavailable dependencies with the offending source path and line. Do not execute arbitrary manifest text to discover whether a command exists. Keep inherited definitions separate from newly authored instances.

For legacy projects retain the single live header `**Template:**`, the implicit `standard` selection and the base-aware refusal of a silently removed explicit nonstandard selection. Preserve `paths.pack_templates` as the existing explicit whole-common-pack replacement, with no fallback to individual package files.

Sources: `O:otto/templates.py` lines 228–323, 401–426, 564–601, 775–905 and 961–1071, `O:dev/projects/complete-workspace-foundation/evidence/f1-inventory.md` §4.5.

### 5.3 Concrete inventory and adoption examples

All five present manifests were read. Their workstream targets and named anchors exist, and their additional source documents contain the declared headings in order.

| Existing manifest | Workstream | Additional document |
|---|---|---|
| `O:templates/standard/template.toml` | `guidance/workstreams/plan.md#procedure` | None beyond the common pack |
| `O:templates/loop/template.toml` | `guidance/workstreams/iterate.md#live-loops` | `rounds.md` |
| `A:templates/project/qualification/template.toml` | `agent/shared/workstreams/release-qualification.md#procedure` | `checks.md` |
| `A:templates/project/speed/template.toml` | `agent/roles/manager/speed.md#procedure` | `costs.md` |
| `A:templates/project/sweep/template.toml` | `agent/roles/manager/sweep.md#procedure` | `items.md` |

The four additional documents all declare `task_reference_field = "Standing task"`. Actual selections include `A:plans/122-release-17-friction-sweep/plan.md` with `items.md` referencing `SW-1`, and `A:plans/124-release-17-qualification/plan.md` with `checks.md` referencing `QP-1`. The corresponding `tasks.md` files contain those tasks.

**RS1.1 — Second witness established.** Two workspaces use the complete relationship in §7 row 5. Each has an additional authored document, an identifiable procedure governing the work and a standing-task field resolving to exactly one actual task in the owning project. The procedure can be traced through the project's authoritative inputs as well as directly from the document. The means of selecting and enforcing that relationship differ.

- **astrid-dev qualification.** `A:plans/124-release-17-qualification/plan.md:17` selects `qualification`. `A:templates/project/qualification/template.toml:3–9` binds `checks.md`, its headings and `Standing task` to `agent/shared/workstreams/release-qualification.md#procedure`. `A:plans/124-release-17-qualification/checks.md:3–5` names `QP-1` and links the qualification workstream. `A:plans/124-release-17-qualification/tasks.md:9` contains the single `QP-1` card, scoped to running that checklist, reconciling claims and routing red rows. `A:agent/shared/workstreams/release-qualification.md:17–21,34` identifies the board, procedure and standing checklist task.
- **Otto change-aware validation.** `OC:dev/projects/change-aware-validation/costs.md:3–5` names `CI-6`, preserves the speed-plan method and directs the reader to the project's authority in `plan.md` and `inputs.md`. `OC:dev/projects/change-aware-validation/tasks.md:20` contains the single `CI-6` standing speed-round card. It links back to `costs.md`, requires tracing the action, fixing the largest demonstrated in-scope cost and remeasuring, and records the owner-approved exhausted-scope close. `OC:dev/projects/change-aware-validation/inputs.md:48,59` expressly retains the supporting costs record with Otto's standard pack and cites the speed workstream. `OC:dev/projects/change-aware-validation/plan.md:47,62` connects the measurement record to the work and completion criteria.

The speed-workstream reference at `OC:dev/projects/change-aware-validation/inputs.md:59` identifies `banodoco/astrid-dev` `agent/roles/manager/speed.md` at historical commit `4d9a9781e595c21fc56c5b54db427986c0756b85`. The procedure inspected for this correction is `A:agent/roles/manager/speed.md:9,13,17–27,54–57` at `f3f390c9cca53c32b9cc3390fbf3bb42be305c63`. It describes the standing round task, costs board, trace/fix/remeasure procedure and budget or owner-agreed exhaustion stops reflected in the Otto card. The historical commit is recorded as the project's cited source. No comparison of the two procedure revisions or claim of identical contents is made.

Otto's supporting record establishes the second actual use of the document/procedure/task relationship. It supplies no evidence that Otto installed or selected the `speed` template, or that its loader enforced the additional document against a speed manifest. The selected qualification manifest and the standard pack with an authored supporting record remain distinct.

**RS1.2 — Shared costs-record format.** `A:templates/project/speed/template.toml:5–9` declares `costs.md`, the `Standing task` field and six ordered headings. The following comparison uses the Astrid source document and the populated Otto record at the §1 correction pins.

| Declared field or heading | `A:templates/project/speed/costs.md` | `OC:dev/projects/change-aware-validation/costs.md` |
|---|---|---|
| `Standing task` | Line 3, example `SP-1` | Line 3, `CI-6`, matching `tasks.md:20` |
| `Budget` | Line 7 | Line 7 |
| `Meter` | Line 11 | Line 13 |
| `Floor` | Line 15 | Line 21 |
| `Rounds` | Line 23 | Line 31 |
| `Costs` | Line 31 | Line 38 |
| `Follow-ups` | Line 43 | Line 60 |

The Otto record contains actual measurement evidence. `OC:dev/projects/change-aware-validation/costs.md:17,45–50` records the clean-base serial census of 1,070 IDs, 2,203.123 seconds wall time, two failures and measured cost components. Lines 33 and 85 distinguish the measurements from fixed-fixture rounds. Lines 89–91 record the CI-6 attempts, including the slowest shard moving from 530 seconds to 461 seconds on the kept attempt. `OC:dev/projects/change-aware-validation/inputs.md:40,48` records the owner-approved exhausted-scope close without an accepted budget and retains the standard pack.

The costs-record format therefore has a second workspace witness. The specialist template, its selection and the complete operating procedure have a separate admission decision under §9.1.

**Generalized record cases for TM-3**

- **Piece.** `M:templates/piece/README.md`, `script.md` and `direction.md` describe one record with its own documents and headings. `M:templates/creative-journey/` provides another variant of that kind, including different script and direction sections and a Deliverable column. Its two variants are one workspace witness.
- **Gap.** `O:templates/vision/gap.md` and `A:templates/gap.md` share evidence-based desired/current state and closure evidence. Their vocabulary and additional route requirements remain explicit bindings.
- **Release.** `O:templates/delivery/release.md` and `A:templates/release/release.md` are loose resources. Their selected manifests should identify `release`, the appropriate procedure and relied-upon checks. Neither requires imposing Astrid's numbering on Otto.
- **Loop.** `M:templates/README.md:3,9–12` describes the template format and attributes its loop files to Otto v0.3.0. `M:templates/loop/plan.md:15–19` selects `loop` in the example and adds `Campaign`. Its `inputs.md`, `tasks.md` and `rounds.md` match the corresponding Otto resources byte-for-byte at the study pins. `M:templates/loop/rounds.md:3–5` supplies the example `LOOP-1`, while `M:templates/loop/tasks.md:13–15` contains an empty task table. No Marketing `template.toml` exists. `OC:dev/projects/organisation-templates/plan.md:49` records the missing workstream link. These files establish the shape and reference convention only. The inherited loop must supply its workstream link, with the campaign binding retained separately.
- **Video production.** `M:templates/README.md` identifies `video-production/README.md` as a guide. Its directory alone must not create another record kind or project pack.

The Marketing examples establish actual authored formats and declared pipelines. They do not establish installed behavior, a production run or a successful adoption.

## 6. Inheritance, overrides and generated guidance

### 6.1 Source and precedence

Resolve in the following order.

1. Establish the exact Otto source, package resources, common operating laws and workspace identity.
2. Resolve the selected catalogue entry and its applicable declarations from its pinned source.
3. Validate explicit local bindings and permitted changes against that selection.
4. Compute the effective inventory, including dependency and link resolution, while retaining original-source provenance.
5. Produce checks, navigation, views and skill output from the same inventory.

The owner's actual authorization bounds the assignment. Common laws continue to apply. Accepted local restrictions and run-specific choices may narrow the permitted work. Generated output, an older copied instruction and a template example cannot supply permission or reinstate a superseded rule.

Sources: `O:guidance/operating-contract.md` Precedence and One authoritative home, `O:guidance/settings.md`, `O:otto/skills/documents.py` `discover_documents`, `O:dev/projects/complete-workspace-foundation/evidence/f1-inventory.md` §§4.1–4.5.

### 6.2 Override operations

| Operation | Permitted behavior | Refusal |
|---|---|---|
| Set | Bind an explicitly exposed setting to a valid local value. Retain the default's source and identify the effective value. | Unknown setting, invalid value, missing consumer or attempt to weaken a law. |
| Replace | Name one permitted source and one existing compatible local target. Preserve the original for qualified inspection and history. | Ambiguous targets, duplicate claims, wrong kind or owner, shadowing a reserved name, or replacing a protected common law. |
| Omit | Remove an explicitly optional part from the selected effective inventory. | A required document, command, check, workstream or unresolved dependent would remain. |
| Extend | Name the inherited workstream explicitly and add the local procedure's distinct responsibilities. Preserve both identities. | Missing parent, cycle, incompatible specialization or conflicting authority. |
| Add local material | Use supported workspace declarations, local sources and existing registration interfaces. | Implicit replacement by filename, copied generic policy as a second authority, or an undeclared executable hook. |

The shipped `guidance.replacements` mechanism already checks package-to-workspace direction, kind, owner, uniqueness and protected documents. It keeps declared and effective sources distinguishable. The proposed organisation allow-list adds the template's right to restrict which parts can be changed.

Sources: `O:otto/skills/documents.py` lines 392–499, `O:otto/config.py` lines 1295–1300, `A:otto.toml` `[guidance.replacements]`, `O:guidance/stand-up.md` Author guidance, `O:dev/projects/organisation-templates/plan.md` items 1, 4 and 6.

### 6.3 Workstream structure and authority

Foundation already supports `parent` and `applies_to`. Its current parent graph permits one level and resolves a qualified semantic parent through its validated replacement. Ordinary relative Markdown links retain their source origin.

TM-5's proposed `extends` identifies a specialization chain. Preserve Foundation's existing `parent` grouping semantics. Do not reinterpret a historical parent, ordinary hyperlink or replacement as permission to inherit a new policy.

The effective reader must resolve extension chains deterministically and reject missing sources, cycles and ambiguous authority. The selected base procedure remains available through its qualified identity. A specialization states its additional rules and points to the inherited rule instead of copying its body.

`O:otto/skills/documents.py` `_kind` and `O:otto/views.py` `workstream_index_views` currently special-case `Path("guidance")`. Discovery should recognize the configured source structure, including direct shared workstreams, `shared/workstreams/` and role-owned procedures, independently of the source root's name. Supporting references should remain references.

Generate the following from the effective inventory:

- A role's **Your workstreams**, **Also binds you** and **Settings you use** sections, retaining compatible legacy markers.
- A workstream's reverse links to selected record templates, named command rule sources and agent-test `covers` references.
- The effective source and extension chain behind each displayed rule.

A generated list is never an authority input. Current decisions, consumed review allowances and active holds come from their canonical records.

Sources: `O:otto/workstreams.py` `role_sections` and `render_role_document`, `O:otto/views.py` lines 741–825, `O:otto/agent_tests.py` `coverage`, `O:dev/projects/complete-workspace-foundation/inputs.md` RS1-F4, `O:dev/projects/organisation-templates/tasks.md` TM-5.

## 7. Two-witness ledger

The admission unit is the **shared behavior**. Different filenames, local policies and executable implementations remain separate unless the same requirement is independently evidenced. The ledger records the reusable rule and a counterexample for each. New manifest syntax and upgrade behavior are proposed mechanisms for these uses, with proof still due on their implementation cards.

For row 5, §5.3 establishes a second real use of the complete document/procedure/standing-task relationship. The evidence supports that relationship across a selected specialist pack and a standard pack with a supporting record. Template installation, selection and automatic enforcement remain separate claims. Marketing's example supplies a negative control for the complete relationship.

| Inherited rule and authoritative source | Witness 1 | Witness 2 | Negative example or local boundary |
|---|---|---|---|
| **1. Resolve a workspace against an immutable Otto source.** `O:otto/config.py` `pin`, `O:guidance/workstreams/workspace-setup.md` | `O:dev/otto.toml` pins `6587318bf07f201d215f6ca859b29c3777e3d076` and `v0.4.0`. | `A:otto.toml` pins `bea16be4712545516aba154361527b965ca00f13` without a tag. | Refuse a tag resolving to a different commit. Preserve the existing commit-only declaration without inventing a release tag. |
| **2. Preserve stable record identity while binding local names and paths.** `O:otto/config.py` `compact_kinds`, `records`, `ids`, `O:dev/proposals/otto-only-organisation/design.md` §4 | `O:dev/otto.toml` declares projects under `projects/` and slug releases. | `A:otto.toml` declares projects under `plans/` with adapter-backed `NN-slug` IDs and numeric releases. | Never require Otto's project paths or Astrid's numeric IDs everywhere. |
| **3. Link a gap to an identifiable outcome and assess closure independently.** `O:templates/vision/gap.md`, `O:dev/proposals/otto-only-organisation/evidence/sense-check.md` finding 8 | `O:dev/gaps/new-organisation-needs-a-copy.md` links the relevant goal heading and lists closure evidence. | `A:templates/gap.md`, `A:scripts/gap_relationships.py` require a heading-backed primary aspiration and justified supporting links. | A finished project cannot by itself close the gap. Astrid's exact metadata grammar stays local. |
| **4. Keep a canonical project pack and explicit selection.** `O:otto/templates.py` `select_template`, `common_shape`, `check_pack_shape` | `O:dev/projects/organisation-templates/plan.md`, `inputs.md`, `tasks.md` use the common pack without an explicit alternate selection. | `A:plans/122-release-17-friction-sweep/plan.md` explicitly selects `sweep`. | Refuse a duplicate or fenced selection and a base-aware silent removal of a nonstandard selection. Do not turn a piece into a three-file project. |
| **5. Bind a specialized record to its additional document, procedure and standing task where applicable.** `OC:templates/loop/template.toml:3–9`, `OC:otto/templates.py:262–275,827–838` | `A:plans/124-release-17-qualification/checks.md:3–5` names `QP-1` and links the qualification procedure. `tasks.md:9` contains that standing checklist task. `A:agent/shared/workstreams/release-qualification.md:17–21,34` binds the board and task to the procedure. `plan.md:17` selects `qualification`. | `OC:dev/projects/change-aware-validation/costs.md:3–5` names `CI-6` and preserves the speed method. `tasks.md:20` contains that standing speed-round task and links the record. `inputs.md:48,59` retains the standard pack with the supporting record and cites the speed procedure, compared with `A:agent/roles/manager/speed.md:9,17–27` in §5.3. | Refuse an instantiated reference with no matching task or more than one match. `M:templates/loop/rounds.md:3–5` supplies `LOOP-1` but `M:templates/loop/tasks.md:13–15` has no such task. Refuse a missing required procedure or anchor. The missing Marketing workstream link is recorded in `OC:dev/projects/organisation-templates/plan.md:49`. Supporting-record use confers no specialist template selection. |
| **6. Declare relations and pipelines independently of the record kind's presentation.** `O:dev/projects/organisation-templates/plan.md` items 2–3, `O:templates/delivery/delivery.toml` | `O:dev/pipelines/delivery.toml` links release → lane → project. | `M:pipelines/production.toml` links piece to optional series and channels, and `M:pipelines/campaigns.toml` links work to an optional campaign. | Do not require every piece to have a campaign or every project to be enrolled in release delivery. |
| **7. Depend on registered, named commands and checks.** `O:dev/projects/organisation-templates/tasks.md` TM-3 | `O:dev/delivery.py` `delivery-qualification` consumes `relationship-validity` and `delivery-qualification-policy`. Its use is recorded in `O:dev/releases/workspace-delivery.md`, Closure. | `A:scripts/otto_dev.py` registers `task-claim`, `task-close`, `review-start` and `review-verdict`, links guards to named procedures, and registers `dev-project-addresses`. | Reject a misspelled dependency at its declaration. Leave Astrid's enabler predicate and Otto's package qualification predicates with their consumers. |
| **8. Resolve installed guidance and explicit local specializations through one inventory.** `O:otto/skills/documents.py` `discover_documents`, `O:guidance/stand-up.md` | `O:dev/agent/stand-up.md` locates the installed interview, while `O:dev/agent/start.md` supplies local navigation. | `A:otto.toml` explicitly maps inherited roles and procedures to `workspace:astrid-dev:` identities. | A same-named local file does not silently replace an inherited source. A local `operating-contract.md` cannot cancel a common law. |
| **9. Generate role navigation and trace procedure consumers.** `O:otto/workstreams.py` `role_sections`, `O:otto/views.py` `workstream_index_views`, `O:otto/agent_tests.py` `coverage` | `O:dev/agent-tests/cases/merge-contributor-owner-boundary.md` covers `otto:workstreams/merge` and qualified rule anchors. `O:guidance/workstreams/merge.md` declares its audience. | `A:agent/roles/manager.md` contains generated owned/shared indexes. `A:agent-tests/cases/merge-contributor-owner-boundary.md` covers its local merge procedure. | Refuse a broken covered anchor or duplicate effective index. The earlier upgrade collision `workstream-index-leader` is recorded in `O:dev/proposals/otto-only-organisation/evidence/independent-map.md`, Fresh starter and an upgrade control. |
| **10. Express specialist procedure inheritance explicitly.** `O:dev/projects/organisation-templates/plan.md` item 6, `O:dev/projects/complete-workspace-foundation/inputs.md` RS1-F4 | `O:guidance/workstreams/release-qualification.md` groups under release-lane delivery. `O:dev/releases/organisations/references/astrid-execution.md` specializes inherited procedures with Otto bindings. | `A:agent/roles/manager/speed.md:27` explicitly specializes `live-loop.md`, replacing the round record with its meter and costs board. | The common need is a traceable relationship. The costs-record format is shared (§5.3). Keep the specialist speed selection, operating policy, actual meters, floors and measured costs local (§9.1). Refuse an extension cycle or a replacement-induced self-edge. Existing `parent` is not proof of implemented `extends`. |
| **11. Provide a shared independent proposal sense check.** `O:guidance/workstreams/plan.md` Challenge in proportion to consequence, `O:dev/projects/organisation-templates/tasks.md` TM-5 | `O:dev/proposals/otto-only-organisation/evidence/sense-check.md` and `O:dev/proposals/otto-only-organisation/dispositions.md` record the verdict and disposition of findings. | `A:agent/shared/workstreams/sense-check.md`, `A:plans/127-task-deployer/inputs.md` and its `evidence/sense-check.md` record the proposal critique and adopted findings. | A proposal critique cannot supply implementation GO or a candidate-review verdict. Marketing audience, rights and deliverable questions remain a specialization. |
| **12. Protect authority, exact proof and consumed review allowances.** `O:guidance/operating-contract.md`, `O:guidance/workstreams/review.md` | `O:dev/projects/complete-workspace-foundation/tasks.md` records R as HOLD 1/1 with bounded fixes and no further ACCEPT. | `A:plans/122-release-17-friction-sweep/tasks.md` records R as HOLD, 1 of 1 consumed, followed by R1.1–R1.4. | Reject a stale template, generated list or copied review instruction that resets the count or conceals an open finding. |
| **13. Expose bounded settings while preserving local decisions.** `O:guidance/settings.md`, `O:guidance/workstreams/check-in.md` | `O:dev/releases/organisations/briefs/templates.md` names distinct orchestrator, dispatcher and Lead check-ins. | `A:releases/17/briefs/workspaces.md` binds a 30-minute check-in and an hourly STATUS. | Preserve the actual cadence and authority for each run. Do not impose one schedule or model binding on both. |
| **14. Select release and lane procedures without imposing product release identity.** `O:templates/delivery/README.md`, `O:guidance/workstreams/release-lane-delivery.md`, `O:dev/proposals/otto-only-organisation/dispositions.md` finding 1 | `O:dev/releases/organisations.md` and `O:dev/releases/organisations/briefs/templates.md` use a named release, lane and canonical projects. | `A:releases/17.md`, `A:releases/17/briefs/workspaces.md` and `A:templates/release/lane.md` use a numbered release and a lane brief. | Keep numbering, branch choreography, hardware, approval thresholds and payload validators local. A release entry alone grants no start or publish authority. |
| **15. Upgrade shared resources while preserving authored work and local policy.** `O:dev/projects/complete-workspace-foundation/evidence/f1-inventory.md` §4.5, `O:guidance/workstreams/workspace-setup.md` | `O:dev/otto.toml` and `O:dev/releases/workspace-delivery.md` retain a released pin alongside existing projects and their actual review history. | `A:otto.toml` retains its own pin, local common-pack root and explicit guidance replacements. `A:plans/122-release-17-friction-sweep/tasks.md` preserves a spent review with subsequent corrections. | A new package cannot overwrite those records, turn a local common pack into a partial overlay or infer a new review allowance. |

The last row establishes two real preservation requirements. Foundation's deterministic upgrade exercise is recorded separately in `O:dev/projects/complete-workspace-foundation/evidence/f5-acceptance.md`. Neither that exercise nor these consumer witnesses establish an already implemented organisation-template upgrade.

### Placement for SW-1 and SW-7

The reusable selection mechanism, override validation, workstream resolution, generated links and shared proposal sense check belong to TM. Engineering operating content belongs to the selected software development template.

SW-7 should place the fuller release and lane record templates with the installed delivery resources and their procedures with the inherited delivery guidance. TM supplies their general manifest and resolution mechanism. Retain the current bootstrap and its live callers until SW-7's equivalent inherited procedure and handoff proof have been accepted.

Sources: `O:dev/projects/software-development-template/tasks.md` SW-1 and SW-7, `O:dev/releases/organisations/briefs/templates.md` Context, `O:dev/releases/workspace-delivery.md` Bootstrap lifetime, `O:templates/delivery/README.md`.

## 8. Pinning and upgrade contract

### 8.1 Exact selection

An effective selection identifies the Otto source commit, the catalogue entry, the selected template version and its resolved immutable source. The shipped catalogue can bind its entries to the pinned distribution. A separately named template version must resolve unambiguously within that catalogue.

Record the actual resource origin and content identity. Keep declaration schema version, package version, selected template version, advertised tag, source commit, installed provenance and qualification evidence distinguishable.

Refuse a floating branch, unresolved version, absent catalogue entry, incompatible selection or claimed release identity contradicted by observed provenance. External repository installation and upgrade are deferred to TM-6. No external fetch or fallback is part of this contract.

Sources: `O:otto/cli.py` `_setup_package`, `O:otto/templates.py` `_resource_root`, `O:dev/projects/organisation-templates/tasks.md` TM-4 and TM-6 deferral, `O:dev/projects/organisation-templates/plan.md` items 4–5.

### 8.2 Preview

`otto upgrade` must produce a read-only preview before applying an Otto or selected-template change. Reuse Foundation's setup evidence and exact-preview identity boundary.

The preview must identify:

1. Current and proposed pins, catalogue selections, package observations and immutable resource identities.
2. Workspace and repository roots, applicable source state, current declarations, override definitions, affected files and their before/after identities.
3. Every added, removed or changed effective template, document requirement, heading, kind, relation, pipeline, command, check, setting, role, workstream, form, workflow and generated target.
4. Changed inherited behavior even when no corresponding workspace file changes.
5. The result for each existing override, including retained overrides, newly shadowed changes, incompatible replacements, removed targets and required owner decisions.
6. Existing authored records and local resources to preserve, including historical selections, task progress, review consumption, evidence, holds, owner decisions and uncommitted material within the setup observation boundary.
7. Invalid references, ambiguous selections, unsupported migrations, generated-file ownership collisions and any other refusal.
8. The proposed effects, proof required after apply and a preview identity covering the observed inputs and requested changes.

For inherited definitions, the preview reports the difference between resolved versions. It does not propose writing a second authored policy tree into the workspace.

Sources: `O:otto/cli.py` `preview_setup`, `O:guidance/workstreams/workspace-setup.md`, `O:dev/projects/organisation-templates/tasks.md` TM-4, `O:dev/gaps/pin-bump-misses-copies.md`.

### 8.3 Apply and recovery

Apply requires the exact reviewed preview and applicable authority. Re-observe the source, selection, local obligations, target ownership and resource identities immediately before effects. Refuse stale inputs or unresolved conflicts before mutation.

Apply only the reviewed pin, declaration and owned-output changes. Inherited behavior resolves from the selected source. New authored records use the newly selected templates. Existing authored records retain their contents and historical identities. Required shape changes that need migration must be exposed separately and cannot be silently applied to history.

Preserve explicit overrides across compatible versions. If a target is removed, renamed, made mandatory or loses its permission to be overridden, retain the old binding and report a conflict. Never silently discard, reinterpret or redirect it.

Use existing generated-target ownership rules, including the exact first-line marker for an existing `vision/summary.md`. Preserve an authored or foreign destination. A previously copied template or matching file contents do not establish ownership.

Record actual completed, failed, uncertain and unattempted effects. Stop at a failed effect, inspect partial state and refresh the preview before recovery. A converged repeat must report no changes. Restoring a previous pin or reviewed output requires independently confirmed authority and current matching inputs. No blanket rollback of subsequently authored work is permitted.

Sources: `O:otto/cli.py` `apply_setup` and `_setup_account`, `O:otto/views.py` `_require_owned_target`, `O:otto/templates.py` `vision_summary_view`, `O:guidance/workstreams/workspace-setup.md`, `O:dev/projects/complete-workspace-foundation/evidence/f1-inventory.md` §4.5.

### 8.4 Required discriminating proof

These are acceptance cases for later cards. They were not executed as TM-1 implementation tests.

| Card | Positive case | Negative or preservation control |
|---|---|---|
| TM-2 | Empty creation with vision on and off, a later deliberate selection, and each shipped catalogue entry passing `otto check`. | No implicitly active roles, workflows or release enrollment. No unread project copy. Refuse an unverifiable claimed pin and an existing destination. |
| TM-3 | Load a piece, gap and release using declared kinds and their own documents. Retain existing project selections. | Missing command, workstream, anchor or check reported at the offending declaration. Missing required document and the wrong kind refuse. |
| TM-4 | Two populated workspaces share a pinned entry. Upgrade across two versions with a common guidance change, a changed default and an explicit local override. Show both previews, retained override, unchanged authored content and a repeat no-op. | Reject an unavailable override target, changed preview input, ambiguous replacement, foreign generated target and incompatible declaration. Preserve an existing hold and spent review. |
| TM-5 | Resolve a base procedure and specialization chain through role lists and template, command and case backlinks. Rename the configured source root without changing discovery. | Refuse cycles and broken references. A stale copy must not restore a superseded instruction, old role selection or consumed review round. |
| TM-7 | After DS-9, compare Marketing declarations, checks and views on a disposable candidate and demonstrate restoration. | No live pin change. Preserve owner decisions, post approvals and authored production records. |
| TM-8 | After T1, run one fresh production and upgrade it without files from Astrid Marketing. | Any required outside file is a recorded failure. An override lost during upgrade is a failure. |

Sources: `O:dev/projects/organisation-templates/tasks.md`, `O:dev/projects/organisation-templates/plan.md` Completion, `O:dev/projects/complete-workspace-foundation/evidence/f5-acceptance.md`.

## 9. Local-only content, exclusions and unresolved decisions

### 9.1 What stays local

| Material | Reason and owner | Source |
|---|---|---|
| Actual vision, goals, gap assessments, priorities, project content, approval records, holds, boards, branches and run evidence | These are authored state and decisions. Each workspace owner retains custody. | `O:guidance/operating-contract.md`, `O:dev/proposals/otto-only-organisation/design.md` §5 |
| Otto's release slug, package tag, wheel and claim checks, trusted planning origins and release-specific qualification evidence | Otto product binding. Otto owner and release Lead retain the actual policy and proof. | `O:dev/otto.toml`, `O:dev/delivery.py`, `O:dev/releases/workspace-delivery.md` |
| Astrid's numeric release and plan IDs, component promotion order, application/runtime payload, GPU and installer criteria, public vision feed and enabler grammar | One product's requirements. astrid-dev owner retains them. | `A:otto.toml`, `A:templates/project/plan.md`, `A:plans/124-release-17-qualification/checks.md`, `O:dev/proposals/otto-only-organisation/design.md` §5 |
| Astrid's specialist `speed` and `sweep` templates, their selection, meter and floor policy, sweep `items.md`, fix slots and specialist stopping rules | The `costs.md` format has two workspace witnesses (§5.3). Otto retains it as a supporting record with the standard pack. That reuse alone does not establish a second selection of the specialist template or justify promoting its complete operating procedure. Preserve the local Dev templates under Foundation's conditional audit. An optional built-in requires justified second common use of the proposed content, a bounded manifest and required-document contract, discriminating proof and recorded disposition before implementation. Each workspace retains its actual measurements and operating decisions. | `A:templates/project/speed/template.toml:3–9`, `A:templates/project/sweep/template.toml:3–9`, `A:agent/roles/manager/speed.md:27,40–61`, `OC:dev/projects/change-aware-validation/costs.md:3–60`, `tasks.md:20`, `inputs.md:48,59`, `OC:dev/projects/complete-workspace-foundation/inputs.md:147` |
| Astrid's precise qualification checklist and support matrix | Both engineering workspaces qualify releases. Only Astrid demonstrates this exact checklist shape. The SW owner determines reused qualification content from both witnesses. | `A:templates/project/qualification/checks.md`, `O:dev/releases/workspace-delivery.md`, `O:dev/proposals/otto-only-organisation/dispositions.md` finding 1 |
| `submit`, product-specific command aliases, historical continuations and native proof readers | The disposition explicitly retains single-workspace behavior until equivalent coverage exists. astrid-dev owns compatibility through adoption. | `A:scripts/otto_dev.py`, `A:templates/submit-formats.json`, `O:dev/proposals/otto-only-organisation/dispositions.md` finding 2 and Second thoughts |
| Marketing's named series, channels, campaigns, brand and production tools, rights judgments, owner identity and exact-post approval decisions | Local product and editorial choices. Marketing owner retains them. Two piece variants do not establish two organisations using identical editorial rules. | `M:templates/piece/README.md`, `M:templates/piece/direction.md`, `M:templates/creative-journey/README.md`, `M:templates/video-production/README.md` |
| Product-specific thresholds, provider settings, model permissions, schedule and spending decisions | A common setting mechanism has two users. Actual values and authority remain local. | `O:guidance/settings.md`, `O:dev/releases/organisations/briefs/templates.md`, `A:releases/17/briefs/workspaces.md` |

### 9.2 Open decisions and evidence limitations

| Decision or missing evidence | Current disposition | Decision owner |
|---|---|---|
| **Goal versus aspiration agreement.** The owner handover uses goals, while Foundation's reader and starter require aspiration terminology. | Preserve all existing terms and keys. The prose proposal in §3 is separate. No migration or cross-workspace rename is authorized. | `otto-lead` to resolve the shared terminology, escalating any owner-level vocabulary change. [Foundation handover](https://github.com/banodoco/otto/issues/57#issuecomment-7439524619), `O:dev/releases/organisations/briefs/templates.md` |
| **Exact boundary for inert starter scaffolds.** Foundation currently supplies project navigation, intake and behavioral scaffolding even with structured vision omitted. | §4 proposes selected activation and an empty workspace that remains checkable. Any required exception to the standing empty-base ruling must be recorded before implementation changes the default. | `otto-lead` for Foundation agreement, owner for a change to O3/D1. `O:dev/projects/organisation-templates/inputs.md`, `O:dev/proposals/otto-only-organisation/evidence/sense-check.md` finding 7 |
| **Marketing-specific catalogue content and the two-witness rule.** O3 names Marketing, while the available Marketing-specific editorial conventions have one workspace witness. | Retain the marketing catalogue outcome. Admit the evidenced generic mechanism. Keep single-workspace policies explicit in the binding and obtain a ruling before promoting any unwitnessed policy as inherited content. | `otto-lead` coordinates with the Marketing owner and the release owner. `O:dev/releases/organisations/briefs/templates.md` Standing rulings, `O:dev/projects/organisation-templates/plan.md` items 5–7 |
| **Third sense-check specialization.** The project identifies three copies and the design names Marketing's creative sense check. The supplied Marketing paths contain no agent workstream source. | The Otto and astrid-dev proposal checks support the shared procedure. Exact Marketing inheritance, canonical identity and procedure parity remain unverified. Do not manufacture a source path or delete a consumer copy. | `otto-lead` coordinates the missing evidence with the Marketing owner at the relevant join. `O:dev/projects/organisation-templates/plan.md` item 6, `M:templates/`, `M:pipelines/` |
| **Marketing adoption evidence.** The permitted input excludes Marketing's workspace config, agent guidance, adapters, tests and populated production records. | The template and pipeline study cannot establish DS-9 adoption, current checks/views parity, rollback or production success. These claims remain with TM-7 and TM-8. | Marketing owner for consumer evidence and adoption, `otto-lead` for the DS-9/T1 joins. `O:dev/projects/organisation-templates/tasks.md` TM-7 and TM-8 |
| **Worker routing record.** The supplied assignment identifies a Muse Spark author. The pinned local dispatcher procedure lists Codex Astra for route S. | The contract records the supplied assignment and makes no claim that an alternate routing decision was approved. The dispatcher must reconcile actual worker identity and any governing amendment in its custody evidence. | `templates-orchestrator` and dispatcher, with unresolved binding routed to `otto-lead`. `O:dev/releases/organisations/references/astrid-execution.md` Templates local dispatcher, `O:dev/releases/organisations/briefs/templates.md` Launch |

### 9.3 Exclusions and joins

- External repository template installation and upgrade remain deferred under TM-6.
- Software engineering workflow content, command policy, Lead and lane procedures and consumer adoption remain with the software development template project.
- Workspace management, coordinated multi-workspace upgrades, the management workspace and guided organisation design remain outside this release.
- This contract changes no running release, consumer repository, existing pin, CI workflow, published package, live host or owner authorization.
- RS1 remains an independent single review round. Its published HOLD consumed 1 of 1 rounds. This author correction opens no further round. TM-2 requires RS1, the dispatch mechanism's D1 package and declared workspace shapes R. TM-3 additionally requires DS-2 on main. TM-4 and TM-5 follow TM-3. TM-7 additionally waits for DS-9. T1 requires both projects' final verdicts, qualification and owner publication. The Marketing owner controls the actual switch after T1.

Sources: `O:dev/projects/organisation-templates/tasks.md`, `O:dev/projects/organisation-templates/plan.md`, `O:dev/releases/organisations.md` Joins and Package milestones, `O:dev/releases/organisations/briefs/templates.md` Owner only, `OC:dev/projects/organisation-templates/evidence/rs1-round-1.md` Verdict and Claims left.

## 10. Proof receipt

**Completed here:** read-only source and decision inspection, immutable input comparison, manifest inventory, workstream-anchor and source-heading inspection, Marketing loop comparison, pipeline inspection, field mapping, two-witness assessment, negative controls and unresolved-decision routing.

**RS1 correction proof.** The three correction HEADs matched the `OC:`, `A:` and `M:` commits in §1. A read-only comparison against their Git blob identities found no differences across 12 Otto files, eight astrid-dev files and four Marketing files used for the focused inspection. The standing-task references resolved to one `QP-1` task at line 9, one `CI-6` task at line 20 and no `LOOP-1` task in the Marketing example. Both inspected workstreams contain the `Procedure` heading at line 19. The six required speed headings matched in order in the Astrid source and Otto supporting record. §§5.3, 7 and 9.1 record the source paths, reference provenance, actual measurements and limits of those observations.

**Not claimed:** implementation, a passing installed catalogue, an executed upgrade, a Marketing production, consumer parity, fresh-workspace runtime checks, an independent review verdict by the author, publication or adoption. The dispatcher owns evidence placement and the pinned and source `otto check` results on the actual task and merged project heads, as specified by `O:dev/projects/organisation-templates/tasks.md` and `O:dev/releases/organisations/references/astrid-execution.md`.

The corrected contract is ready for the dispatcher's criteria check and disposition of RS1.1 and RS1.2. The published RS1 report and HOLD remain unchanged. The decisions in §9 remain visible for disposition before their dependent implementation or adoption claims.
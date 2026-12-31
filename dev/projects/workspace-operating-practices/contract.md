# Contract — Workspace operating practices

[Plan](plan.md) · [Document types](documents.md) · [Design](design.md) · [Checks](checks.md) · [Baseline](evidence/wop-1/baseline.md) · [Tasks](tasks.md)

**Frozen by WOP-1 on 30 December 2026 against Otto `8f679e0d`. Pending WOP-RS1.** Nothing below is implemented. This page fixes the names, rules and refusals that the design left open. [Design](design.md) and [Document types](documents.md) keep the reasons and longer examples. Where they say *proposed*, use this page. A later card changes a frozen name only through a recorded amendment here.

[`cases.toml`](evidence/wop-1/cases.toml) holds the acceptance fixtures. Each has an expected result, a refusal code where one applies, and an owning task. [`manifest.csv`](evidence/wop-1/manifest.csv) maps every current document to its future place.

## 1. Declarations

A workspace author writes at most five things, all under the existing `[guidance]` table in `otto.toml`. A migration may add a sixth, [`aliases`](#3-reading-a-page).

```toml
[guidance]
typed = true                      # read this workspace's own pages by otto_type
sections = [
  { path = "vision.md", description = "See which outcomes the team is trying to achieve." },
  { guide = "digest" },
]

[guidance.types]
philosophy = "reference"

[guidance.placements]
"otto:workstreams/plan" = "ingest"
"pack:transcripts:workstreams/extract" = "digest"

[guidance.collections.philosophy]
at = "philosophy"
members = [{ name = "opening", type = "philosophy" }]
headings = { philosophy = ["Question"] }
```

| Key | Rule |
| --- | --- |
| `typed` | Omitted means false: local pages keep the path-based reader. The other keys work only with `typed = true` and are refused otherwise. It covers this workspace's pages alone. |
| `types` | One name to one of `role`, `workstream` or `reference`. |
| `sections` | Ordered. Each entry has exactly one of `guide` or `path`, and a `description` only where the target has none. |
| `placements` | One qualified document ID to one folder inside the guide. The document keeps its own file, ID and digest. |
| `collections` | A minimum structure at one folder. Everything else in the folder stays free. |

`paths.agent` still chooses the guide folder. There is no second setting for it.

**A pack** uses the same names. Its manifest stays at `version = 1`.

```toml
[requires]
capabilities = ["typed-guidance"]

[contributes.guidance_types]
runbook = "workstream"

[contributes.workstreams.extract]
source = "workstreams/extract.md"
placement = "required"

[contributes.guidance_collections.study-notes]
members = [{ name = "quoting", type = "reference" }]
```

- **`typed-guidance` is mandatory for a typed pack.** Otto `8f679e0d` then refuses it at `otto packs add`, before any write. That is the only place it checks a capability. The older `fb38a210`, which Otto Dev still runs, does not check there either. Whichever way the pack got in, `otto check` on both engines refuses the pack's first typed page, because `otto_type` is unknown there. A pack that ships only names is accepted in silence and has no effect. WOP-V1 moves the capability check into ordinary loading, so a new engine gives one answer in both places.
- A pack without the capability is read by path.
- `placement = "required"` blocks selection until the host answers. Without it, an unplaced document stays findable and keeps any explicit `parent`.
- A pack collection has no location. The host supplies it with `[guidance.collections.<name>]`, `from = "pack:<id>:<name>"` and `at`.
- Select each contribution as `<kind>:<id>`, as today.

**A workspace template** adds one key, `[contributes.organisation_templates.<name>.guidance_types]`. It delivers sections, placements and collections through its existing `declarations` fragments, so they become ordinary local text at creation. The new key joins the digest only when present. A template without it keeps its current digest.

### Why placements are not pack bindings

A pack binding answers a factual question, with instructions, a schema and a proof, and reopens review when its inputs change. A placement must also cover `otto:` documents, which have no pack to ask. One table in `otto.toml` serves both. [Packs](../interoperable-packs/contract.md#9-bindings--packs-ask-the-workspace-answers) keeps bindings unchanged. The Packs holder still needs to confirm the three manifest additions before WOP-2 or WOP-V1 edits a shared file.

## 2. Types and providers

| Name | Kind | Provider |
| --- | --- | --- |
| `role`, `workstream`, `reference` | itself | Core, reserved |
| `principle` | reference | Software template |
| `philosophy` | reference | Example for a personal workspace, declared locally |
| `runbook` | workstream | Example for an optional pack |

1. Names match `[a-z0-9]+(-[a-z0-9]+)*`. A name maps to a kind, never to another name.
2. The available names are Core, then the selected template, then selected packs, then the workspace. The order is for display. It never picks a winner.
3. Equal name and kind pairs agree and keep every provider. Unequal pairs are refused with both locations.
4. A publisher's pages validate against its own names and its declared dependencies. A host cannot lend a pack a name.
5. A provider lost while a page uses its name blocks the change. The author keeps the mapping locally or migrates the page.
6. A name creates no skill, record, rule, check or permission.

## 3. Reading a page

**Metadata in a typed source:** `otto_type`, `description`, `skill`, `parent`, `owner`, `applies_to`, `extends` and `introduces`. Any other key on a participating page is refused. `otto_type` is the only key that opts a page in, so a loose note may carry any metadata at all.

| Key | Applies to | Meaning |
| --- | --- | --- |
| `owner` | workstream | The one role that performs it. Replaces inference from `roles/<name>/`. |
| `parent` | workstream | A qualified parent, for a procedure with no workstream above it in the tree. |
| `applies_to` | workstream without an owner | The roles it is relevant to. Not a permission. |
| `introduces: .` | any | This page introduces the folder that contains it. |

- **Order.** Select sources and names, exclude records, read `otto_type`, resolve the kind, validate the body, then compose.
- **Kind** comes from the type alone. Folder, depth, filename and headings have no effect.
- **Sections.** A workstream needs When to use, Outcome, Inputs, Procedure and Completion in order. A role needs Responsibility, Authority, Responsibilities and Handoff. A reference needs a title and a description.
- **Prior identity.** A document in the trusted baseline, a selected contribution and a required member cannot stop participating or change kind without a reviewed migration.
- **Exact source.** A pack contributes the file it declares. A deeper file with the same stem stays inactive.

**Introductions.** `x.md` beside `x/`, `x/README.md`, or a page inside with `introduces: .`. At most one per folder. All three have the logical name `x`, which gives the ID, role key and skill name. The guide's own root keeps `start.md` and its existing README.

**Ancestry.** A procedure's parent is the nearest workstream introduction above it, or its explicit `parent` when there is none. Two different answers are refused. References and bare folders are navigation only. There is no depth limit.

**Branch rules.** An optional `## Rules for this branch` section on a workstream passes down to its descendants. Nothing else on a parent does.

**Aliases.** A moved page lists its previous qualified IDs in `[guidance.aliases]`, new ID to a list of old ones. The table is written by a migration and refused if an alias names a live document. This is the reviewed extension to compatibility that [the design](design.md#identity-examples-to-settle-in-the-contract) allows. Otto has no alias mechanism today.

### Queries

`otto guidance list` gains `--type`, `--under` and `--skill true|false`. Filters intersect. With any filter present, only active and effective documents are returned. Without one the output is exactly as today. Existing JSON keys stay. The new keys are `otto_type`, `type_providers`, `location` and `aliases`.

## 4. Start

`start.md` at the root of the guide is the entry. Its type is `reference`. No other file with that name is an entry. Its skill name stays `<skill_namespace>start`.

Resolution for each section: the target's own title and description first, then the entry's `description` if the target has none. Both present is refused. An absent target named by the workspace is refused. An absent default named by a template is skipped. No marker pair means a hand-written Start, whatever the configuration says.

## 5. Generated regions

One writer per region. An author opts in by writing the marker pair and opts out by deleting it. A half pair, a repeated pair or an edited row stops the write. New regions use the existing `<!-- block:NAME:start -->` form.

| Region | Where | Writer and source | Opt out |
| --- | --- | --- | --- |
| `block:guide-start` **new** | Root `start.md` | Guidance renderer, from `guidance.sections` | Delete the pair |
| `block:guide-children` **new** | Any introduction | Guidance renderer, from the resolved direct children | Delete the pair |
| `block:project-map` **new** | `plan.md`, after the whole header | Project view, from the plan's template | Delete the pair |
| `your-workstreams`, `also-binds-you`, `settings-you-use` | Role charters | Guidance renderer, from role selection. Derived at read time when absent. | Delete the pair; `guidance show` still derives them |
| `workstreams`, `shared-workstreams` | Legacy README and role charters | Guidance renderer. Kept for workspaces that have not moved. | Delete the pair |
| `block:now`, `block:now-lifecycle` | Workspace README | Record views | Existing rule |
| `block:delivery-links`, `-map`, `-projects` | Delivery records | Delivery navigation | Existing rule |
| `block:packs` | Adopting page | Pack view | Existing rule |
| `block:otto-toml-grammar` | `docs/contract.md` | `otto docs grammar` | None. The new keys arrive through it. |
| `generated:pillars` | Otto's README | Checked by `tests/test_readme.py` | None |
| `qualification-receivers` | A closed release record | Frozen. Checked by `tests/test_delivery_qualification.py`. | None |
| `otto-facts` | Semantic PR records | Pack adaptation | None |
| `.generated/skills/` | Build output | Skill builder. Owned packages only. | Unset `skill` |
| `vision/README.md` in Astrid Dev | Whole file | Astrid's generator | Receiver decides |

`guide-start` and `guide-children` never share a page. A delivery link block and a project map can, each with its own writer.

## 6. Placement without a page

Trace for `"pack:transcripts:shared-quotes" = "shared"` in a studio that has no `shared/` directory.

1. The composer admits the pack's declared source and validates it against the pack's own names.
2. The placement gives it the logical location `shared/shared-quotes`. Containment, records, reserved folders and collisions are checked on that path.
3. No workstream introduces `shared`, so the document has no procedural parent. It gains no rules.
4. `--under shared` lists it with its pack ID and its real path. `guidance show` opens it by ID.
5. Start cannot list `shared`, because there is no page to link to. An author who wants that adds `shared.md`.
6. Moving the folder edits one string. The pack digest and the other host do not change. Removing the pack removes the folder's last entry, and nothing is left on disk.

## 7. Names that would collide

| Anchor | Decision |
| --- | --- |
| `improve.md` | A new workstream, `workspace:<name>:improve`, with no skill. The inherited Improve sits beneath it as `improve/improve` with its six children. `otto-improve` and Astrid's `astrid-dev-improve` keep their names. Otto Dev's overlay stays attached to the inherited page. |
| `review.md` | A new workstream with no skill. The inherited independent Review takes `review/review`. The Manager's procedure would land on the same path, so it stays at `roles/manager/review`. |
| `ingest/plan` | The effective Plan. Its five children follow it, whichever Plan the workspace selected. |
| Live loop | The inherited one takes `action/live-loop`. The Manager's stays at `roles/manager/live-loop`. |
| Sense-check | The inherited one stays under Plan. Otto Dev's local one goes to `review/sense-check`. Different purposes, different IDs and skills. |

Adding an anchor makes the bare stems `improve` and `review` ambiguous in `otto guidance show`. That already refuses and lists the choices. Shipped text must use qualified IDs.

**Parents change on purpose.** In Otto Dev, 51 procedures that have no parent today gain an activity anchor as their parent. The manifest's `parent_after` column lists each one. They inherit nothing until an anchor has a `Rules for this branch` section, and WOP-4 reviews the 51 edges as a change of structure, separate from the file moves.

## 8. Collections

| Key | Meaning |
| --- | --- |
| `at` | Folder inside the guide. Required in a workspace, absent in a pack. |
| `from` | Optional pack collection to bind here. |
| `introduction` | Optional, default false. The folder must have an introduction. |
| `members` | Named pages that must exist: `name`, `type`, and optionally `parent` and `provider`. |
| `headings` | Type to an ordered list of required headings, on every participating page of that exact type at any depth. No minimum count. |
| `fields` | Type to field rules, using the existing [Shapes](../declared-workspace-shapes/plan.md#requirements-inside-a-template) vocabulary. |

Members and type rules are independent. Members are checked even when the folder is gone. A type rule with no matches passes and reports zero. Removing a requirement is a selection change and is compared with the trusted base.

## 9. Project shape

**Common requirements** move from inference to one optional file, `common.toml`, beside the common `plan.md`, `inputs.md` and `tasks.md`.

```toml
version = 1

[[documents]]
path = "plan.md"
headings = ["Outcome and scope", "Existing work and decision", "Sequence and readiness", "Interfaces and handoff", "Completion"]

[[documents]]
path = "tasks.md"
columns = ["Task / outcome", "Route", "Depends on", "Scope", "Focused proof"]
```

Without the file, Otto infers headings and columns from the starter as it does now. With it, the starter must satisfy the file and may contain more. Extra columns are allowed where a receiver has them, such as Progress. The list applies to every existing project on that base, whether or not the plan names a template, on every trigger.

**Named templates** keep `template.toml` at `version = 1` with one new optional key, `entry`. It names the destination path of one declared companion. Older engines already refuse an unknown key there. `fields` and `columns` join `[[documents]]` with the Shapes vocabulary.

**Two versions, never merged.** A workspace template carries an author version in its pack. A project template has a provider, a revision and a content digest. Changing starter prose changes the digest and affects future projects. Changing a requirement, default or owner needs a new workspace template version and a reviewed migration. The software destination is `software@2`. Hub and Projects share the same guidance files, so their digests change with every edit to them. Whether they also need a new version depends on whether their defaults change.

**The full and partial pack fixture** contains a transcript role, Extract, a quoting reference, the `runbook` type, a study procedure, an `interview-study` template with `findings.md`, a timestamp tool and a `research-studio` workspace template. *Partial* selects the first four. *Full* selects everything and grants nothing. Selecting the study without its procedure is refused.

## 10. Rules in effect

One read-only resolution per workspace snapshot feeds creation, checks, previews, CI and inspection. Each row has the following fields.

| Field | Content |
| --- | --- |
| `id` | Registered check ID, or `<provider>:<contribution>` |
| `scope` | Record, template, collection or folder it covers, and the count of matches, including zero |
| `trigger` | `snapshot`, `base` or `readiness` |
| `provider`, `revision`, `declared_at` | Who set it, at which bytes, and the file and line to edit |
| `strengthened_by` | Local additions, if any |
| `execution` | `not-run`, `passed`, `failed` or `unknown`. An unevaluated rule is never `passed`. |

**Required evidence** for an accepted operation binds these values: `check`, `pack`, `pack_digest`, `operation`, `inputs` (path and digest for each file the host enumerated), `bindings_digest`, `policy_revision`, `candidate`, `run` and `exit`. The host fills them in from its own run. A value found only in the result file proves nothing.

**Selection preview** reports `added`, `removed` and `changed` contributions, `types`, `placements`, `requirements_lost`, `dependents` (each record or page that still needs a removed source) and an `inputs_digest`. Apply recomputes the digest and stops if it moved.

### Severity

| Error, fails `otto check` | Advice, exit 0 |
| --- | --- |
| Broken internal link, heading or qualified ID | A valid branch lost its last visible route |
| Unknown or conflicting type, unresolved role, placement or section | A menu became hard to scan |
| Missing required file, member, heading, field or task | Two neighbouring descriptions cannot be told apart |
| Stale or damaged enabled region, stale skill | A local starter drifted from its source |
| Lost coverage, lost requirement, lost selector (with a base) | A linked evidence collection lost its entry |

Never a finding: a bare folder, an unpublished child, a two-way link, a hand-written Start, a disabled list or an unlinked piece of evidence.

**Links.** Relative links open the file they name. `otto:`, `workspace:` and `pack:` links open the exact source they name, even when it has been replaced. A structural `parent` and a generated route follow the effective replacement. Every link checks its fragment. A note outside the inventory is reached as a contained resource. Otto never invents an ID for it.

## 11. Shapes proved on paper

| Shape | Tree | Result |
| --- | --- | --- |
| Software | Five pairs, `roles.md`, `shared.md` | Five parents. Roles and Shared are references. |
| Grouped software | The same pairs under `work/` with a reference `work.md` | One more step to browse. Parents, rules and names do not move. |
| Flat | `start.md` and two actions | No folders, sections or parents. |
| Five levels | `digest` → `file` → `evidence` → `version` → `build` | Build inherits Digest's timestamp rule and no steps. Digest lists only its own children. |
| Role first | `roles/delivery.md`, `delivery/planner.md`, `delivery/prepare.md` | Two roles. `owner: delivery` gives Prepare to Delivery alone. |
| Idea to post | One branch: research, draft, edit | Publication is a separate decision. No projects, tasks or software names. |
| Personal | README-led essays outside the guide, two roles, one published conversation | A `path` section opens the contents page. The essays are never enrolled. |

Each uses the same three kinds. None needs a new kind, a manifest per folder or a second registry. The [layout cases](evidence/wop-1/cases.toml) carry the checks. The [acceptance matrix](migration.md#acceptance-matrix) repeats the software and pack cases under three guide names and in two development workspaces.

**Direction.** Flat, embedded, standalone and absent direction all use the existing record reader. The only change is stricter: a reference that names a fragment must find that fragment. Astrid's public feed, its field set and its publication decision stay with their owners.

## 12. Receiver receipt

The minimum for each of the six adoptions. A private workspace may attest to a row without its contents.

1. Accountable owner, accepted change and approval link.
2. Old and new Otto pin, template version and digest, and the revision an agent loaded.
3. Inventory difference by ID: added, removed, moved, relabelled, and new parents.
4. Skill names before and after, and who owns each installation.
5. Section order and where each description comes from.
6. Link, role, coverage and check results, with the exact commands and both CI legs where they exist.
7. Every previous check: kept, replaced or retired, with its proof and rollback.
8. Two identical generations.
9. One real use from Start, with its stopping point.
10. A rehearsed rollback, and every exception with an owner and a revisit trigger.

## Questions for WOP-RS1

- `typed`, `aliases` and `placement = "required"` are the only names here that no earlier document proposed. Can any of them go?
- Is it right that the five anchors are workstreams, given the 51 new parent edges that follow in Otto Dev?
- `common.toml` adds a file to each common base. The alternative is a table in `otto.toml`, which a pack could not ship with the starter.

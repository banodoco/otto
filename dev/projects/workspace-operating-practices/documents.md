# What a document means

[Project](plan.md) · [Layout](design.md#a-folder-the-workspace-chooses) · [Migration](migration.md) · [Tasks](tasks.md)

**Names and rules are frozen in the [contract](contract.md), pending WOP-RS1.** This page explains them. The current reader accepts `skill` and infers the kind. The next reader will recognise `otto_type` in sources that adopt typed guidance. Existing workspaces can stay on their current format.

For everyday decisions, use [Organising your workspace](organising-your-workspace.md). For an existing workspace, start with [Migrate a workspace guide](migrate-guide.md).

## Four independent choices

| Question | Author's choice | What changes |
| --- | --- | --- |
| What am I writing? | Put `otto_type` and a one-line description on a page Otto should recognise. Leave ordinary notes alone. | How Otto describes and validates the page. |
| Where should it appear? | Choose its folder. | Its place in the guide and, for procedures, the nearest applicable parent. |
| What introduction should the reader see? | Leave the folder alone, write an introduction, add a generated list, or combine both. | Navigation and presentation. |
| Should an agent be able to start here directly as a skill? | Set `skill: true` explicitly. | Publication as a standalone skill for a selected, effective source. |

### One folder can contain several types

Use `[paths].agent` to choose a single guide root relative to the workspace. The same choice works for `docs/`, `workstreams/`, `agent/` or `handbook/team/`. A team with only procedures might choose `workstreams/`. Another team can group a mixture of pages by subject.

```text
docs/
  start.md                       reference    published skill
  review.md                      workstream   parent procedure
  review/
    how-we-judge.md              philosophy
    preserve-the-source.md       principle
    reviewer.md                  role
    check-evidence.md            workstream
    examples.md                  reference
```

All five children are neighbours in the guide. Only Check evidence is a child procedure of Review. Only Reviewer is a role. Conferring responsibility for Check evidence requires an explicit owner or binding. Sharing a directory cannot do it. Moving the same guide to `workstreams/` or renaming `review/` and its paired page together must leave the classification unchanged. Preserve IDs and published names through the [reviewed move](migration.md#move-the-guide-safely).

For instance, this could be the start of `review/check-evidence.md` under the guide.

```markdown
---
otto_type: workstream
description: Check the evidence supplied for a proposed release.
---

# Check evidence
```

The body then supplies the five workstream sections. A reader can find the procedure through Review, a role, search or a direct link. Add `skill: true` to offer the same procedure as its own entry point. Move it under a different activity and review the new ancestor rules. Its purpose stays the same.

Here is a complete principle in the software guide. The template supplies the name `principle`.

```markdown
---
otto_type: principle
description: Keep the original observation available to the next reader.
---

# Preserve the source

Link back to the observation so another reader can draw a different conclusion.
```

## Types and skills

Otto supplies three behaviours. The name on the page tells readers what it is. The underlying kind determines how Otto checks and uses it.

| `otto_type` | Provided by | Kind | What to write |
| --- | --- | --- | --- |
| `role` | Core | role | A continuing responsibility. Include Responsibility, Authority, Responsibilities and Handoff. |
| `workstream` | Core | workstream | A repeatable activity. Include When to use, Outcome, Inputs, Procedure and Completion. It can be a parent or a leaf. |
| `reference` | Core | reference | Context, criteria, examples or orientation. Use free prose. |
| `philosophy` | Personal workspace example | reference | How you think about a subject and why. Preserve the author's ordering. |
| `principle` | Software template | reference | A standard for making choices. |
| `runbook` | Optional pack example | workstream | An operational procedure with the same five sections and checks as any other workstream. |

Keep the validated title and description on guide documents. A label never creates a binding rule. A principle can explain a rule that an operating contract or a scoped procedure actually imposes. A philosophy can link to several activities. Neither placement nor skill publication changes authority. Other subjects can use an ordinary reference with a descriptive title.

`roles.md` introduces a collection and can be a reference. `roles/planner.md` is a role. `start.md` can be a reference **and** a skill. A workstream can be essential to completing a task and have no skill of its own. Omitted `skill` means false, including on an introduced collection. Never inherit the flag from a folder, role, parent or pack. Keep name, length, collision and ownership checks. A generated directory listing has no independent skill.

### Defining your own types

A team can give a familiar name to an existing kind once, then use it on any number of pages. Use a folder for a subject like Digest. Add a type when readers need to recognise or find the same kind of material across subjects. A plain reference with a good title is often enough.

For example, a personal workspace could add this to its `otto.toml`.

```toml
[guidance.types]
philosophy = "reference"
```

A single page can then participate, even alongside a collection of unmodified essays.

```markdown
---
otto_type: philosophy
description: Explain how we decide which questions deserve more time.
---

# Choosing a question
```

The proposed publisher examples below live in `pack.toml`. A template can include vocabulary in its own selection. A pack can offer a type independently. Use the existing manifest and template selection paths. WOP-1 confirms these table names and compatibility checks with Packs before implementation.

```toml
[contributes.organisation_templates.software.guidance_types]
principle = "reference"
```

```toml
[contributes.guidance_types]
runbook = "workstream"
```

- **Declare once.** Use lowercase names with hyphens between words, following the existing guidance name convention. Map directly to `reference`, `role` or `workstream`. Reserve the three core names. Reject malformed or duplicate declarations within a source and mappings to another custom name. The mapping adds no code, automatic skill, record kind, workflow, permission or new validation language. A project can use its workspace's names without a project registry.
- **Select before reading.** Use the existing versioned selection and manifest reader. Only the chosen template, explicitly selected pack contributions and local declarations supply names. Validate a publisher's documents against its own declarations and selected dependencies, independent of host additions. Local pages can use the combined vocabulary. Identical name and kind pairs agree. Retain all providers and refuse conflicting kinds with both sources named. Never pick a winner by load order.
- **Keep meaning through updates.** Include mappings in versioned input and upgrade comparisons. Show changed names, kinds, providers and affected pages before writing. If the last provider disappears, offer to retain the mapping locally for local pages or migrate them deliberately. Keep published dependencies intact. An unresolved name, changed kind or missing dependency blocks application until reconciled. A relabel within one kind preserves identity, links and skill settings. Recheck saved filters and [compare lost requirements](checks.md#prove-the-installed-checks-run) even when the kind stays the same. A change of kind requires the full caller and coverage review below.
- **Teach the choice.** In [Author guidance](../../../guidance/stand-up.md#author-guidance), show how to choose a page, locate it, link to it and publish it if useful. Give one short example for each local name beside the guide that supplies it. Show the available names, base kinds and sources through existing guidance inspection and in unknown-type diagnostics. Avoid a second hand-maintained catalogue.

## Start and skill names

**Start is a designated entry page.** Use the root `start.md` within the chosen guide. Its job is special. Its type is an ordinary `reference`. Reuse the reader, title, description, links and optional skill publication. Keep the existing Start skill enabled for all six adoptions and the software starter. A workspace can still choose an unpublished or hand-written entry. No second anchor document, mandatory new type, automatic skill invocation or new permission. Never treat another file with that basename, an inherited page or a pack contribution as the workspace entry.

| What the reader sees | Example in Astrid Dev | Uniqueness |
| --- | --- | --- |
| Source in the repository | `agent/start.md` | Unique at that path. Another folder can also contain `start.md`. |
| Human heading | Contribute to Astrid | Titles can repeat where unambiguous. Keep the existing distinct role keys and per-owner workstream title checks. |
| Document ID | `workspace:astrid-dev:start` | Unique within the composed inventory. It includes the source and logical path. Use this ID for an exact read. |
| Published skill | `astrid-dev-start` | Unique in the published set and at each installation destination. Generated from the workspace prefix and leaf name. |

**Today** the [reader](../../../otto/skills/documents.py) uses the source path under the declared guide, without `.md`, and the [builder](../../../otto/skills/builder.py) uses the skill namespace plus the filename stem. The prefix comes from `[workspace].skill_namespace`, independent of the workspace name, Git remote or parent directory. Package and pack sources keep their own namespaces. The [installer](../../../otto/skills/installer.py) owns published packages, each with a `SKILL.md`. Edit the source. There is no separate per-document `skill_name` field.

**On adoption** retain those public names. For an introduction use the logical leaf after [normalisation](#the-same-rule-at-every-depth), including a README-backed introduction. Preserve previous names and tested callers across moves. Never derive names from the whole tree or auto-number duplicates. Two `start.md` files in different directories have distinct IDs but would collide if both published with the same prefix. Keep one link-only or use a descriptive source name like `start-review.md` for the other. Check the final 64-character limit, collisions across active sources and existing installation ownership before writing. Retain the protected and legacy name checks. Show both sources on a conflict. Refuse to overwrite another workspace's installation.

### Generated Start block

Use the [Start rubric](organising-your-workspace.md#what-earns-a-place-on-start) to choose [workspace sections](design.md#workspace-sections). Software supplies its five activities, Roles and Shared. Include available direction sections when selected, as in the [example](organising-your-workspace.md#example-of-a-software-start). Keep the introduction, assignment shortcut, safety notes and closing prose outside the generated region. In the proposed output a short selection looks like this.

```markdown
## Choose where to begin

<!-- block:guide-start:start -->
- [Digest](digest.md) — File each observation, return a receipt and stop before prioritising.
- [Ingest](ingest.md) — Compare filed ideas with commitments and propose what should happen next.
<!-- block:guide-start:end -->
```

- **Select once.** Use the [ordered section list](organising-your-workspace.md#define-the-sections-once) in `guidance.sections`. Seed software choices on creation and propose them on adoption. Resolve the list once for every reader. A missing list leaves manual Start intact. Require an explicit selection to enable a generated block. An explicitly empty list renders no rows. No pack can insert an entry just by being installed.
- **Resolve the destination.** A guide entry follows effective selection and [introduction normalisation](#the-same-rule-at-every-depth). A workspace destination follows its existing reader or a verified, workspace-relative link, including a real fragment. Preserve the authoritative writer, audience and path. A folder without a page can use its existing browsable index. Keep a pack-only folder without a portable link off Start until a real destination is supplied.
- **Render once.** Use each section's link, title and one-line description. Take the line from the guide page or authoritative view first. If absent, require it on the section choice. Refuse competing descriptions. Reuse the resolved line in parent lists. Never infer a summary from body prose, add front matter to records or require publication. Reject duplicate effective targets, self-links, inaccessible or unsafe paths, missing explicit selections and missing descriptions. Skip absent optional template defaults. Preview changes to a selected destination.
- **Keep control local.** Reuse the [managed list rules](#optional-introductions-and-summaries). No pair means hand-written Start. Removing the pair and content opts out. Never overwrite edited generated lines or broken markers. On upgrades preserve local order, edits and opt-out. With markers, rebuild the skill from the same resolved entry list with portable links. Without markers, preserve the authored body in both the skill and the ordinary read, adapting links only. Keeping the section list in configuration must never restore a deleted block. Compare README → Start, the installed skill and a direct guidance read. An agent reaching a leaf directly still gets all applicable rules, even if the leaf has no Start link.
- **Prove it.** Change the description of a featured parent. Only its entry, other direct listings and derived outputs should change. Change a nested grandchild and verify the Start list is unchanged. Check the same Vision route with a canonical file, generated index and absent optional direction. Verify that a curated Philosophy entry gets its line without rewriting any essays. Check a flat guide, a grouped activity, a nested README, an explicitly selected pack item, two Start filenames, an installation collision, a renamed guide, a stale link, a second identical build and a fully hand-written Start. Remove the block while retaining the configured sections, upgrade and rebuild twice. Verify the removed rows stay absent from both page and skill. Copy synthetic data only into fixtures.

## Reading existing and new documents

1. **Select the source first.** Resolve the contract per origin. Existing workspaces and packs keep the old reader until a versioned template, pack revision or explicit workspace migration selects typed guidance for that source. Resolve the selected vocabulary before validating page bodies. Selecting a typed pack cannot reclassify local files. A new pack that requires typed guidance must declare that compatibility requirement. Reject incompatible selection before writing. Never guess a format from a folder name or one file.
2. **Read the header.** In a typed source, `otto_type` is the sole opt-in key for a new page. Check top-level front matter before applying the strict guidance parser. Leave other Markdown byte-for-byte intact, even with `type: book`, `owner: Sam`, `skill: true` or unrelated nested metadata. Ignore examples and fenced code. Exclude canonical records and unselected sources first. Flag pre-existing uses of `otto_type` at adoption for explicit review. Never rewrite a foreign note automatically. A selected guidance contribution, required guidance target or ID in the reviewed baseline must still validate even if its key disappears. An ordinary link is sufficient to cite an unregistered note.
3. **Catch mistakes.** Require one known, nonempty `otto_type` on each participating page. Validate its resolved kind independently of name, location and depth. Reject duplicate keys, invalid skill flags and missing required sections. A reference, including a custom reference type, cannot claim a workstream parent, ownership or audience. A procedure cannot replace a role. An existing procedure, a declared contribution or a required procedure target cannot escape validation by losing its type or switching to reference. Check the prior identity and declared contract. A new reference discussing procedural headings remains a reference. A deliberate kind change requires a reviewed migration of all inbound callers and coverage. Keep the written type, resolved kind, type provider, document source, placement and publication visible separately in inspection and upgrade previews.
4. **Compose and locate.** Infer navigation from the paired folder. Resolve workstream ancestry, role association and external pack placement using the [same selected inventory](design.md#one-resolution-path). A move must preserve identity or supply a reviewed alias. Preview changed inherited rules, owner or audience separately from path changes. In a typed source a named role owns its own charter. Use a stable role ID and explicit procedure ownership or audience. Preserve former folder-derived associations during migration. For references under a role, retain the role's links and any legacy owner readback as historical location information. It grants no duties, audience or authority. Keep those references reachable from the role and distinguish them from procedures the role performs. A pack adds content through host placements. It cannot require a local summary page, publish a hidden child by proximity or overwrite authored text.
5. **Leave records alone.** A vision point, project, issue or goal keeps its configured record kind and writer. An ordinary philosophy outside the guide can remain plain linked Markdown with no metadata. A page can link to it or use its existing view without importing it as a second document.

## The same rule at every depth

**At each folder, find its optional introduction, index just its immediate entries and repeat the same operation on each child folder.** The rule works for any finite depth, any mix of document types and any permitted guide name. It does not depend on specific names such as Roles, Philosophy or Workstreams.

```text
docs/
  making.md                          philosophy
  making/
    review/
      README.md                      workstream
      evidence/
        overview.md                  principle, introduces: .
        sources/                     folder without a page
          verify.md                  workstream
```

The navigation path is Making → Review → Evidence → Sources → Verify. Each introduction appears once, at the position of its folder. A bare folder supplies a navigation step using its directory name. It does not need a generated file. Use the authored page title for display when available. Start at Verify and the reader still finds the applicable rules of Review, its nearest workstream ancestor. Evidence explains a principle. Its prose does not silently become policy. The role and skill routes resolve the same context. A link back up the tree adds no second parent.

Teach the sibling page `x.md` as the default. A directory can also stand alone. Support existing layouts with **at most one** introduction per directory.

- `x.md` alongside the folder.
- `x/README.md` in the folder.
- Any other participating page inside it, such as `x/index.md` or `x/overview.md`, with the optional header `introduces: .`. The dot means only the containing folder. Never interpret it as a path expression. An ordinary index page without the declaration stays an ordinary page. If `x/overview.md` explicitly introduces `x/`, it cannot also introduce a nested `x/overview/`. The explicit choice consumes the page once. The nested folder can stay bare or use its own README.

Resolve the logical name as `x` before assigning IDs, role keys, workstream names or skill names. The physical file remains the source for relative links and write ownership. Keep existing aliases and publication names when migrating. For example, `roles/planner.md` and `roles/planner/README.md` are alternative homes for the same planner, never a new role called README. Validate the logical name against the relevant role or skill constraints. A title may use natural language. Reject collisions and unsafe paths. The guide root keeps its designated Start and existing directory entry points. Never infer a new root identity from the chosen guide folder.

Apply this rule iteratively over the selected inventory. A [host placement](design.md#prove-a-pack-can-span-the-guide) can point to a folder without any introduction. Only a workstream can supply a procedural parent. Reject a second structural parent, an explicit cycle, a placement outside the guide or competing introductions before writes. Do not follow arbitrary Markdown links as structural children. Preserve the full logical path without encoding the ancestry into a skill name. Respect actual filesystem limits and report an unrepresentable physical move without truncation.

## Open collections

Most folders need no declaration. Give one a parent page using [the existing introduction rule](#the-same-rule-at-every-depth). Pair a philosophy page with a folder of ideas, then repeat for an idea with its own examples. This gives both levels a navigation parent. Only a workstream can parent another procedure. A reference grouping several steps contributes no procedure, rules or execution order. Use an explicit `parent` for a procedure whose parent lives elsewhere. If the nearest workstream disagrees, show both paths and require the author to reconcile them. Never discard an established relationship by inference. Links can add other routes. There is still just one home.

**When a layout matters**, use the same selected template requirements for a named collection as for project companions. Resolve the collection at a logical folder or placement. The workspace may supply the local requirement in its existing declaration. A template or pack can supply a reusable one with a host-selected location. Require only the named members, their expected types and any necessary parent relationships. Reuse typed fields and ordered headings for the participating pages. A requirement for a particular file path is justified when an external reader needs that path. Show that constraint in inspection and move previews. Leave the rest open. No manifest in every folder, new executable language, exclusive allowlist or scanning arbitrary text into records.

| Example | Minimum promise | What still works |
| --- | --- | --- |
| A personal Philosophy collection | None by default. An author may require an introduction with one named essay of type `philosophy` beneath it. | A hand-ordered README, a nested thought, an unregistered journal entry and a picture can coexist. Only participating pages enter the guide index. |
| A software Review branch | The software selection can require Review and a specific verification workstream beneath it. Verify the actual procedural parent as well as each workstream's headings. | A new reference, intermediate folder or sketch does not change the required procedure or acquire a skill. Verify may also be linked from a role. |
| A studio brief | The selected template can require its brief and one decision record with an Owner field. | Drafts and research stay free. A project-free studio can use this shape without adopting software activities. |

**Two independent requirements.** A named member must exist. A rule for an authored type applies to every participating page of that exact type under the selected logical folder, including nested pages. The latter requires no minimum count. For example, an author can require `## Question` on every `philosophy` essay in one branch. A newly added typed essay there must comply. A raw note, a different type backed by `reference`, an essay elsewhere and a workspace selecting only the name are unaffected. If an opening essay is essential, require that member separately. Show both sources if requirements conflict.

Start from the selected requirements, even when discovery returns no records. With a required introduction or named child, an empty or missing branch fails. A type-only rule can have zero matches. Reuse the validators independently of the project creator. A passive collection needs no project, record kind, template seed, workstream or second-level heading. A participating reference with a title, description and plain prose is sufficient unless its author selected additional rules. Check moves, type removal and deselection against the trusted previous selection so a required target cannot silently escape.

**Enforcement.** Validate a collection and a page independently. Omit a required child, change its expected type, detach its procedure or remove a required heading and report the owning declaration, exact location and repair. An untyped lookalike or same-named page from another provider cannot satisfy the requirement. Adding an unrelated note or changing optional prose must not create a new obligation. Keep existing repository-wide checks, exclusions and native readers. Membership grants no permission, external visibility or automatic publication. Removing a requirement is a reviewed selection change, separate from deleting an introduction or turning off a generated summary.

WOP-1 and WOP-RS1 freeze and test the smallest compatible declaration using these examples before choosing any new keys. Prefer existing section targets, placements, required documents and typed relationships. A shared type name alone never imposes collection-wide rules. Validate required references even if an author removes the last participating file. Prove an independent author can recreate a variant from the installed example without writing a validator.

## Finding documents

Give the agent one question to ask of Otto instead of making it guess where to look. The installed `otto workstreams --all --json` already lists procedures across roles. Keep it and its role, shared and text filters. Add composable filters to the existing guidance list, exposed through the same command interface to people and agents. These examples are proposed for a guide that declares `philosophy` and `principle` and publishes Start.

```sh
otto guidance list --type workstream --json
otto guidance list --type workstream --under review --skill false --json
otto guidance list --type philosophy --under review
otto guidance list --skill true --json
```

- **Type** accepts either a core kind or a custom name. A core kind returns the whole family. A custom name matches that exact label. For example, `--type workstream` includes runbooks, `--type runbook` returns just runbooks and `--type reference` includes philosophy. For legacy documents use the resolved kind. Reject an unknown name and distinguish it from a declared name with no matches. The workstream shortcut and the typed query must produce the same qualified IDs for an equivalent scope. In typed mode both must require active **and** effective entries. Here `--all` broadens role scope only. Keep the existing unfiltered provenance output and legacy workspace command semantics for inspection and compatibility.
- **Under** selects descendants of the exact logical directory relative to the guide, at any depth. `review` includes a contribution placed there from a pack and excludes `review-later` and the parent page itself. Include folders supplied solely by a tracked host placement, with or without an introduction. Reject traversal and unknown scopes. A valid scope with no matches returns an empty list.
- **Skill** filters the publication flag, independently of type. Omission includes both values. Combine supplied filters by intersection. Reject bad field values. Return stable, deduplicated results from active, effective guidance after selection, replacements and overlays. Never admit a shadowed original, an unselected pack or an arbitrary Markdown file.
- **Read** via the returned qualified ID with the existing guidance show command. Include title, description, authored type, resolved kind, type providers, logical location, source path, origin, parent, owner or audience and publication status. Preserve existing JSON keys and the unfiltered provenance listing for historical inspection. Use the same selector for search, role lists and the corresponding generated entries. Searching never grants permission to run a procedure.

In the [mixed folder example](#one-folder-can-contain-several-types), the first query returns Review and Check evidence. The second returns only Check evidence. The third finds How we judge. The fourth finds Start. Adding a local principle beside the workstream must leave the procedure results unchanged. A missing summary or disabled skill cannot make a procedure unfindable.

## Optional introductions and summaries

| An author provides | Reader experience | Writes by Otto |
| --- | --- | --- |
| Only `roles/` | Start can link straight to individual roles. The directory is browsable in the guide. | None. Never invent `roles.md`. |
| `roles.md` or `roles/README.md` with prose | The author explains how to choose a role and can link to selected examples. | None unless the author opts into a managed region. |
| An introduction with only a title, description and child-list markers | A maintained directory with immediate children. | Only the marked list. |
| An introduction with prose and markers | The author's framing followed by the maintained list. | Only the marked list. This is the software starter default. |

Keep the default list to a linked title and one sentence per immediate child. Show the responsible role when useful and just enough context to disambiguate similar names. Keep counts, full type and origin details in inspection.

Allow [at most one introduction per folder](#the-same-rule-at-every-depth). Apply the typed header rule to an opted-in introduction. Keep linked material outside the typed inventory in its existing format. Exclude the introduction from its own children. Require a verified forwarding link outside the inventory or reject competing owners. A real workstream parent needs a procedure definition.

Use the current managed-block convention for optional lists. WOP-1 freezes the marker name and support for existing regions. A page without the pair opts out. Removing the complete owned region disables regeneration. A half pair, duplicate markers or edited generated rows require reconciliation. Preserve curated order, prose and hand-written links. Never take over an existing record writer or insert a second list. An opted-out list stays absent after a pack or template update.

Hiding a list never hides an eligible document from the underlying index, changes a skill or removes required context. Switching a role directory on or off must preserve role selection. A local summary preference cannot suppress required role obligations, current holds, inherited rules or checks. Keep manual and generated links valid after a move.

## Acceptance examples

Use invented subjects, names and prose in the three personal workspace fixtures. WOP-5a rehearses those patterns on an authorised private copy before real adoption. WOP-6 uses a non-sensitive result from the owner. Keep private content and evidence with its owner.

| Case | Expected result |
| --- | --- |
| Personal workspace, philosophy | A hand-written folder README introduces grouped ideas with nested README pages. Keep its ordering, links and contents byte-for-byte. No new front matter, procedure, skill or generated list. For a collection outside the guide, feature the existing README using `path`. On a synthetic copy inside the selected guide root, declare `philosophy`, opt in one essay and find it by exact type and as a reference. Other essays and their order remain unchanged. Test the sibling spelling separately. |
| Personal workspace, roles | Start links directly to two role charters without a Roles page. Both resolve. Add and remove an optional Roles introduction on a copy. The same role IDs and assigned procedures remain. |
| Personal workspace, guided conversation | The parent is a skill with a curated sequence. Its linked supporting pages have `skill: false`. Preserve their actual kinds and publication flags. Keep the workspace's shallow authoring preference. Test a much deeper software branch separately. |
| Software guide | Start, Roles and Shared introduce the workspace. Digest, Ingest, Action, Review and Improve are actual workstreams with populated folders. Switch off a summary. Filing still stops after a receipt and Ingest still requires a separate decision. |
| Portable contribution | Add a role, a `runbook` procedure and a shared reference to two hosts, one without an introduction. Move a host folder, toggle one skill, upgrade, remove and restore. The [pack trial](design.md#prove-a-pack-can-span-the-guide) must preserve local edits and avoid creating an unwanted introduction. |

### Failure and compatibility checks

- **Depth and names.** Alternate sibling pages, README pages, explicitly named introductions and bare folders through 128 levels. Include nested philosophy and principle pages, two README-backed roles and a published workstream parent. Swap the spelling of an introduction in place. Check stable IDs, `--role`, visible children, correct relative links, skill names, coverage and no stale outputs. Test the same leaf from the root, a direct link, a role and a skill. Refuse a competing introduction, a second parent and a cycle. Keep the no-summary case browsable.
- **Selection.** Add an effective but inactive inherited procedure beside an active unpublished one. Typed queries and the typed all-workstreams shortcut return only the active one. Verify historical provenance and legacy compatibility separately.
- **Mixed Markdown.** Place a book note with `type`, `owner` and `skill` beside a typed reference quoting procedural headings. Preserve both files. The book never enters guidance or skills. Reject duplicate, blank and unknown `otto_type` values on opted-in pages. Remove the type of a known procedure, then try changing it to reference. Require both unapproved edits to fail with the original identity.
- **Custom types.** In separate fixtures declare a personal philosophy, software principle, pack runbook and local role label. Compare exact and family queries, required sections, role visibility, ownership, rule inheritance and explicit publication. Require the same IDs from both workstream queries. Test inactive, compatible duplicate and conflicting providers, a misspelling, a reserved name and an attempted custom-to-custom mapping. Reject an incomplete runbook. Remove its provider while a local page still uses it. Prove refusal, local retention, deliberate migration and rollback.
- **Independent choices.** Repeat the mixed example beneath `docs/`, `workstreams/` and a neutral nested path. Include a reference in a folder called `workstreams`, a procedure outside it and a role without a `roles` parent. Compare text and JSON queries with the actual selected inventory. Cross each written type with omitted, false and true skill flags on valid named sources. Hold the source constant and change only one choice per test. Verify the effective reader, raw source, emitted skill set and a second identical build. Include a typo, an invalid role, a broken workstream, a name collision, competing introductions, a dangling marker and an attempted type downgrade in an update. Every failure should name the affected source and leave prior outputs intact.

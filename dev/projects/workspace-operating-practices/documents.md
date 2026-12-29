# What a document means

[Project](plan.md) · [Layout](design.md#a-folder-the-workspace-chooses) · [Migration](migration.md) · [Tasks](tasks.md)

**Proposed authoring contract for WOP-1.** The current reader accepts `skill` and infers the kind. The next reader will understand `type` in opted-in guidance. Existing workspaces can stay on their current format.

## Four independent choices

| Question | Author's choice | What changes |
| --- | --- | --- |
| What am I writing? | Declare `type` in the header of a new typed guide document. | How Otto describes and validates the page. |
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
type: workstream
description: Check the evidence supplied for a proposed release.
skill: false
---

# Check evidence
```

The body then supplies the five workstream sections. A reader can find the procedure through Review, a role, search or a direct link. Change only `skill` to true to offer the same procedure as its own entry point. Move it under a different activity and review the new ancestor rules. Its purpose stays the same.

This is a complete example of a principle in the guide.

```markdown
---
type: principle
description: Keep the original observation available to the next reader.
---

# Preserve the source

Link back to the observation so another reader can draw a different conclusion.
```

## Types and skills

Keep the three existing reader behaviours. A person can describe two common kinds of reference more precisely without needing new parsers, actions or record schemas.

| Authored `type` | Reader kind | Contract |
| --- | --- | --- |
| `role` | role | A continuing responsibility. Require Responsibility, Authority, Responsibilities and Handoff. |
| `workstream` | workstream | A repeatable activity. Require When to use, Outcome, Inputs, Procedure and Completion. It can be a parent or a leaf. |
| `reference` | reference | Context, criteria, examples or an orientation page. No procedural sections required. |
| `principle` | reference | A standard for making choices. Preserve the label for readers and search. |
| `philosophy` | reference | A way of thinking and the reasoning behind it. Preserve the label and the author's ordering. |

Keep the validated title and description on guide documents. A label never creates a binding rule. A principle can explain a rule that an operating contract or a scoped procedure actually imposes. A philosophy can link to several activities. Neither placement nor skill publication changes authority. Other subjects can use an ordinary reference with a descriptive title.

`roles.md` introduces a collection and can be a reference. `roles/planner.md` is a role. `start.md` can be a reference **and** a skill. A workstream can be essential to completing a task and have no skill of its own. Omitted `skill` means false, including on an introduced collection. Never inherit the flag from a folder, role, parent or pack. Keep name, length, collision and ownership checks. A generated directory listing has no independent skill.

## Reading existing and new documents

1. **Select the source first.** Resolve the contract per origin. Existing workspaces and packs keep the old reader until a versioned template, pack revision or explicit workspace migration selects typed guidance for that source. Selecting a typed pack cannot reclassify local files. A new pack that requires typed guidance must declare that compatibility requirement. Reject incompatible selection before writing. Never guess a format from a folder name or one file.
2. **Read the header.** In a typed source, require a single explicit `type` for every participating guide document. Ignore folder and filename for classification, even beneath `roles/`, `workstreams/` or `shared/workstreams/`. Validate the body against its declared type. No fallback based on headings or depth. Within the selected typed guide, reserve top-level front matter keys `type`, `skill`, `introduces`, `owner`, `parent`, `extends` and `applies_to` for guide documents. A file with one of those keys, a declared contribution, a required guidance target or an existing ID in the reviewed baseline must pass validation. Ordinary notes with only a title, description or unrelated metadata remain linkable and untouched. Exclude canonical records and unselected sources before reading headers. Ignore examples and code fences. Flag foreign uses of reserved keys at preview, before adoption. Never claim or rewrite them automatically.
3. **Catch mistakes.** Reject duplicate or unknown types, invalid skill flags and missing required sections. A typed reference cannot claim a workstream parent, ownership or audience. A procedure cannot replace a role. An existing procedure, a declared contribution or a required procedure target cannot escape validation by losing its type or switching to reference. Check the prior identity and declared contract. A new reference discussing procedural headings remains a reference. A deliberate kind change requires a reviewed migration of all inbound callers and coverage. Keep the written type, resolved kind, source, placement and publication visible separately in inspection and upgrade previews.
4. **Compose and locate.** Infer navigation from the paired folder. Resolve workstream ancestry, role association and external pack placement using the [same selected inventory](design.md#one-resolution-path). A move must preserve identity or supply a reviewed alias. Preview changed inherited rules, owner or audience separately from path changes. In a typed source a named role owns its own charter. Use a stable role ID and explicit procedure ownership or audience. Preserve former folder-derived associations during migration. A pack adds content through host placements. It cannot require a local summary page, publish a hidden child by proximity or overwrite authored text.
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

For a directory named `x/`, accept **at most one** of these introductions.

- `x.md` alongside the folder.
- `x/README.md` in the folder.
- Any other participating page inside it, such as `x/index.md` or `x/overview.md`, with the optional header `introduces: .`. The dot means only the containing folder. Never interpret it as a path expression. An ordinary index page without the declaration stays an ordinary page.

Resolve the logical name as `x` before assigning IDs, role keys, workstream names or skill names. The physical file remains the source for relative links and write ownership. Keep existing aliases and publication names when migrating. For example, `roles/planner.md` and `roles/planner/README.md` are alternative homes for the same planner, never a new role called README. Validate the logical name against the relevant role or skill constraints. A title may use natural language. Reject collisions and unsafe paths. The guide root keeps its designated Start and existing directory entry points. Never infer a new root identity from the chosen guide folder.

Apply this rule iteratively over the selected inventory. A valid cross-source placement can attach a child by ID. Reject a second structural parent, an explicit cycle, a placement outside the guide or competing introductions before writes. Do not follow arbitrary Markdown links as structural children. Preserve the full logical path without encoding the ancestry into a skill name. Respect actual filesystem limits and report an unrepresentable physical move without truncation.

## Finding documents

Give the agent one question to ask of Otto instead of making it guess where to look. The installed `otto workstreams --all --json` already lists procedures across roles. Keep it and its role, shared and text filters. Add composable filters to the existing guidance list, exposed through the same command interface to people and agents. These examples are proposed for the new reader.

```sh
otto guidance list --type workstream --json
otto guidance list --type workstream --under review --skill false --json
otto guidance list --type philosophy --under review
otto guidance list --skill true --json
```

- **Type** matches the authored label exactly, including principle and philosophy. For a legacy document use its resolved kind. A query for workstreams includes every selected procedure, even unpublished children. The workstream shortcut and the typed query must produce the same qualified IDs for an equivalent scope. In typed mode both must require active **and** effective entries. Here `--all` broadens role scope only. Keep the existing unfiltered provenance output and legacy workspace command semantics for inspection and compatibility.
- **Under** selects descendants of the exact logical directory relative to the guide, at any depth. `review` includes a contribution placed there from a pack and excludes `review-later` and the parent page itself. Support folders without an introduction. Reject traversal and unknown scopes. A valid scope with no matches returns an empty list.
- **Skill** filters the publication flag, independently of type. Omission includes both values. Combine supplied filters by intersection. Reject bad field values. Return stable, deduplicated results from active, effective guidance after selection, replacements and overlays. Never admit a shadowed original, an unselected pack or an arbitrary Markdown file.
- **Read** via the returned qualified ID with the existing guidance show command. Include title, description, type, resolved kind, logical location, source path, origin, parent, owner or audience and publication status. Preserve existing JSON keys and the unfiltered provenance listing for historical inspection. Use the same selector for search, role lists and the corresponding generated entries. Searching never grants permission to run a procedure.

In the [mixed folder example](#one-folder-can-contain-several-types), the first query returns Review and Check evidence. The second returns only Check evidence. The third finds How we judge. The fourth finds Start. Adding a local principle beside the workstream must leave the procedure results unchanged. A missing summary or disabled skill cannot make a procedure unfindable.

## Optional introductions and summaries

| An author provides | Reader experience | Writes by Otto |
| --- | --- | --- |
| Only `roles/` | Start can link straight to individual roles. The directory is browsable in the guide. | None. Never invent `roles.md`. |
| `roles.md` or `roles/README.md` with prose | The author explains how to choose a role and can link to selected examples. | None unless the author opts into a managed region. |
| An introduction with only a title, description and child-list markers | A maintained directory with immediate children. | Only the marked list. |
| An introduction with prose and markers | The author's framing followed by the maintained list. | Only the marked list. This is the software starter default. |

Use [one introduction per folder](#the-same-rule-at-every-depth). Apply the typed header rule to an opted-in introduction. Keep linked material outside the typed inventory in its existing format. Exclude the introduction from its own children. Require a verified forwarding link outside the inventory or reject competing owners. A real workstream parent needs a procedure definition.

Use the current managed-block convention for optional lists. WOP-1 freezes the marker name and support for existing regions. A page without the pair opts out. Removing the complete owned region disables regeneration. A half pair, duplicate markers or edited generated rows require reconciliation. Preserve curated order, prose and hand-written links. Never take over an existing record writer or insert a second list. An opted-out list stays absent after a pack or template update.

Hiding a list never hides an eligible document from the underlying index, changes a skill or removes required context. Switching a role directory on or off must preserve role selection. A local summary preference cannot suppress required role obligations, current holds, inherited rules or checks. Keep manual and generated links valid after a move.

## Acceptance examples

Use invented subjects, names and prose in the three personal workspace fixtures. WOP-6 checks those patterns against 2nd Renaissance Man privately on an authorised disposable copy. Keep private content and evidence with its owner.

| Case | Expected result |
| --- | --- |
| Personal workspace, philosophy | A hand-written folder README introduces grouped ideas with nested README pages. Keep its ordering, links and contents byte-for-byte. No new front matter, procedure, skill or generated list. Test the sibling spelling separately on a synthetic copy. |
| Personal workspace, roles | Start links directly to two role charters without a Roles page. Both resolve. Add and remove an optional Roles introduction on a copy. The same role IDs and assigned procedures remain. |
| Personal workspace, guided conversation | The parent is a skill with a curated sequence. Its linked supporting pages have `skill: false`. Preserve their actual kinds and publication flags. Keep the workspace's shallow authoring preference. Test a much deeper software branch separately. |
| Software guide | Start, Roles and Shared introduce the workspace. Digest, Ingest, Action, Review and Improve are actual workstreams with populated folders. Switch off a summary. Filing still stops after a receipt and Ingest still requires a separate decision. |
| Portable contribution | Add a role, a procedure and a shared reference labelled `principle` to two hosts, one without an introduction. Move a host folder, toggle one skill, upgrade, remove and restore. The [pack trial](design.md#prove-a-pack-can-span-the-guide) must preserve local edits and avoid creating an unwanted introduction. |

### Failure and compatibility checks

- **Depth and names.** Alternate sibling pages, README pages, explicitly named introductions and bare folders through 128 levels. Include nested philosophy and principle pages, two README-backed roles and a published workstream parent. Swap the spelling of an introduction in place. Check stable IDs, `--role`, visible children, correct relative links, skill names, coverage and no stale outputs. Test the same leaf from the root, a direct link, a role and a skill. Refuse a competing introduction, a second parent and a cycle. Keep the no-summary case browsable.
- **Selection.** Add an effective but inactive inherited procedure beside an active unpublished one. Typed queries and the typed all-workstreams shortcut return only the active one. Verify historical provenance and legacy compatibility separately.
- **Mixed Markdown.** Leave a foreign note with ordinary description metadata and a typed reference quoting procedural headings unchanged. Remove the type of a known procedure, then try changing it to reference. Require both unapproved edits to fail with the original identity.
- **Independent choices.** Repeat the mixed example beneath `docs/`, `workstreams/` and a neutral nested path. Include a reference in a folder called `workstreams`, a procedure outside it and a role without a `roles` parent. Compare text and JSON queries with the actual selected inventory. Cross each written type with omitted, false and true skill flags on valid named sources. Hold the source constant and change only one choice per test. Verify the effective reader, raw source, emitted skill set and a second identical build. Include a typo, an invalid role, a broken workstream, a name collision, competing introductions, a dangling marker and an attempted type downgrade in an update. Every failure should name the affected source and leave prior outputs intact.

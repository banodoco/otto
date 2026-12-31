# Project templates and organisation

[Workspace plan](plan.md) · [Author rubric](organising-your-workspace.md) · [Checks](checks.md) · [Migration](migration.md#project-and-template-migration) · [Cards](tasks.md)

**Outcome.** Open any project and find its purpose, decisions, next work and proof. Bring a useful way of doing that work to another team without bringing the first team's assignments, private material or release rules. This is the project-template part of the proposed workspace change. WOP-PT1 and WOP-PT2 own it. The same six receiver changes prove both parts.

## Start with the work

A voice note says three customers cannot export. **Digest** files it against the issue and stops. A later **Ingest** request connects the reports, looks for an existing project and recommends amending it or opening a new one. An isolated fix can use Standard. Testing successive export improvements against a measured baseline can use Loop. Choosing either still requires the normal decision to begin.

In a Loop project the author writes the goal and approach in `plan.md`. Immediately below the introduction a reader might see the following.

> **Explore this project**
> - **Decisions and sources** — Why we picked these three export cases.
> - **Tasks** — What we intend to deliver and how to prove it.
> - **Rounds** — The baseline, next experiment and stop rule.
> - **Evidence** — Compare the before and after exports (author’s link beside the map).
> - **Method** — Run a live loop.

Each label links to its destination. **Action** follows the accepted assignment, **Review** checks the actual export against the agreed cases and **Improve** takes a recurring defect in the method back to its owner. A project can be reached from all five activities without moving as work progresses. Another workspace may have none of these five activities.

## Three common files

| Reader's question | Default home | What stays separate |
| --- | --- | --- |
| What outcome are we accountable for? | `plan.md` is the project anchor. Keep scope, approach, owner, readiness, handoff and completion here. | The existing delivery view links to the release and lane where used. |
| Why this approach? | `inputs.md` holds source identities, alternatives, decisions and open questions. | Link original evidence in place. Keep private or frozen sources with their owner. |
| What must happen? | `tasks.md` defines stable tasks, dependencies, scope and proof. | Claims, progress, holds and verdicts stay on the existing event stream where enabled. A task row never issues a grant. |

Keep subfolders such as `evidence/experiments/` as deep as useful. Link a curated introduction in the plan and repeat the same immediate-child pattern below it. A folder creates neither a subproject nor a new rule. A separate deliverable with its own owner and acceptance can be a related project. A quick note, a studio piece or a hub handoff can stay its existing record kind. No mandatory project for those cases.

## The record and the first page

`plan.md` identifies the project and anchors its decisions. The **first page a person needs** may be a direction brief, production README or current experiment. Default to the plan. Let a template optionally feature **one existing companion** from its manifest as the preferred entry, by its **destination** path. Resolve this in the existing project view. Keep older manifests working as written. Gate any new entry field on a compatible reader and reject an unsupported version before writes. Keep the plan accessible alongside it, require a route back and leave manually curated introductions intact. A one-off project can feature any local page with an ordinary link. Never generate a second introduction solely for consistency.

A template may require a README as a companion where its host permits it. In a studio where that name denotes a different record, fail the conflicting preview and let the author choose a compatible template. The same rule covers nested paths and a source called `drafts.md` installed as `drafts/README.md`. Reject missing or ambiguous entries. A project introduction remains a record even when it points to the current task. Do not copy the task's state into the map.

### Give supporting documents room

| Author intent | Smallest useful convention | What the checker knows |
| --- | --- | --- |
| Every instance needs this file | Declare the companion, its required headings and any task reference once in the template. | Preview creates it and links it. Check the real reference field. A current task and a standing task can have different meanings. Preserve one-to-one sibling rules where declared. |
| This file helps on some projects | Link an example or blank form from the method. Copy it deliberately when needed. | Keep reusable round or pipeline examples in the provider. Omitting them from an instance passes. Retain the selected local copy, even after changing template. |
| This is the work itself | Add a sketch, notes, a comparison table, local tool, assets or a deep evidence tree at any time. Link what a reader needs. | No registration, mandatory metadata or automatic execution. Check actual links and existing record rules. Never infer a template, procedure or permission from a path. |

A Standard plan can use a costs worksheet and a Loop can add a design brief. Neither needs another template. Show any reserved sibling patterns such as `rounds-*.md` during preview, so a scratch note can go under `notes/` without accidentally entering the standing-task contract. Test quoted examples, repeated rounds and ordinary documents with template-like names. Where a second method helps, link the workstream. Promote a pattern into a required shape only when a repeatable obligation justifies it.

## How much to customise

| Need | Change once | Reach |
| --- | --- | --- |
| One project needs a diagram or local checklist | Add it beside that plan and link it normally. | One project. No manifest or guide metadata. |
| A recurring project needs findings or rounds | Add a named project template with the procedure, starter files and explicit requirements. | Only projects choosing it. |
| The whole team wants different prompts or columns | Supply one compatible common base through the existing common files setting (`paths.pack_templates`). | New local projects. Check task readers and record bindings before accepting structural changes. |
| Several teams need the same structure | Publish the named template in a versioned pack. For a common base, let an organisation template seed the three files and the existing path declaration together. | Each workspace selects and pins independently. Seeded files are workspace-owned. |
| A different record has a different identity or lifecycle | Use declared record kinds and their own templates, locators, checks and procedures. | A marketing piece can live at `projects/<slug>/README.md`. Never manufacture this file for ordinary projects. |

For the [placement and ownership rules](design.md#where-the-files-live), distinguish a live contribution from a blank document the recipient will fill in. A **workspace template** is a named starting selection with starter values. A **pack** distributes contributions and can itself supply workspace templates. A **project template** named in `template.toml` can come from the package, a selected pack or the workspace. It adds to the chosen common base once. A **project** is the team's authored record. Keep the existing defaults, configured roots, task identifiers and record readers. A workspace can start without a workspace template and still use project templates when it declares projects.

Expose the base source and differences before accepting a whole local replacement. The portable base path above is a proposed use of existing template seeds and declarations. Verify that a fresh and existing host can both adopt it. A capability pack alone cannot overwrite the common base. Reconcile seeded files using verified old, new and local bytes. For an identical start, install the same base and project template. For shared behaviour only, use the same project template over two compatible bases. Keep the three filenames for this project reader. Avoid template inheritance, stacked project variants and a new patch language.

## One pack in two workspaces

Extend the [transcript example](design.md#prove-a-pack-can-span-the-guide) in two stages. First keep the three-document, guidance-only case working. Then let the **same pack** also offer an Interview Study project, an additional procedure for running that study and an optional tool that checks timestamps on synthetic transcripts.

| Supplied by the contributor | How the receiving team uses it |
| --- | --- |
| A specialist role, Extract workstream, `runbook` type and reference on quoting evidence | Software places Extract under Digest. A studio places it under Brief. Both keep their own rules and role bindings. |
| A study procedure and the `interview-study` project template | The manifest points to the pack's study procedure at `#procedure`. The template adds `findings.md` with required Sources and Findings headings. The study can call Extract. Filing alone never starts a study. |
| A declared timestamp tool | It is optional. Reading, listing, previewing, generating and validating work offline without running it. Running the selected operation requires the host's separate trust grant and verified bytes. A manual path works without the tool. |

Use [the existing pack contract](../interoperable-packs/contract.md) and [authoring procedure](../../../guidance/workstreams/author-pack.md). Declare the template via `contributes.templates`, its guidance and tool in the same versioned source. Verify local and pinned Git sources. Show the compatibility requirements. Limit by capability or host only when a real dependency requires it. Offer the study to compatible project hosts. A guidance-only consumer may select just the independent subset. A partial selection missing a required procedure fails with its exact dependency before writes. No hidden activation.

**Proof.** Give the hosts different project roots and local prompts. Starting from the same package, preview and create one study in each. Reach the same procedure from the plan, role and template. One team adds an approval note, the other changes the local wording. Update the pack in one only, then its workspace template. Reverse the order in the other. Prove restricted tool execution, preservation of local edits, stable tasks, distinct owners and independent pins. Remove the pack with a live study still using it. Show the blocking use, then explicitly retain a compatible source or migrate that study before removal. Preserve the completed findings, historical citation and task history. Restore the original selection and verify both workspaces again.

### Offer a whole starting workspace too

In a third fixture let the **same publisher and pack revision** additionally declare a `research-studio` workspace template through `contributes.organisation_templates`. Offer the study and its declared requirements in the preset. The team can adopt the starting workspace or bring only the study to its existing one. Keep the tool optional in both cases. Prove a guidance-only legacy selection upgrades with exactly its prior choices, including an empty selection and retained bindings. Acquiring a new study, tool or workspace preset needs a decision.

This needs product work. The current [preset and bundle reader](../../../otto/templates.py) proposes the workspace template itself and looks for recommended project templates under the package root. The [fresh creator](../../../otto/bootstrap/workspace_setup.py) starts without external selections. Start the new proof with a packaged test publisher available before preview. Also exercise reviewed local and vendored Git sources in existing hosts. Leave remote distribution out of scope.

Resolve the proposed contributions and dependencies by provider, kind and ID through the composer. Show the complete selection before acceptance and persist only the approved set. Bind preview and replay to exact sources, including the pack's own project manifest, procedure, required starters and effective common base. Prove an edited companion changes the comparison, a missing source fails before writing and no package fallback supplies the wrong bytes. Pin one revision per pack. Upgrade co-published definitions together while preserving accepted selection. Independently upgrade a study pack and a workspace template from **different** publishers in the first two fixtures. Block removal while either a live project or the workspace itself still needs that source. Require an explicit compatible replacement and test rollback.

See [Python tools and HTML review](tools.md) for what belongs in the pack, how an operation runs and what stays with Mycelial Hub.

## Make the choice visible

Use one [resolved inventory](../../../otto/templates.py) for inspection, creation, checks, upgrade impact and [reverse navigation](../../../otto/packs/guidance/workstreams.py). The workspace's recommended project templates are a shortlist. Show other compatible, selected choices separately. A non-project manifest cannot be used for project creation. A workspace without a project kind needs no project UI. For an adapter-owned kind show its native route and preserve the generic creator’s refusal. All four shipped methods need a checked reverse use, including Marketing if it remains a legacy resource outside the guide. Never let a disabled contribution supply a route, shadow a choice or break unrelated hosts on a missing optional dependency. Validate pack integrity independently. Refuse ambiguous active names before writing.

Proposed CLI additions, subject to the existing command conventions, with the current creation command last.

```sh
otto templates list
otto templates show loop
otto new project improve-export --template loop --preview
otto new project improve-export --template loop
```

Show when to choose it, kind, provider and revision, common base, required documents, effective procedure, affected project IDs and unavailable dependencies. Preview shows exact prospective paths, owned blocks and content without writing. Exercise help, machine output and no matches. On unchanged inputs the created files must agree with preview, including the planned navigation refresh. A changed input invalidates any prior approval. Keep existing refusal of occupied destinations.

**One short map.** Seed an optional managed region in new plans after the **complete** record header. No generated heading may truncate the template selector or any other field. Parse before and after generation and compare all fields. Use the existing [summary rules](documents.md#optional-introductions-and-summaries). Resolve the common links, selected companions in declaration order and effective method from the existing record and manifest. Use their title and short purpose where supplied, with a single template default or a plain label otherwise. Keep curated extra links in authored prose beside it. Leave delivery links with their existing writer. Preserve hand-written alternatives and removal of the entire region. Stale or damaged enabled regions follow the same checks as Start. Opening a plan must work directly. A method has a usable Markdown link or qualified read instruction even without a generated skill. For a plan covered by an exact-byte approval, even a changed description or opt-out can invalidate the approval. Keep the approved version intact and resolve current navigation outside it, or use the existing amendment and renewed approval path before relying on changed bytes. Test this against the [real approval comparison](../../../otto/checks.py).

## Safe template changes

Use the [same scoped field and table reader](../declared-workspace-shapes/plan.md#requirements-inside-a-template) for required companions and the [same selected checks](checks.md#declare-the-requirement-once) for inspection, creation and later edits. Validate the starter as the draft it creates. Report obligations due later without demanding a completed project at creation. A blank form does not need guidance metadata merely because the same publisher supplies a workstream. Preserve explicit opt-in to guidance discovery.

- **Separate examples from requirements.** Explicitly declare the minimum common headings and task columns once alongside the common sources, reusing document requirements and the task reader. Validate the example against them. Preserve legacy inference for unmigrated sources. Compare applicable validation before and after common-base changes. A custom base cannot silently relax task or structure checks. Add an optional H2 to a migrated starter and prove a valid existing project stays valid. Removing an explicitly required field still fails. Verify local adapters and old selectors.
- **Preserve provenance.** Keep `version = 1` as the existing manifest format. Use provider identity, revision and actual content digests for template history. Correctly distinguish package, pack and local sources in the existing source identities section. Show any unknown history honestly. A historical citation stays on its named source. Current instructions follow the effective selection, subject to the assigned revision and holds.
- **Upgrade deliberately.** Separate changed starter prose for future projects, refreshable navigation, effective method changes and breaking structure. Show impacted records by stable ID before pin or selector changes. For breaking changes offer defer on the compatible selection, explicit migration or a reviewed local alternative. Never regenerate authored project bodies. Keep former companions, frozen manifests, decisions, task IDs and events. Test interrupted adoption and rollback with the [receiver procedure](migration.md#project-and-template-migration).

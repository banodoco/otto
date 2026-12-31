# How workspace guidance fits together

[Plan](plan.md) · [Document types and discovery](documents.md) · [Migration](migration.md) · [Implementation](tasks.md)

**Target behaviour for WOP-1 to specify and test.** These examples describe the proposed authoring experience. Existing workspaces continue to use their declared version until they opt in.

## One authoring pattern

Start with a page or a folder. To introduce `review/`, put `review.md` beside it. Keep existing README and custom introductions usable. Apply the [same rule at every depth](documents.md#the-same-rule-at-every-depth). Authors can write their own overview, opt into a generated list of the immediate children, do both or do neither. Repeat at any finite depth. A reader can also open a leaf directly.

**The [document contract](documents.md) governs classification and discovery.** In a typed guide, folder names are editorial choices. The display tree can contain mixed document types. The workstream tree contains only procedures. The role view links to the same effective definitions. All three come from one inventory.

### A folder the workspace chooses

Put the operating guide together, leaving the repository easy to browse. In this example the team chose `docs/playbook/`. A fresh software workspace uses `agent/` unless configured otherwise. Otto Dev and Astrid Dev can both keep their current `agent/`. Here and below, paths are relative to the workspace containing `otto.toml`, which is `dev/` inside Otto and the repository root in Astrid Dev.

```toml
[paths]
agent = "docs/playbook"
```

```text
README.md                          link to the selected Start
otto.toml
vision.md                          existing direction, when present
strategy.md
projects/                          actual records stay in their configured homes
docs/playbook/
  start.md                         short map and current assignment shortcut
  roles.md
  roles/planner.md
  roles/planner/                   optional specialist procedures
  shared.md
  shared/hand-over.md
  digest.md
  digest/clarify.md
  digest/file.md
  digest/file/idea.md
  digest/file/evidence.md
  digest/file/evidence/version.md
  digest/file/evidence/version/build.md
  ingest.md
  ingest/triage.md
  ingest/plan.md
  ingest/plan/amend.md
  action.md
  action/develop.md
  action/develop/iterate.md
  review.md
  review/verify-candidate.md
  improve.md
  improve/test-a-change.md
```

These are reader destinations. Seed the five real local pairs, Roles and Shared with editable introductions and populated directories. For inherited entries the local index links to the selected source. Never copy a procedure body into each workspace. The publisher keeps its own package layout. Actual local additions live in the appropriate directory.

**Location is a workspace choice.** Reuse [`paths.agent`](../../../otto/config.py) and the existing [source root](../../../otto/skills/documents.py). Resolve it once per workspace and pass it to every consumer. `agents/`, `handbook/` and a safe nested relative path all work the same way. Do not introduce a second setting, search for likely directory names or scan the whole checkout. Keep existing containment, output separation, reserved pack namespace and overlay rules. Refuse an unsafe path, a collision with records or generated content, a symlink escape or a missing selected guide before writing or pruning anything. A missing required guide is different from a legacy workspace that never selected one.

**How someone chooses the folder.** The setting exists today. The following command option is proposed. A fresh destination has no declaration yet, so let the creator pass `--guide-dir docs/playbook` to `otto new` in workspace mode. Preview shows the exact files and writes nothing. On creation record the choice once in `[paths].agent`. Reject the option for `otto new project`. Bind the creation path to the preview so a changed destination invalidates approval. An existing team can [move the guide](migration.md#move-the-guide-safely) in an ordinary reviewed change, without a version bump or pack. Keep that move separate from a pin update. A subsequent template upgrade reads the workspace's chosen folder.

**The pages need not be peers.** A template can group the five pairs under `work/` with a `work.md` overview and keep `roles.md` and `shared.md` beside it. Another can have one branch, or several unrelated actions. For a sibling introduction, match the file stem to the adjacent folder. For an inside introduction use a folder README or declare `introduces: .` on a custom page. Skip unpaired grouping folders when choosing a parent. An overview organises links without introducing a workstream parent. Require an unambiguous placement for external contributions. Support existing declared direction and record paths through links and their existing readers. This design needs neither multiple discovery roots nor a repository-wide Markdown importer.

### Workspace sections

A **section** is a named way into a subject or activity. Its **anchor** is the existing page or view a reader opens. Its **description** is one line explaining when to choose it. Reuse the same navigation shape for a section under Start and a subsection under another page. The underlying document or record keeps its own behaviour. Do not introduce a `section` document type, require equal physical depths or make every section a procedure.

| Section on Start | Actual destination | What can appear below it |
| --- | --- | --- |
| Vision | Otto's `vision.md` or Astrid's generated `vision/README.md` | [Authored direction, goals and gaps](#vision-goals-and-gaps) exposed by the workspace's actual reader. |
| Philosophy | A curated overview or an opted-in reference | The author's groups of essays and decision principles, in their own order. |
| Digest or Action | A parent workstream | Direct procedures, with only explicitly scoped workstream rules applying to descendants. |
| Roles or Shared | An introduction or existing index | Role charters, reusable procedures and resources. |

Start is the map of chosen sections. The [generated region](documents.md#generated-start-block) uses the same direct-child renderer as a section page. A section remains useful without a generated region of its own. Use the [authoring rubric](organising-your-workspace.md#choose-the-main-sections) to decide what to feature. A new task, pack, skill, role or record never grants itself a place on Start.

**One source for top-level sections.** Use the [rubric's TOML example](organising-your-workspace.md#define-the-sections-once). `guidance.sections` is one ordered array in the workspace's existing `otto.toml`. The chosen template seeds the array once. Subsequent template changes enter the ordinary three-way starter comparison. Preserve local additions, removals, ordering and descriptions. Never combine a second list from the template, packs or Start front matter at read time. Other pages can still be found without being listed on Start.

Each entry names exactly one target. Resolve `guide` by logical path in the selected guide. Resolve `path` through the existing record reader or a verified workspace-relative Markdown link to a page or view outside the guide. Enforce containment, readership and link checks. Require `guide` for guide destinations so a raw path cannot resurrect a masked original. Take the title and description from the target where available. Fill missing values on the entry itself. Reject duplicate sources of the same value. The resolved list feeds Markdown, inspection and published Start in the same order. No separate catalogue, duplicated prose or write into a generated Vision file.

### One index, different responsibilities

| Page | What the author supplies | What Otto shows |
| --- | --- | --- |
| Start | A short orientation and how to resume an assignment | Entry points in the chosen order, including direction where available, roles, activities and shared resources. Start is the entry view. It needs no `start/` wrapper. |
| Vision and Strategy | Direction, decisions and priorities in their authoritative documents | Links to declared sections or direct children, using the existing record views. Omit absent directions. Never create a shadow vision or require a strategy folder. |
| Roles and a role charter | Who is responsible and where their responsibility ends | Role groups, charters and links to the same effective procedures reached from activities. |
| Shared, group introductions and references | Common material and how to use it | Immediate resources, procedures or subgroups. Reading one creates no task. |
| Activity or workstream | Trigger, outcome, steps, completion and any explicitly scoped rules | Direct choices and applicable context when opening a descendant. |

An anchor is a way to present an existing document. Use one direct-child index and the same summary renderer for declared entries. Start lists the selected sections. Existing writers of direction pages can use the same index. When the role listing moves to the Roles page, replace the old listing in the guide README with a link and preserve old callers. A document without children needs no generated block. Never infer a procedure, skill, rule, reporting line or permission from an index. A passive page needs no workstream headings. Keep declaration, record kind, role, action, ownership and permission checks distinct. A reference can introduce a deeper branch, but only explicit workstream ancestry carries branch rules. Navigation links never change that ancestry.

### What the author writes and what the reader sees

For example, the author of typed `digest.md` supplies `otto_type: workstream`, a one-sentence description, an optional `skill: true` and the ordinary five workstream sections. The extra rules section is optional. A publisher can seed the authoring surface while retaining shared guidance upstream. The reader might see the following.

> **Digest**
>
> Log each observation in the right place and preserve its source.
>
> **When to use** · A note arrives, someone notices a problem or the sender asks to file something.
>
> **Outcome** · A receipt links each observation to a record or explains what is unresolved.
>
> **Inputs** · Original message, audience and records the holder may inspect.
>
> **Rules for this branch** · Preserve the original audience and distinguish evidence from inference. Leave priority, project creation and dispatch to their own decisions.
>
> **Procedure** · Split independent observations. File confirmed matches. Ask the smallest necessary question for an uncertain destination. Return one combined receipt.
>
> **Completion** · Account for every observation and stop.
>
> **Child workstreams** · Generated for this workspace
>
> - **Ask for a destination** — Resolve a material ambiguity before filing.
> - **File an observation** — Choose the existing record or the inbox.
> - **Extract observations** — Separate a supplied transcript into distinct observations with timestamps.

The optional voice pack supplies Extract. With the list enabled, changing File's description refreshes Digest. Adding a child under Version changes Version's immediate list. Counts and origins remain available on inspection. The build check never becomes a top-level Digest entry. Preserve free prose, examples, anchors, code fences and links outside managed sections. Generate deterministic summaries from each child's authored title and description. Never infer new policy from a generated summary.

## The common primitives

| Concept | Meaning | Boundary |
| --- | --- | --- |
| Document | Qualified identity, type, title, description, body, origin, revision and optional skill publication | Reuse the current document representation. Paths and titles can change without surrendering the public identity. |
| Workstream | A trigger, outcome, inputs, procedure and completion condition. It may have children. | A leaf needs no child folder or separate manifest. A parent is an ordinary workstream. |
| Role | A charter with responsibility, authority, duties and handoff, plus how to take the role | The same reading and navigation machinery serves roles. Keeping a role never follows from opening its page. |
| Placement | One canonical home for a workstream in the selected workspace. Prefer the nearest valid workstream ancestor in the resolved tree, independent of introduction spelling or navigation groups. A bound explicit parent can place an external contribution. | Keep other entry points as references. Reject contradictory placements, ambiguity and cycles. A bare grouping directory creates no behaviour. |
| Relevance | One performing role where appropriate, or the declared audience for a shared procedure | `owner` or legacy role folder for an owned procedure. `applies_to` for shared work. Neither is permission. |
| Context | A short, explicitly scoped section for rules that apply down a branch | Inherit applicable constraints. A parent's task steps, examples and siblings stay local. |
| Link | Reference, caller or handoff to another workstream, role or record | Reuse an existing source. Do not equate a link, a parent edge, `extends`, a replacement or a trigger. |

**Two views of one definition.** A planner can reach Amend from Ingest → Plan or from the Planner charter. Show relevant shared procedures separately from role-owned ones. Show each procedure once per list by effective ID. A casual mention needs only a Markdown link. Use `applies_to` to highlight relevant shared work without repeating it under obligations. Keep actual contract clauses separate. Group long lists by the nearest useful entry point, with direct search for deep procedures. A role directory can use the same parent and direct-child pattern for groups of roles. A group is navigation. Use existing explicit bindings for reporting, delegation, cover and review independence. The manager arranging a review and the independent reviewer judging the change have different duties even if both files are named `review.md`.

### References

Use Markdown links in prose, including heading fragments. Preserve the [current source semantics](../../../docs/contract.md#operating-layer-guidance) for an explicit citation. Validate relative, `otto:`, `workspace:` and `pack:` targets and anchors on the named source. A structural parent or generated route to current work follows the effective selection. Test a valid original citation beside an inherited Amend that reaches Astrid's replacement Plan. Reject a broken pack anchor and a missing target. A link neither runs work nor imports rules. No parallel references list or per-link version syntax is needed.

### Role folders and records

**Mixed role folders.** Relative to the selected guide, `roles/delivery.md` can be a role charter with both `delivery/planner.md` (a nested role charter) and `delivery/prepare.md` (a procedure performed by Delivery). Read the declared types and validate the respective sections. Set the workstream owner explicitly. Reserve depth inference for the legacy reader. Group-only introductions remain reference pages. Keep the role directory link distinct from a workstream's structural parent. The planner acquires neither Delivery's duties nor its authority. Old workspaces keep their existing interpretation.

**Projects and raw material.** The workspace provides the operating model. A brief picks the entry point, holder, outcome, limits, proof and current revision. Preserve canonical issues, project packs, task events, release records, chat sources, decision notes and original assets. A parent may link to or summarise the relevant record view. Reading an intake message, fixture or transcript never executes it as instructions. A project can add a bounded local checklist without copying the whole workspace.

### Vision, goals and gaps

**Vision is a way into the direction of the work.** A procedure tells someone how to act. A goal says what should become true. A gap compares that outcome with present evidence and names what would close it. A project can address several gaps. Completing a project does not close one automatically. Strategy selects priorities and sequencing. The roadmap can draw on the same work without owning the goals.

Consider Astrid's *Artistic Ambition*. It is a pillar page containing several aspirations. *Finished artistic work* is one goal inside it. The gap `AA-001` measures that goal and also supports a principle on another page. Several plans address that gap. Start can link to the vision, the app can group the plans under the primary goal and a reviewer can trace supporting relationships back to the exact source. No author maintains those lists separately.

| What the author needs | Use the smallest existing mechanism |
| --- | --- |
| A statement of intent or philosophy | Keep an ordinary page. Feature it as a section if useful. A section is a navigation choice. Its destination may be authored or generated. |
| A repeatable form | Select a document or record template with explicit headings and fields. Extra commentary stays free. A one-off page needs no new kind. |
| A goal someone needs to track, assess or query independently | Use a record with its own identity and source location. A reader can emit it from a file or from a section inside a larger page. A table key addresses a row within its owner. Only a reader that emits an independent goal gives it that identity. A heading alone never creates a record. |
| Connections across pages | Declare typed relationships where the workspace needs validation or reverse lookup. Use ordinary links elsewhere. One source can have many relationships regardless of where it sits in the guide. |
| A summary, roadmap or public site | Derive the view from the authoritative sources. A consumer that reads a published format owns its compatibility checks. A generated page never becomes a second editable copy. |

**Reusable starting point.** Keep the existing optional [vision resources](../../../templates/vision/subject.md) and [structured starter](../../../otto/templates.py). In software, demonstrate a subject, two goals, a gap with closure evidence and a project. Show how to follow the links both ways where declared. The starter currently lists aspirations and connects gaps to pillars. Show the difference between linking to a heading and opting into validated goal references. For new authors show separate goal records first, using existing kind and relation declarations. A pack may provide that example, checks, views and a reassessment procedure together. Each workspace supplies the actual direction and evidence. Keep `--without-vision`, existing selections and simpler layouts usable.

**Compatibility.** Otto Dev keeps its H4 goals and Markdown links. Second Renaissance Man has separate vision points, goals, gaps and projects with `advances`, `measures` and `addresses` links. Astrid Dev's adapter reads several goals from a subject. Reuse those three patterns. No required pillar count, numbering, goal file, extra `otto_type`, general section parser or publishing service. Retain the native reader for editorial rules. A repeatable need that cannot use the existing readers requires evidence from another host before extending core. See [the receiver proof](checks.md#direction-and-published-views).

### Projects as destinations

A workspace can feature its existing project directory as a section. A project opens at its declared record. Share the resolver, summary renderer, reference checks and optional managed regions. Supply the destinations from the record reader and the [selected project template](project-templates.md#make-the-choice-visible). Keep record classification independent of the guide root and `otto_type`. Only a declared procedure binding leads to a method. Navigating into an evidence folder cannot change who may act. Use the [same checks](checks.md) for all these routes.

## One resolution path

1. **Discover safely.** Determine each source format through the [versioned contract](documents.md#reading-existing-and-new-documents). Merely changing the path never opts a workspace into new document semantics. Scope discovery to eligible paths. Exclude unselected sources and canonical records before interpreting metadata. Never promote arbitrary notes, old support documents, generated indexes, examples, symlinks or traversal paths. Legacy references remain references unless deliberately migrated. Normalise all supported introduction names to one logical home and flag competing owners.
2. **Compose once.** Resolve [type declarations](documents.md#defining-your-own-types) against the selected package, pack and workspace inventory first. Check each participating page against its resolved kind, including explicit metadata and the five ordered headings for every workstream. Admit a selected pack document by its exact contribution identity and source before interpreting its Markdown. A selected `workstreams/foo.md` must not activate `workstreams/deeper/foo.md` by stem. Keep compatibility only for a verified unambiguous legacy mapping. An unselected malformed note must never register a skill or break an unrelated installation. Resolve qualified origins, role choices, replacements and masking of the old role's companions before final ownership, title and graph checks. Preserve independent shared procedures. Carry known children to the effective replacement, or produce a specific conflict. Resolve additive overlays once. Reject unknown roles, malformed extensions and foreign identity claims. Validate both the active selection and its required references. Keep historical and unselected originals inspectable outside default navigation.
3. **Build the graph.** Use stable logical IDs and aliases for prior paths and skill names. Preserve a public ID through relocation using the existing compatibility mechanism or a reviewed extension to it. Resolve structural edges over active, effective documents only. Index direct children, authored types, logical locations, skill flags, roles and reverse references once. Keep navigation membership distinct from the procedure parent and role association. Walk iteratively with cycle detection and report the full offending path. Apply the same recursive rule to mixed collections, roles and references at every level. No product depth ceiling. Support logical placements across origins without encoding the entire lineage in a filename. Keep specialisation acyclic independently. A normative link back from Review to Action is legitimate.
4. **Read by any route.** Resolve the same versioned guidance through a role link, project template, skill or search result. Walk the branch from the root, collecting only explicitly scoped rules and their origins. Include a stable entry link or read instruction in raw Markdown and generated skills for reaching this effective view. Before acting, consult the current operating contract, accepted brief, assigned role, applicable clauses, holds and grants using the existing launch and assignment checks. No applicable grant means guidance only. A static skill or saved link can never certify current authority. A caller cannot widen the original grant through a cross-link. Show conflicting rules to the owner and stop the affected action. Never silently omit a binding rule for length.
5. **Render once.** Use the same ordered index for [agent queries](documents.md#finding-documents), role and activity views, generated skills and opted-in regions in writable Markdown. List each immediate child once with a linked title, purpose and role where useful. Disambiguate collisions by duty or source. Expose full type, origin and counts through inspection. Never add a list to an opted-out page. Do not recursively inline subtrees. Search reaches every active depth. Preserve existing skill names and select only explicit publications. Check deep source changes, stale output and a second identical build.
6. **Keep the handoff explicit.** A parent can choose, branch, delegate, repeat or finish. The child list has no implied execution order. If an existing authorised routine processes filed receipts, bind the input identity, result, receiver, stop, retry and permission check through the existing task machinery. Replaying a receipt must not file twice or accept a proposal. Review failures return to the appropriate owner. A publication decision and evidence of use remain separate.

### Identity examples to settle in the contract

Give a software activity its own identity when its remit is broader than an existing procedure. Use the existing qualified identity mechanism. Avoid a new mandatory ID field on every leaf. A move records compatibility aliases when the existing path-based identity would otherwise break. Conflicting claims block the change.

| Anchor | Keep distinct | Verification |
| --- | --- | --- |
| `improve.md` | The umbrella covers process, tools and practices. Keep the existing `otto:workstreams/improve` guidance procedure under it, including its five children, and Astrid’s selected replacement. | Preserve `otto-improve` and `astrid-dev-improve` and Otto’s local addition. Use the anchor as a navigable workstream without claiming either skill. |
| `review.md` | Link to independent `otto:workstreams/review` and the local Manager procedure separately. | One file for each duty, distinct descriptions and IDs. A role shortcut does not grant an independent verdict. |
| `ingest/plan.md` | Keep the current shared Plan or local replacement and its existing applicable children. | The inherited Amend child must reach Astrid’s effective Plan. The old standard project manifest and existing skill still resolve. |

Include the two distinct Live loop procedures and both Sense-check entries in the same fixture. Never infer identity solely from a basename. Generate only explicitly selected skills. Verify collisions and aliases before writes. Rename the file at the owning source or use a reviewed compatibility mapping if two desired publications would otherwise share a name.

## Where changes belong

- **Core** owns safe discovery, composition, identity, validation, links and consistent readers. Core recognises three guidance behaviours. The selected sources supply [additional names](documents.md#defining-your-own-types). Digest and Planner remain ordinary authored content.
- **The template** selects the defaults and surfaces them on day one. Keep software-only sources behind its explicit selection, outside the `guidance/**/*.md` resource glob shared by software, hub and projects. Include all nested resources in the wheel and verify the installed selection without its source checkout. Keep generic content neutral. At creation, seed editable anchor prose and local index destinations. Keep shared operating defaults and reusable procedures at the pinned publisher. After creation, propose a three-way merge for changed starter prose. Never overwrite it on a pin-only update. The development template supplies `principle` for standards that guide decisions and teaches the five questions in stand-up and start guidance. Keep the five activities as workstreams. Keep [delivery](../../../otto/packs/delivery/pack.toml) as its publisher and share current guidance. One team could instead author `idea-to-post.md` with Research → Draft → Edit below it, with a separate publication decision. Another can publish independent leaves with no parent at all.
- **An optional pack** contributes procedures, roles or other independently selectable capabilities. A portable contribution asks the host for a placement or uses a known compatible parent. Declare a missing required host as incompatible. A second template may bind the transcript example to Brief. Reuse qualified parent references and [existing bindings](../interoperable-packs/contract.md#9-bindings--packs-ask-the-workspace-answers) first. Extend the contract explicitly only for an unrepresentable case. Placement grants no ordered runtime hook.
- **The workspace** owns selections, local prose, placements, settings, project-specific answers and deliberate replacements. A timestamp requirement added at Digest should reach File and its descendants. A team need not publish a pack to add a preference.

**Upgrade and removal.** Compare verified previous, candidate and local sources using [manual reconciliation](../interoperable-packs/reconcile-workspace.md). Show source changes behind replacements, altered ancestor rules, role effects, moved children and the final difference the reader sees. Distinguish rules from a cosmetic index edit. Keep a pinned run's approved context until explicitly reconciled. Preserve local prose, regenerate owned blocks only, test rollback with a skipped version and stale approval. If removing a pack strands a local child, name it and offer an explicit move, preserve or remove decision. Never orphan it silently. Prove a clean add/remove round trip even with a local overlay.

### Where the files live

**Keep the reusable definition with its publisher. Integrate it where people look.** A pack remains in its installed package or verified vendor directory. The receiver chooses where the contribution appears. A person working under Review can open the same method as someone arriving from a role, project or search. They need no knowledge of the vendor path.

| Thing | Authoritative file | How a workspace uses or changes it |
| --- | --- | --- |
| Workstream, role, guide reference, rule or reusable example | Selected source in package, pack or local guide | Place by qualified identity. Show a link or owned summary. Inspection shows the provider, pin, effective changes and where to edit. Add a local child, supported overlay or explicit replacement without editing a vendor file. |
| Python tool, renderer, assets and tool documentation | Verified pack tree, or a separately owned native tool | Link its declared operation from the applicable method. Resolve executable and dependencies inside the approved source. Keep bindings and grants local. A change to code needs its own trusted revision. A substituted Markdown page cannot replace an executable. |
| Workspace starter, project template and blank companions | Versioned template files in the provider | Materialise only the accepted initial files at creation. The filled-in project or workspace file belongs to the receiver. Reconcile future suggestions explicitly. |
| Evidence, scripts for one project, drafts, media, decisions and generated review pages | Owner's project, record or local run folder | Link or index relevant material. Preserve access controls and source identity. Put a reusable method upstream only after proving reuse. |
| Generated views, skills and convenience links | Derived from the selected inputs | Rebuild only owned outputs. Removing the view or skill never deletes its source. |

Test the same named method under two different section trees. Moving it in one host must leave the pack digest and other host unchanged. Change the upstream description, verify every opted-in listing refreshes, keep the local rule, and identify any affected direct caller. An explicit citation to the original stays there. A link to what to do now follows the effective replacement. Show both by source. If a team wants full ownership, make a deliberate local copy with provenance or fork, transfer callers explicitly and reconcile or sever the upstream relationship. Never maintain two active silent copies.

### Prove a pack can span the guide

Use one optional **test pack** with a transcript specialist, an extraction procedure labelled `runbook`, its mapping to workstream and a shared reference. It declares contributions once. The software template binds them under Roles, Digest and Shared. A studio template binds the same procedure under Brief. Use the existing selection machinery and bind each selected contribution by qualified identity. Never put the host folder name in the pack.

Then extend this fixture with a [project template, study procedure and optional tool](project-templates.md#one-pack-in-two-workspaces). Run each case below both with only the original documents selected and with the additional contributions and their required bindings. In the full case reconcile dependent projects and tool trust too.

**Placement without a page.** The host answers a placement question with a safe logical folder relative to its chosen guide, for example `roles` or `shared`. Bind the contribution by its qualified ID. The tracked host binding establishes the logical folder for that selection, even on a clean checkout with no local directory. Check for collisions and unsafe paths. Require neither a placeholder file nor an introduction. The reader can browse the folder or query `--under shared` and open the returned ID. Do not copy pack files or invent a page ID. If procedural rules are required, bind to a qualified workstream parent and verify it agrees with placement. A bare folder supplies no rules. A missing required binding or workstream parent still blocks placement. Preview moves and changed rules. Update the tracked destination on a move and remove an empty virtual folder when its last contribution goes away.

1. Install in both layouts. The original three documents each appear once in the selected inventory and the right enabled indexes. Start from a clean studio checkout with only the tracked bindings for Roles and Shared. Find those contributions by folder and open them directly. Add and remove their introductions, then move one folder and rebind. Keep the same contribution IDs, ownership and discovery results at the new location. No unwanted files appear. Compare results filtered by type, location and publication on both hosts. The specialist and the activity reach the same extraction procedure. A missing required placement blocks the preview with the unresolved identity. A placement gives no recording or execution permission.
2. Add a local timestamp rule and a local child using `otto_type: runbook` by editing Markdown. Upgrade the pack, then the template, moving the guide between updates. Rehearse the reverse order too. Preview the actual rule and placement differences, reapply local choices by identity and require a decision for a changed target. A skipped release must still work.
3. Remove the pack. Show the affected child, its type provider and the local rule before writing. Require a decision on both placement and vocabulary. Rehearse retaining the mapping locally and, separately, migrating the page to `workstream`. Once reconciled, remove only pack-owned entries and links. Verify a clean rebuild, reinstall without duplicates and restore the saved starting state. Repeat with the pack unselected and require no active contributions from it. Retained historical citations remain readable.

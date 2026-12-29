# How workspace guidance fits together

[Plan](plan.md) · [Migration](migration.md) · [Implementation](tasks.md)

**Target behaviour for WOP-1 to specify and test.** These examples describe the proposed authoring experience. Existing workspaces continue to use their declared version until they opt in.

## One authoring pattern

A Markdown document can stand alone. To expand it, add a same-named sibling directory. A workstream with children serves as their anchor. The same convention applies at any finite depth. Adding the first child requires no rename. Each parent explains how to choose among the next options. A person can ask for a leaf directly.

```text
agent/start.md
agent/roles.md                      role directory or the existing role index
agent/roles/planner.md              continuing responsibility
agent/roles/planner/                optional specialist procedures
agent/workstreams/                  shared across activities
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

This is an illustrative view of the selected software tree. The publisher organises the software-specific sources this way. The starter creates the five anchors and real populated folders in the workspace, with their local guidance and an index where needed for inherited entries. A writable index may link to publisher-owned children. Never copy inherited procedure bodies into consumers to make the tree look complete. Local additions and moved local procedures live under their own anchors. Links open the selected definition, including overlays. Keep a single writer for each generated region.

### What the author writes and what the reader sees

For example, the author of `digest.md` supplies a one-sentence description, an optional `skill: true` and the ordinary five workstream sections. The extra rules section is optional. A publisher can seed the authoring surface while retaining shared guidance upstream. The reader might see the following.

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
> - **File an observation** — Choose the existing record or the inbox. Two children.
> - **Extract observations** — Separate a supplied transcript into distinct observations with timestamps. From the optional voice pack.

Changing File's description refreshes Digest. Adding a child under Version changes Version's immediate list and the relevant child count. The build check never becomes a top-level Digest entry. Preserve free prose, examples, anchors, code fences and links outside managed sections. Generate deterministic summaries from each child's authored title and description. Never infer new policy from a generated summary.

## The common primitives

| Concept | Meaning | Boundary |
| --- | --- | --- |
| Document | Qualified identity, title, description, body, origin, revision and optional skill publication | Reuse the current document representation. Paths and titles can change without surrendering the public identity. |
| Workstream | A trigger, outcome, inputs, procedure and completion condition. It may have children. | A leaf needs no folder, manifest or special marker. A parent is an ordinary workstream. |
| Role | A charter with responsibility, authority, duties and handoff, plus how to take the role | The same reading and navigation machinery serves roles. Keeping a role never follows from opening its page. |
| Placement | One canonical home for a workstream in the selected workspace. Prefer the nearest valid paired ancestor. A bound explicit parent can place an external contribution. | Keep other entry points as references. Reject contradictory placements, ambiguity and cycles. A bare grouping directory creates no behaviour. |
| Relevance | One performing role where appropriate, or the declared audience for a shared procedure | `owner` or legacy role folder for an owned procedure. `applies_to` for shared work. Neither is permission. |
| Context | A short, explicitly scoped section for rules that apply down a branch | Inherit applicable constraints. A parent's task steps, examples and siblings stay local. |
| Link | Reference, caller or handoff to another workstream, role or record | Reuse an existing source. Do not equate a link, a parent edge, `extends`, a replacement or a trigger. |

**Two views of one definition.** A planner can reach Amend from Ingest → Plan or from the Planner charter. Show relevant shared procedures separately from role-owned ones. Group long lists by the nearest useful entry point, with direct search for deep procedures. A role directory can use the same parent and direct-child pattern for groups of roles. A group is navigation. Use existing explicit bindings for reporting, delegation, cover and review independence. The manager arranging a review and the independent reviewer judging the change have different duties even if both files are named `review.md`.

**Mixed role folders.** In an opted-in role tree, `agent/roles/delivery.md` can be a role charter with both `delivery/planner.md` (a nested role charter) and `delivery/prepare.md` (a procedure performed by Delivery). Distinguish the existing charter and procedure section sets before applying legacy depth inference. Reject ambiguous combinations. Group-only introductions remain reference pages. Keep the role directory link distinct from a workstream's structural parent. The planner acquires neither Delivery's duties nor its authority. Old workspaces keep their existing interpretation.

**Projects and raw material.** The workspace provides the operating model. A brief picks the entry point, holder, outcome, limits, proof and current revision. Preserve canonical issues, project packs, task events, release records, chat sources, decision notes and original assets. A parent may link to or summarise the relevant record view. Reading an intake message, fixture or transcript never executes it as instructions. A project can add a bounded local checklist without copying the whole workspace.

## One resolution path

1. **Discover safely.** Opt in through the configured guidance roots and their paired anchor files. Keep the existing source root when absent. Scope new discovery to eligible paths. Preserve existing strict authoring checks. Validate the ordered five workstream headings and explicit metadata. Reject malformed declared procedures. Never promote arbitrary notes, old support documents, generated indexes, examples, symlinks or traversal paths. Legacy references remain references unless deliberately migrated. Handle `name.md` and a legacy `name/README.md` with a single declared owner or an actionable conflict.
2. **Compose once.** Use the selected package, pack and workspace inventory. Admit a selected pack document by its exact contribution identity and source before interpreting its Markdown. A selected `workstreams/foo.md` must not activate `workstreams/deeper/foo.md` by stem. Keep compatibility only for a verified unambiguous legacy mapping. An unselected malformed note must never register a skill or break an unrelated installation. Resolve qualified origins, role choices, replacements and masking of the old role's companions before final ownership, title and graph checks. Preserve independent shared procedures. Carry known children to the effective replacement, or produce a specific conflict. Resolve additive overlays once. Reject unknown roles, malformed extensions and foreign identity claims. Validate both the active selection and its required references. Keep historical and unselected originals inspectable outside default navigation.
3. **Build the graph.** Use stable logical IDs and aliases for prior paths and skill names. Preserve a public ID through relocation using the existing compatibility mechanism or a reviewed extension to it. Resolve structural edges over active, effective documents only. Index direct children, roles and reverse references once. Walk iteratively with cycle detection and report the full offending path. No product depth ceiling. Support logical placements across origins without encoding the entire lineage in a filename. Keep specialisation acyclic independently. A normative link back from Review to Action is legitimate.
4. **Read by any route.** Resolve the same versioned guidance through a role link, project template, skill or search result. Walk the branch from the root, collecting only explicitly scoped rules and their origins. Include a stable entry link or read instruction in raw Markdown and generated skills for reaching this effective view. Before acting, consult the current operating contract, accepted brief, assigned role, applicable clauses, holds and grants using the existing launch and assignment checks. No applicable grant means guidance only. A static skill or saved link can never certify current authority. A caller cannot widen the original grant through a cross-link. Show conflicting rules to the owner and stop the affected action. Never silently omit a binding rule for length.
5. **Render once.** Use the same ordered index for CLI, role and activity views, generated skills and the existing procedures block in writable Markdown. Include each child once with its link, summary, origin, next-level count and relevant role. Do not recursively inline subtrees. Search reaches every active depth. Preserve existing skill names and select only explicit publications. Check deep source changes, stale output and a second identical build.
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

- **Core** owns safe discovery, composition, identity, validation, links and consistent readers. No special handling of the strings Digest or Planner.
- **The template** selects the defaults and surfaces them on day one. Keep software-only sources behind its explicit selection, outside the `guidance/**/*.md` resource glob shared by software, hub and projects. Include all nested resources in the wheel and verify the installed selection without its source checkout. Keep generic content neutral. At creation, seed editable anchor prose and local index destinations. Keep shared operating defaults and reusable procedures at the pinned publisher. After creation, propose a three-way merge for changed starter prose. Never overwrite it on a pin-only update. The development template teaches the five questions in stand-up and start guidance. Keep [delivery](../../../otto/packs/delivery/pack.toml) as its publisher and share current guidance. One team could instead author `idea-to-post.md` with Research → Draft → Edit below it, with a separate publication decision. Another can publish independent leaves with no parent at all.
- **An optional pack** contributes procedures, roles or other independently selectable capabilities. A portable contribution asks the host for a placement or uses a known compatible parent. Declare a missing required host as incompatible. A second template may bind the transcript example to Brief. Reuse qualified parent references and [existing bindings](../interoperable-packs/contract.md#9-bindings--packs-ask-the-workspace-answers) first. Extend the contract explicitly only for an unrepresentable case. Placement grants no ordered runtime hook.
- **The workspace** owns selections, local prose, placements, settings, project-specific answers and deliberate replacements. A timestamp requirement added at Digest should reach File and its descendants. A team need not publish a pack to add a preference.

**Upgrade and removal.** Compare verified previous, candidate and local sources using [manual reconciliation](../interoperable-packs/reconcile-workspace.md). Show source changes behind replacements, altered ancestor rules, role effects, moved children and the final difference the reader sees. Distinguish rules from a cosmetic index edit. Keep a pinned run's approved context until explicitly reconciled. Preserve local prose, regenerate owned blocks only, test rollback with a skipped version and stale approval. If removing a pack strands a local child, name it and offer an explicit move, preserve or remove decision. Never orphan it silently. Prove a clean add/remove round trip even with a local overlay.

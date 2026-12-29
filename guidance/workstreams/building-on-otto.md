---
description: Choose the right layer and procedure for an Otto workspace, template, guarded command or core change.
parent: otto:workstreams/improve
applies_to: leader, orchestrator, manager, worker
---

# Build on Otto

## When to use

When setting up or extending a workspace, authoring a template or pack, declaring a guarded command, or deciding whether a change belongs in core, a pack or the workspace.

## Outcome

**Otto core owns workspace-neutral mechanisms. Packs own reusable, versioned workflow and the questions only a workspace can answer. Workspaces own domain meaning, policy, answers and proof standards.**

The change is implemented and tested in the layer that owns it. Other workspaces need not adopt the originating workspace's policy.

## Inputs

The goal or observed failure, the relevant workspace configuration, existing templates and workstreams, and the contracts and tests affected by the change.

## Procedure

### Choose the layer

The stack is three layers — **Core → Packs → Workspace**. Default to the workspace. Extract reusable workflow into a pack. Add a core mechanism only when its contract and tests are workspace-neutral. Fix existing defects where they originate.

| Layer | Belongs here | Examples |
| --- | --- | --- |
| **Core** | A mechanism usable independently of any consumer | Records, guarded effects, declaration primitives |
| **Packs** | An opt-in, versioned workflow shared across workspaces, and the questions only a workspace can answer | Roles, checks, obligations, tools, adaptation instructions, bindings |
| **Workspace** | Behaviour that depends on local meaning, policy or integrations | Schemas, role meanings, binding answers, proof standards, routing, provider scripts |

### Choose the procedure

Follow each procedure the change requires.

| Task | Procedure | Checkpoint |
| --- | --- | --- |
| Set up or upgrade a workspace | [Set up a workspace](workspace-setup.md), [Stand up](../stand-up.md) and [Sync guidance into a workspace](sync-guidance.md) | Preview the intended changes. Pin CI to an immutable commit and verify any declared tag against it. |
| Create or evolve a project type | [Author a template](#author-a-template) | Instantiate it in a disposable workspace and validate the result. |
| Declare a guarded command | [Declare a command](declare-a-command.md) | Prefer built-in declarations. Prove dry-run, apply, refusal and idempotent retry. |
| Select, upgrade or remove a pack | [Manage packs](manage-packs.md) | Preview first; commit only the reviewed pin, vendored tree and generated views. Prove the declared tools are trusted. |
| Author a pack | [Author a pack](author-pack.md) | Prove `otto packs check` and offline determinism with the Git source absent. |
| Adapt a selected pack's prose (the Semantic-PR path) | [Adapt a pack](adapt-pack.md) | One pass, one record, one proof of scope; `otto check --base <ref>` green and the chunk and Facts digests signed by the independent route. |
| Take upstream changes onto a customised connected workspace | [Rebase a pack](rebase-pack.md) | Record the 3-way checklist as the pass's shard; advance the override target-version stamps only on an approved checklist. |
| Reconcile a workspace that owns edits with an incoming update | [Reconcile a workspace](reconcile-workspace.md) | Work by hand with no pack required. Compare both effective versions, keep the pin PR and the adaptation PR separate, and reject a clean merge that changes intent. |
| Extract a template or promote a mechanism to core | [Improve workspace guidance](improve.md) | Prove the shared contract independently of consumer policy. Verify migration and revert where consumers change. |

### Author a template

Define the project type in `templates/<name>/template.toml`. Reuse the common pack rather than duplicating it.

- Give each workflow a clear entry point. Expose independently invocable workstreams as skills; mark subordinate guides `skill: false`.
- Keep shared principles in one authoritative document. Link to them from child workstreams.
- Use the five standard workstream sections. Keep generated skill names unique.

Instantiate the template in a disposable workspace and run:

```sh
otto views generate
otto skills build
otto check
```

Check that referenced documents and tasks exist and that the entry point leads to the intended procedures.

### Preserve the contracts

- **One source of truth.** Keep one authoritative record for each fact. Separate current synthesis from append-only history.
- **Reproducible references.** Link only to files available in a clean checkout. Identify external artefacts by path and checksum where needed.
- **Compatible output.** If consumers validate generated files against both a pinned release and source, coordinate output changes with the pin update.
- **Safe migration.** When replacing consumer behaviour, compare old and new results in shadow, test the revert and keep consumer policy out of core.

## Completion

The change belongs to the chosen layer, passes `otto check` and focused tests, and is reachable through the relevant workstream. Any affected consumer migration has a verified revert.

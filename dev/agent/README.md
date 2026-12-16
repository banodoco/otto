---
description: Find the roles, workstreams and published skills for Otto development.
---

# Otto development guidance

Begin with [Start](start.md). For an existing assignment open the role below. For a particular outcome, search the procedures that apply to it. A skill makes a document discoverable. The owner's decision and accepted brief determine what the holder can do.

| Role | Responsibility |
| --- | --- |
| [Planner](roles/planner.md) | Reconcile goals and plans and prepare work for delivery. |
| [Optimiser](roles/optimiser.md) | Test process changes against observed behavior. |
| [Leader](roles/leader.md) | Coordinate releases, decisions and cross-lane dependencies. |
| [Orchestrator](roles/orchestrator.md) | Run one lane from its brief. |
| [Manager](roles/manager.md) | Verify and integrate one project's task results. |
| [Dispatcher](roles/dispatcher.md) | Admit workers and reconcile attempts under a grant. |
| [Worker](roles/worker.md) | Return a bounded change and evidence. |

## Find a procedure

From the repository root, use the same inventory that builds the skills.

```sh
python3 -m otto.cli --root dev workstreams --role leader
python3 -m otto.cli --root dev workstreams --search hand-over
python3 -m otto.cli --root dev guidance show workspace:otto-dev:roles/planner
python3 -m otto.cli --root dev guidance show workspace:otto-dev:shared/workstreams/sense-check
python3 -m otto.cli --root dev guidance show otto:operating-contract
```

[Shared workstreams](shared/workstreams/) serve multiple roles. Each role's sibling directory holds procedures for that role alone. Generated role skills include the current workstream lists. Use the complete identity from search when names overlap. A link beginning with `otto:` selects the packaged source, even when [otto.toml](../otto.toml) selects a local replacement for discovery. A link beginning with `workspace:otto-dev:` selects the local source.

## Workspace coverage

The [Astrid development catalogue](https://github.com/banodoco/astrid-dev/tree/9393c7fb93478e7865a10db5f43f5eaf00241823/agent) is the comparison point for published skill names, roles and workstream paths. Otto uses its own task packs, board types, commands and release process. The host procedures describe how to work under a matching grant. Availability of a guide says nothing about whether a particular host is configured.

## Maintain the catalogue

Follow [Create or update a workstream](shared/workstreams/create-or-update-workstream.md) or [Create or update a role](shared/workstreams/create-or-update-role.md). Files with `skill: true` publish as `otto-dev-<filename stem>`. Dispatcher is reached through its role or [Take a role](shared/workstreams/take-a-role.md). [Stand-up](stand-up.md) remains available for workspace setup.

Rebuild and [check](shared/workstreams/green.md) after editing sources. The ignored `.generated/skills/` directory is disposable build output. In a shared skill directory keep the other workspace's inherited packages in place and link only the `otto-dev-*` packages for this workspace.

# No view across workspaces

**Status:** open

**Goal:** [One person runs many workspaces as one organisation](../vision.md#one-person-runs-many-workspaces-as-one-organisation), under Pillar 1.

**Assessed:** 5 December 2026, from the owner's account and the workspace management plan.

## Desired state

A management workspace lists every workspace the owner runs. For any day it shows, across all of them, what was done, what is due or scheduled, what is active or blocked, and what waits on the owner. Each workspace keeps its own way of working; the shared skeleton is enough for the view.

## Present reality

- The owner runs three Otto workspaces (this one, astrid-dev and Astrid Marketing) and plans about ten, shared publicly.
- No file lists them. Each workspace's state is visible only by opening that workspace.
- There is no shared skeleton: state words differ per kind and workspace, and this workspace's Now view hard-codes "active" ([declared workspace shapes](../projects/declared-workspace-shapes/plan.md)). Dates are free text in differing forms, such as astrid-dev's release freeze and cut.
- No workspace publishes a snapshot another can read, and records cannot reference another workspace's records.

## The gap

The owner has to think about each workspace's mechanism to know what is happening, which stops scaling well before ten workspaces.

## Closure evidence

- The management workspace shows one day's work across at least three real workspaces, read from their published snapshots, with each date's source recorded.
- A workspace with no items publishes an empty snapshot and appears without error.
- A late-entered completed item shows on the day it happened, marked as entered later.

## Projects

- [Declared workspace shapes](../projects/declared-workspace-shapes/plan.md): state categories, date roles and holders, the skeleton itself.
- [Workspace management](../projects/workspace-management/plan.md): snapshots, the management workspace, cross-workspace references and upgrading together.

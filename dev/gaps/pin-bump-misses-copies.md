# A pin bump does not reach copied material

**Status:** open

**Goal:** [Every improvement reaches every workspace by one pin bump](../vision.md#every-improvement-reaches-every-workspace-by-one-pin-bump), under Pillar 4.

**Assessed:** 5 December 2026, from the astrid-dev adoption inventory and Otto's command line.

## Desired state

Bumping one pin brings a workspace every change to Otto's guidance, checks, engine and its chosen template, after a preview of what changes, and preserves the workspace's own work. An owner can upgrade all their workspaces together.

## Present reality

- astrid-dev pins v0.2.0, behind v0.3.0, and carries its own copies of generic guidance and templates, which a bump would not change ([astrid-dev adoption](../projects/astrid-dev-adoption/plan.md)).
- Templates are copied into a workspace when it is created; there is no inheritance and no upgrade command with a preview ([`otto/cli.py`](../../otto/cli/__init__.py)).

## The gap

Improvements stop at the workspace boundary wherever material was copied, so workspaces drift apart.

## Closure evidence

- A change to a template's guidance reaches two workspaces by a pin bump, with a preview, and a local override survives it.
- astrid-dev bumps to a current release with no copies left to reconcile.

## Projects

- [Interoperable packs and Semantic PRs](../projects/interoperable-packs/plan.md), queued: one pin bump vendors a pack's exact bytes and its Semantic PRs adapt the workspace without leaving copies behind.
- [Independent organisation templates](../projects/independent-organisation-templates/plan.md), queued: prove local authorship and a fork that works independently of its donor.
- [Complete workspace foundation](../projects/complete-workspace-foundation/plan.md), delivered: common guidance inherited from the pinned version.
- [Astrid-dev adoption](../projects/astrid-dev-adoption/plan.md), planned in Astrid's release: adopt the released package.
- [Organisation templates](../projects/organisation-templates/plan.md): template inheritance and `otto upgrade` with a preview.
- [Workspace management](../projects/workspace-management/plan.md): upgrading all workspaces together.
